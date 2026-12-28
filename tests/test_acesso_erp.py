"""Conferência diária no app: o usuário do ERP continua ativo e gerente ou usuário do MCP (dbo.mcpUsuarioAcesso)."""

from datetime import date
import sys

import pytest

from mcpsql import acesso_erp, cofre, configuracao
from mcpsql.configuracao import Conexao, Configuracao, Regras, Sessao


class _Conn:
    """Conexão falsa: a procedure devolve `linha` ou levanta `erro`; conta as execuções e os fechamentos."""

    def __init__(self, linha=(0, 1, 0), erro=None):
        self.linha, self.erro, self.execucoes, self.fechada, self.sql = linha, erro, 0, 0, ""

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        self.execucoes += 1
        self.sql, self.params = sql, params
        if self.erro:
            raise acesso_erp.pyodbc.Error("42000", self.erro)
        return self

    def fetchone(self):
        return self.linha

    def close(self):
        self.fechada += 1


@pytest.mark.parametrize("linha, motivo", [
    ((0, 1, 0), acesso_erp.GERENTE), ((0, 0, 1), acesso_erp.USUARIO_MCP), ((0, 1, 1), acesso_erp.AMBOS),
    ((0, 1, None), acesso_erp.GERENTE), ((False, True, None), acesso_erp.GERENTE),
])
def test_gerente_ou_usuario_do_mcp_liberam(linha, motivo):
    conn = _Conn(linha)
    r = acesso_erp.consultar(conn, 7, "ANA")
    assert (r.liberado, r.motivo, r.aviso) == (True, motivo, "")
    assert conn.sql == "EXEC dbo.mcpUsuarioAcesso ?" and conn.params == (7,)


@pytest.mark.parametrize("linha, motivo, trecho", [
    ((0, 0, 0), acesso_erp.SEM_PERMISSAO, "supervisor"),
    ((0, 0, None), acesso_erp.SEM_PERMISSAO, "nem usuário do MCP"),  # ERP sem o campo: só gerente passa
    ((1, 1, 1), acesso_erp.INATIVO, "inativo"),
    ((None, 1, 1), acesso_erp.INATIVO, "inativo"),
    (None, acesso_erp.NAO_ENCONTRADO, "não foi encontrado"),
])
def test_recusas(linha, motivo, trecho):
    r = acesso_erp.consultar(_Conn(linha), 7, "ANA")
    assert (r.liberado, r.motivo) == (False, motivo)
    assert trecho in r.mensagem and "ANA" in r.mensagem


@pytest.mark.parametrize("erro", ["Could not find stored procedure (2812)", "EXECUTE permission was denied (229)"])
def test_sem_procedure_libera_com_aviso(erro):
    """Script antigo (procedure ausente ou sem EXECUTE): continua liberado e avisa o que fazer."""
    r = acesso_erp.consultar(_Conn(erro=erro), 7, "ANA")
    assert r.liberado and r.motivo == acesso_erp.SEM_PROCEDURE
    assert "rodar o instalador" in r.aviso


def test_outro_erro_do_banco_sobe():
    with pytest.raises(acesso_erp.pyodbc.Error):
        acesso_erp.consultar(_Conn(erro="Login failed (18456)"), 7, "ANA")


class _Relogio:
    def __init__(self):
        self.t, self.dia = 1000.0, date(2026, 12, 24)

    def agora(self):
        return self.t

    def hoje(self):
        return self.dia


def _controle(conn, relogio, registros=None, exigir=True):
    def conectar():
        if isinstance(conn, Exception):
            raise conn
        return conn
    return acesso_erp.ControleAcesso(conectar, 7, "ANA", exigir=exigir,
                                     registrar=(registros.append if registros is not None else None),
                                     hoje=relogio.hoje, relogio=relogio.agora)


def test_liberado_confere_uma_vez_por_dia():
    """Liberado vale até o fim do dia; no dia seguinte, a primeira pergunta confere de novo."""
    conn, rel, reg = _Conn((0, 0, 1)), _Relogio(), []
    c = _controle(conn, rel, reg)
    assert c.conferir().liberado and c.conferir().liberado
    rel.t += 20 * 3600
    assert c.conferir().liberado
    assert conn.execucoes == 1 and conn.fechada == 1
    rel.dia = date(2026, 12, 25)
    conn.linha = (0, 0, 0)  # supervisor tirou o usuário do MCP
    r = c.conferir()
    assert not r.liberado and conn.execucoes == 2
    assert [x.motivo for x in reg] == [acesso_erp.USUARIO_MCP, acesso_erp.SEM_PERMISSAO]  # registra só mudanças


def test_negado_confere_de_novo_depois_de_alguns_minutos():
    """Liberado de novo no ERP: vale sem reabrir o aplicativo, depois de RETENTAR_NEGADO."""
    conn, rel = _Conn((0, 0, 0)), _Relogio()
    c = _controle(conn, rel)
    assert not c.conferir().liberado
    rel.t += acesso_erp.RETENTAR_NEGADO - 1
    assert not c.conferir().liberado and conn.execucoes == 1
    conn.linha = (0, 0, 1)
    rel.t += 2
    assert c.conferir().liberado and conn.execucoes == 2


def test_banco_fora_do_ar_libera_e_tenta_de_novo():
    rel = _Relogio()
    c = _controle(OSError("servidor não respondeu"), rel)
    r = c.conferir()
    assert r.liberado and r.motivo == acesso_erp.FALHA and r.aviso == ""
    c._conectar = lambda: _Conn((0, 0, 0))
    assert c.conferir().motivo == acesso_erp.FALHA  # dentro do prazo, não tenta
    rel.t += acesso_erp.RETENTAR_FALHA + 1
    assert not c.conferir().liberado


