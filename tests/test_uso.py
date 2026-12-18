"""Teto de uso das consultas (linhas por dia e consultas por minuto) e os comandos do configurar.py."""

import argparse
import json
import logging
from datetime import datetime

import pytest

import configurar
from mcpsql import configuracao, servidor, uso
from mcpsql.configuracao import Conexao, Configuracao, ConfiguracaoInvalida, Regras, Sessao
from tests.test_servidor import _Banco, _cfg, conta_ok  # noqa: F401 (fixture)


class _Relogio:
    """Hora controlada pelo teste."""
    def __init__(self, inicio="2026-12-18 10:00:00"):
        self.t = datetime.strptime(inicio, "%Y-%m-%d %H:%M:%S").timestamp()

    def __call__(self):
        return self.t


def _controle(tmp_path, dia=100, minuto=0, relogio=None):
    return uso.ControleUso(tmp_path / "uso.json", dia, minuto, agora=relogio or _Relogio())


# ------------------------------------------------------------------ ControleUso
def test_soma_as_linhas_e_recusa_ao_atingir_o_teto_do_dia(tmp_path):
    c = _controle(tmp_path, dia=100)
    assert c.verificar() is None
    c.registrar(60)
    assert c.verificar() is None  # 60 < 100: a próxima consulta ainda passa
    c.registrar(60)
    motivo = c.verificar()
    assert motivo and "Limite diário" in motivo and "120 linhas" in motivo and "--zerar-limite" in motivo


def test_contagem_volta_a_zero_no_dia_seguinte(tmp_path):
    relogio = _Relogio("2026-12-18 23:59:00")
    c = _controle(tmp_path, dia=10, relogio=relogio)
    c.registrar(50)
    assert c.verificar() is not None
    relogio.t += 120  # 00:01 do dia seguinte
    assert c.verificar() is None
    assert c.situacao()["linhas_hoje"] == 0


def test_teto_de_consultas_por_minuto(tmp_path):
    relogio = _Relogio()
    c = _controle(tmp_path, dia=0, minuto=3, relogio=relogio)
    for _ in range(3):
        assert c.verificar() is None
    motivo = c.verificar()
    assert motivo and "por minuto" in motivo
    relogio.t += 61
    assert c.verificar() is None


def test_zero_desliga_os_tetos(tmp_path):
    c = _controle(tmp_path, dia=0, minuto=0)
    c.registrar(10_000_000)
    for _ in range(50):
        assert c.verificar() is None
    s = c.situacao()
    assert s["limite_linhas_dia"] == "sem limite" and s["limite_consultas_minuto"] == "sem limite"


def test_zerar_libera_na_hora_e_fica_registrado(tmp_path):
    c = _controle(tmp_path, dia=10)
    c.registrar(500)
    assert c.verificar() is not None
    c.zerar()
    assert c.verificar() is None
    s = c.situacao()
    assert s["linhas_hoje"] == 0 and s["zerado_em"].startswith("2026-12-18")


@pytest.mark.parametrize("conteudo", ["{quebrado", '"texto"', '{"dia": "2026-12-18", "linhas": -5, "consultas": "x"}'])
def test_arquivo_ilegivel_comeca_do_zero(tmp_path, conteudo):
    (tmp_path / "uso.json").write_text(conteudo, encoding="utf-8")
    c = _controle(tmp_path, dia=10)
    assert c.verificar() is None
    assert c.situacao()["linhas_hoje"] == 0


def test_contagem_compartilhada_entre_processos(tmp_path):
    """Dois controles no mesmo arquivo (como dois aplicativos de IA) somam no mesmo total."""
    relogio = _Relogio()
    a, b = _controle(tmp_path, dia=100, relogio=relogio), _controle(tmp_path, dia=100, relogio=relogio)
    a.registrar(70)
    b.registrar(40)
    assert a.verificar() is not None and b.verificar() is not None


def test_caminho_por_perfil(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert uso.caminho_uso("").name == "uso.json"
    assert uso.caminho_uso("perfil2").name == "uso_perfil2.json"


def test_descrever():
    assert uso.descrever(20000, 30) == "20.000 linhas por dia, 30 consultas por minuto"
    assert uso.descrever(0, 0) == "linhas por dia sem limite, consultas por minuto sem limite"


# ------------------------------------------------------------------ servidor
def _coletor():
    registros = []

    class _H(logging.Handler):
        def emit(self, record):
            registros.append(record.getMessage())

    log = logging.getLogger("teste.uso")
    log.handlers = [_H()]
    log.setLevel(logging.INFO)
    log.propagate = False
    return log, registros


def test_consulta_acima_do_teto_nao_chega_ao_banco(tmp_path, conta_ok):  # noqa: F811
    banco = _Banco(linhas=[("Ana", "x"), ("Bia", "y")])
    log, registros = _coletor()
    f = servidor.Ferramentas(_cfg(), log=log, conectar_fn=lambda: banco, uso=_controle(tmp_path, dia=2))
    assert "linhas" in json.loads(f.consultar_sql("SELECT Nome, Documento FROM Clientes"))
    executados = len(banco.executados)
    resposta = json.loads(f.consultar_sql("SELECT Nome, Documento FROM Clientes"))
    assert "Limite diário" in resposta["erro"]
    assert len(banco.executados) == executados  # recusada antes de executar
    assert any(r.startswith("limite_atingido ") for r in registros)


def test_consulta_recusada_pelo_validador_nao_conta(tmp_path, conta_ok):  # noqa: F811
    c = _controle(tmp_path, dia=0, minuto=1)
    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=lambda: _Banco(), uso=c)
    for _ in range(3):
        assert "recusada" in json.loads(f.consultar_sql("DELETE FROM Clientes"))["erro"]
    assert c.situacao()["consultas_ultimo_minuto"] == 0


