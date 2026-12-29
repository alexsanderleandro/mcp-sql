"""configurar.py: base gravada pelo formulário do instalar.ps1 (instalacao.json)."""

import argparse
import json

import pytest

import configurar
from mcpsql import erp, permissoes


def _args(**kw):
    """Namespace com os argumentos do configurar.py usados na escolha da base."""
    base = {"servidor": None, "banco": None, "cslogin": None}
    base.update(kw)
    return argparse.Namespace(**base)


def test_usa_a_base_do_instalacao_json(tmp_path, monkeypatch):
    """Sem argumentos, a base vem do instalacao.json (aceita BOM gravado pelo PowerShell)."""
    arq = tmp_path / "instalacao.json"
    # o PowerShell pode gravar com BOM
    arq.write_text(json.dumps({"servidor": "SRV\\INST", "banco": "ERP"}), encoding="utf-8-sig")
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [arq])
    assert configurar._escolher_base(_args()) == ("SRV\\INST", "ERP")


def test_argumentos_tem_prioridade(tmp_path, monkeypatch):
    """--servidor/--banco têm prioridade sobre o instalacao.json."""
    arq = tmp_path / "instalacao.json"
    arq.write_text(json.dumps({"servidor": "SRV", "banco": "ERP"}), encoding="utf-8")
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [arq])
    assert configurar._escolher_base(_args(servidor="OUTRO", banco="BASE")) == ("OUTRO", "BASE")


def test_instalacao_json_invalido_ou_com_injecao_e_ignorado(tmp_path, monkeypatch):
    """instalacao.json ausente, quebrado, com injeção ou em formato errado é ignorado."""
    arq = tmp_path / "instalacao.json"
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [arq])
    assert configurar._base_da_instalacao() is None  # não existe
    arq.write_text("{quebrado", encoding="utf-8")
    assert configurar._base_da_instalacao() is None
    arq.write_text(json.dumps({"servidor": "SRV;UID=sa", "banco": "ERP"}), encoding="utf-8")
    assert configurar._base_da_instalacao() is None
    arq.write_text(json.dumps(["SRV", "ERP"]), encoding="utf-8")
    assert configurar._base_da_instalacao() is None


def test_pasta_comum_tem_prioridade_e_local_e_alternativa(tmp_path, monkeypatch):
    """O instalacao.json da pasta comum (C:\\CEOSoftware\\mcp-ceosoftware) vem antes do da pasta do programa;
    se o comum não existir ou for inválido, vale o da pasta do programa."""
    comum, local = tmp_path / "comum.json", tmp_path / "local.json"
    local.write_text(json.dumps({"servidor": "LOCAL", "banco": "ERP"}), encoding="utf-8")
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [comum, local])
    assert configurar._base_da_instalacao() == ("LOCAL", "ERP")
    comum.write_text(json.dumps({"servidor": "SRV;UID=sa", "banco": "ERP"}), encoding="utf-8")
    assert configurar._base_da_instalacao() == ("LOCAL", "ERP")
    comum.write_text(json.dumps({"servidor": "COMUM", "banco": "ERP"}), encoding="utf-8")
    assert configurar._base_da_instalacao() == ("COMUM", "ERP")
    assert configurar.ARQUIVOS_INSTALACAO == [comum, local]


def test_caminho_da_pasta_comum():
    """Mesmo caminho usado pelo instalar.ps1."""
    from pathlib import Path
    assert configurar.ARQUIVOS_INSTALACAO[0] == Path(r"C:\CEOSoftware\mcp-ceosoftware\instalacao.json")


def test_mostrar_permissoes_diz_o_que_bloqueia(monkeypatch, capsys):
    """A linha 'Permissões ERP' lista cada área bloqueada com a rotina e o sistema; sem bloqueio, diz 'nenhuma'."""
    areas = permissoes.carregar_areas()

    def lidas(valor):
        r = permissoes.RotinasUsuario.de_linhas([("mnuCnsContasReceber", "WinConte", valor, valor),
                                                 ("mnuCnsContasReceber", "CSFinanc", 0, 0)], ["mnuCnsContasReceber"])
        return permissoes.montar(areas, permissoes.areas_bloqueadas(areas, r), rotinas=r)

    class _Ferramentas:
        def __init__(self, valor):
            self.valor = valor

        def permissoes_erp(self):
            return lidas(self.valor)

    monkeypatch.setattr(configurar, "Ferramentas", _Ferramentas)
    configurar._mostrar_permissoes(0)
    assert "- Financeiro › Contas a receber: mnuCnsContasReceber bloqueada em WinConte" in capsys.readouterr().out
    configurar._mostrar_permissoes(1)
    assert capsys.readouterr().out.strip().endswith("(a IA não consulta): nenhuma")


# ---- usuário do MCP conferido com a conta de leitura (conta de login sem permissão na variável)

class _ConnLeitura:
    """Conexão falsa da conta de leitura: devolve as linhas da variável UsrMCPCEOSoftware ou o erro pedido."""

    def __init__(self, variavel=(), erro=None):
        self.variavel, self.erro, self.fechada = variavel, erro, False

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        if self.erro:
            raise configurar.pyodbc.Error("42000", f"[SQL Server]negado {self.erro}")
        return self

    def fetchall(self):
        return [(c,) for c in self.variavel]

    def close(self):
        self.fechada = True


def _pendente():
    return erp.UsuarioErp(codigo=7, nome="ANA", empresas_autorizadas={"1"}, pendente=True)


def test_pendente_vira_usuario_do_mcp_pela_conta_de_leitura(monkeypatch, capsys):
    """Script antigo na base: a conta de leitura lê a variável e o usuário só do MCP passa."""
    conn = _ConnLeitura(("1",))
    monkeypatch.setattr(configurar, "conectar", lambda *a, **k: conn)
    u = configurar._conferir_usuario_mcp(object(), "csagente_leitura", "x", _pendente(), 30)
    assert (u.acesso, u.pendente) == ("usuário do MCP", False) and conn.fechada
    assert "conferido com a conta de leitura" in capsys.readouterr().out


def test_pendente_sem_a_variavel_e_negado(monkeypatch, capsys):
    monkeypatch.setattr(configurar, "conectar", lambda *a, **k: _ConnLeitura(("0",)))
    with pytest.raises(SystemExit):
        configurar._conferir_usuario_mcp(object(), "csagente_leitura", "x", _pendente(), 30)
    assert "Acesso negado" in capsys.readouterr().err


def test_pendente_que_nem_a_conta_de_leitura_le_e_negado(monkeypatch, capsys):
    monkeypatch.setattr(configurar, "conectar", lambda *a, **k: _ConnLeitura(erro="(229)"))
    with pytest.raises(SystemExit):
        configurar._conferir_usuario_mcp(object(), "csagente_leitura", "x", _pendente(), 30)
    err = capsys.readouterr().err
    assert "Acesso negado" in err and "criar_logins_csagente.sql" in err