def test_sem_exigencia_nao_consulta():
    """Instalado com --nao-exigir-gerente: nunca consulta o banco."""
    conn = _Conn((0, 0, 0))
    c = _controle(conn, _Relogio(), exigir=False)
    assert c.conferir().motivo == acesso_erp.NAO_EXIGIDO and conn.execucoes == 0
    assert c.ultimo().liberado


def test_aviso_da_procedure_ausente_uma_vez_por_dia():
    rel = _Relogio()
    c = _controle(_Conn(erro="(2812)"), rel)
    assert c.aviso() == ""  # antes de conferir, nada
    c.conferir()
    assert "mcpUsuarioAcesso" in c.aviso() and c.aviso() == ""
    rel.dia = date(2026, 12, 25)
    c.conferir()
    assert c.aviso()


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI só existe no Windows")
def test_configuracao_guarda_a_exigencia(tmp_path):
    """exigir_gerente é gravado e selado; configuração antiga, sem o campo, fica com a exigência."""
    def cfg(exigir):
        return Configuracao(Conexao(servidor="SRV", banco="ERP", usuario="csagente_leitura",
                                    senha_cifrada=cofre.cifrar("x")),
                            Sessao(usuario_erp="ANA", codusuario=7, empresa="1", exigir_gerente=exigir), Regras())
    p = configuracao.gravar(cfg(False), tmp_path / "config.json")
    assert configuracao.carregar(p).sessao.exigir_gerente is False
    assert configuracao.validar_sessao({"usuario_erp": "ANA", "codusuario": 7, "empresa": "1"}).exigir_gerente
    with pytest.raises(configuracao.ConfiguracaoInvalida):
        configuracao.validar_sessao({"usuario_erp": "ANA", "codusuario": 7, "empresa": "1", "exigir_gerente": "nao"})


_SCRIPT_SERVIDOR = r'''
import asyncio, json, sys
sys.argv = ["servidor_sql.py", "--config", sys.argv[1], "--logs", sys.argv[2]]
sys.path.insert(0, sys.argv[0] if False else RAIZ)
import servidor_sql as s
from mcpsql import acesso_erp, licenca

class Ctx:
    class session:
        client_params = None
        @staticmethod
        async def send_tool_list_changed(): pass
        @staticmethod
        async def send_prompt_list_changed(): pass

class Controle:  # licença liberada
    def atual(self, esperar=0):
        import datetime
        return licenca.Situacao(True, "ok", "", datetime.date.today())
    reverificar = atual
    def ultima(self): return None
s.CONTROLE = Controle()

class Conn:
    def __init__(self, linha): self.linha = linha
    def cursor(self): return self
    def execute(self, *a): return self
    def fetchone(self): return self.linha
    def close(self): pass

saida = {}
for nome, linha in (("negado", (0, 0, 0)), ("mcp", (0, 0, 1))):
    s.ACESSO = acesso_erp.ControleAcesso(lambda linha=linha: Conn(linha), 7, "ANA", registrar=s._registrar_acesso)
    saida[nome] = asyncio.run(s._bloqueio_licenca(Ctx()))
s.ACESSO = acesso_erp.ControleAcesso(lambda: Conn(None), 7, "ANA")
from mcpsql import permissoes
areas = permissoes.carregar_areas()
rotinas = permissoes.RotinasUsuario.de_linhas([("mnuCnsContasReceber", "WinConte", 0, 0)], ["mnuCnsContasReceber"])
def lidas(atualizar=False):
    assert atualizar  # situacao_licenca lê o menu de novo na hora
    return permissoes.montar(areas, permissoes.areas_bloqueadas(areas, rotinas), rotinas=rotinas)
s.FERRAMENTAS.permissoes_erp = lidas
saida["situacao"] = json.loads(asyncio.run(s.situacao_licenca(Ctx())))
saida["cartao"] = s.CartaoDashboard.model_json_schema()["required"]
print(json.dumps(saida, ensure_ascii=False))
'''


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI só existe no Windows")
def test_servidor_recusa_as_ferramentas_do_usuario_negado(tmp_path):
    """No servidor_sql.py de verdade: licença liberada, mas usuário sem permissão no ERP → ferramenta recusada."""
    import json
    import os
    import subprocess
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[1]
    cfg = Configuracao(Conexao(servidor="127.0.0.1,1", banco="ERP", usuario="csagente_leitura",
                               senha_cifrada=cofre.cifrar("x")),
                       Sessao(usuario_erp="ANA", codusuario=7, empresa="1"), Regras())
    caminho = configuracao.gravar(cfg, tmp_path / "config.json")
    script = _SCRIPT_SERVIDOR.replace("RAIZ", repr(str(raiz)))
    env = dict(os.environ, LOCALAPPDATA=str(tmp_path), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-c", script, str(caminho), str(tmp_path / "log.txt")], cwd=str(tmp_path),
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    saida = json.loads(r.stdout.strip().splitlines()[-1])
    assert saida["negado"].startswith("MCP indisponível:") and "supervisor" in saida["negado"]
    assert saida["mcp"] is None
    assert saida["situacao"]["liberada"] is False and "não foi encontrado" in saida["situacao"]["mensagem"]
    assert saida["situacao"]["usuario_erp"]["usuario"] == "ANA"
    perm = saida["situacao"]["permissoes_erp"]
    assert perm["areas_sem_permissao"] == ["Financeiro › Contas a receber"]
    assert perm["o_que_bloqueia"] == {"Financeiro › Contas a receber": "mnuCnsContasReceber bloqueada em WinConte"}
    assert "acesso_erp" in (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert "calculo" in saida["cartao"]  # no mesmo processo: gerar_dashboard exige a conta de cada cartão