def test_contagem_inacessivel_nao_trava_a_consulta(tmp_path, conta_ok, monkeypatch):  # noqa: F811
    c = _controle(tmp_path, dia=10)
    def falhar(*a, **k):
        raise OSError("disco cheio")
    monkeypatch.setattr(c, "verificar", falhar)
    monkeypatch.setattr(c, "registrar", falhar)
    log, registros = _coletor()
    f = servidor.Ferramentas(_cfg(), log=log, conectar_fn=lambda: _Banco(linhas=[("Ana", "x")]), uso=c)
    assert "linhas" in json.loads(f.consultar_sql("SELECT Nome, Documento FROM Clientes"))
    assert sum(r.startswith("uso_erro ") for r in registros) == 2


# ------------------------------------------------------------------ configuração
def test_configuracao_antiga_fica_com_os_tetos_padrao():
    r = configuracao.validar_regras({})
    assert (r.limite_linhas_dia, r.limite_consultas_minuto) == (20000, 30)


@pytest.mark.parametrize("campo,valor", [("limite_linhas_dia", -1), ("limite_consultas_minuto", 1001),
                                         ("limite_linhas_dia", "20000")])
def test_teto_invalido_e_recusado(campo, valor):
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.validar_regras({campo: valor})


def _args(**extra):
    base = dict(tabelas_bloqueadas=None, colunas_sensiveis=None, colunas_empresa=None, modo_empresa=None,
                tabelas_globais=None, nao_mascarar_conteudo=False, max_linhas=None, timeout=None,
                limites=None, limite_minuto=None, limite_exportacao=None, zerar_limite=False, perfil="")
    base.update(extra)
    return argparse.Namespace(**base)


def test_refazer_a_configuracao_mantem_os_tetos_gravados():
    anterior = Regras(limite_linhas_dia=50000, limite_consultas_minuto=60)
    r = configurar._regras(_args(), anterior)
    assert (r.limite_linhas_dia, r.limite_consultas_minuto) == (50000, 60)
    r = configurar._regras(_args(limites=1000), anterior)
    assert (r.limite_linhas_dia, r.limite_consultas_minuto) == (1000, 60)
    assert configurar._regras(_args()).limite_linhas_dia == 20000


def _gravar_cfg(caminho):
    cfg = Configuracao(conexao=Conexao(servidor="SRV", banco="ERP", senha_cifrada="dpapi:x"),
                       sessao=Sessao(usuario_erp="ANA", codusuario=1, empresa="7"))
    return configuracao.gravar(cfg, caminho)


def test_comando_limites_grava_e_mantem_o_selo(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log, registros = _coletor()
    monkeypatch.setattr(configurar, "criar_log_auditoria", lambda destinos: log)
    caminho = _gravar_cfg(tmp_path / "config.json")
    configurar._ajustar_limites(caminho, _args(limites=50000, limite_minuto=0))
    r = configuracao.carregar(caminho).regras  # o selo confere
    assert (r.limite_linhas_dia, r.limite_consultas_minuto) == (50000, 0)
    assert "50.000 linhas por dia" in capsys.readouterr().out
    assert any(x.startswith("limites_alterados ") and '"limite_linhas_dia": 50000' in x for x in registros)


def test_comando_limites_recusa_valor_invalido(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(configurar, "criar_log_auditoria", lambda destinos: _coletor()[0])
    caminho = _gravar_cfg(tmp_path / "config.json")
    with pytest.raises(SystemExit):
        configurar._ajustar_limites(caminho, _args(limites=-5))
    assert configuracao.carregar(caminho).regras.limite_linhas_dia == 20000  # nada mudou


def test_comando_zerar_limite(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log, registros = _coletor()
    monkeypatch.setattr(configurar, "criar_log_auditoria", lambda destinos: log)
    caminho = _gravar_cfg(tmp_path / "config.json")
    controle = uso.ControleUso(uso.caminho_uso(""), 20000, 30)
    controle.registrar(25000)
    assert controle.verificar() is not None
    configurar._ajustar_limites(caminho, _args(zerar_limite=True))
    assert controle.verificar() is None
    assert "estava em 25000 linhas" in capsys.readouterr().out
    assert any(x.startswith("limite_zerado ") for x in registros)
