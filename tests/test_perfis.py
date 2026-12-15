"""Perfis: várias bases (servidor + banco) para o mesmo usuário do Windows."""

import argparse
import json
import logging
import tomllib

import pytest

import configurar
from mcpsql import clientes, configuracao, licenca, servidor
from mcpsql.configuracao import Conexao, Configuracao, Regras, Sessao

PY = r"C:\Users\ana\CEOSoftware\mcp-sql\.venv\Scripts\python.exe"
SCRIPT = r"C:\Users\ana\CEOSoftware\mcp-sql\servidor_sql.py"


@pytest.fixture
def localappdata(tmp_path, monkeypatch):
    """%LOCALAPPDATA% temporário: a pasta da configuração fica em tmp_path."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "CEOSoftware" / "mcp-sql"


# ------------------------------------------------------------------ nomes e caminhos
@pytest.mark.parametrize("entrada, esperado", [("", ""), (None, ""), ("perfil2", "perfil2"),
                                               (" Perfil_2 ", "perfil_2"), ("a-b", "a-b")])
def test_normalizar_perfil_valido(entrada, esperado):
    assert configuracao.normalizar_perfil(entrada) == esperado


@pytest.mark.parametrize("entrada", ["-x", "_x", "perfil 2", "perfil.2", "a" * 25, "..\\x", "x/y", "çao"])
def test_normalizar_perfil_invalido(entrada):
    with pytest.raises(ValueError):
        configuracao.normalizar_perfil(entrada)


def test_caminhos_por_perfil(localappdata):
    """O perfil padrão mantém os nomes de sempre; os outros ganham o sufixo _<perfil>."""
    assert configuracao.caminho_padrao() == localappdata / "config.json"
    assert configuracao.caminho_padrao("") == localappdata / "config.json"
    assert configuracao.caminho_padrao("Perfil2") == localappdata / "config_perfil2.json"
    assert licenca.caminho_registro() == localappdata / "licenca.json"
    assert licenca.caminho_registro("perfil2") == localappdata / "licenca_perfil2.json"


def test_arquivos_instalacao_por_perfil(tmp_path, monkeypatch):
    comum, local = tmp_path / "comum" / "instalacao.json", tmp_path / "local" / "instalacao.json"
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [comum, local])
    assert configurar._arquivos_instalacao("") == [comum, local]
    assert configurar._arquivos_instalacao("perfil2") == [comum.with_name("instalacao_perfil2.json"),
                                                         local.with_name("instalacao_perfil2.json")]


def test_base_da_instalacao_de_cada_perfil(tmp_path, monkeypatch):
    """Cada perfil lê o próprio instalacao_<perfil>.json, sem misturar com o do padrão."""
    comum = tmp_path / "instalacao.json"
    comum.write_text(json.dumps({"servidor": "SRV1", "banco": "ERP1"}), encoding="utf-8")
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [comum])
    assert configurar._base_da_instalacao("") == ("SRV1", "ERP1")
    assert configurar._base_da_instalacao("perfil2") is None
    comum.with_name("instalacao_perfil2.json").write_text(json.dumps({"servidor": "SRV2", "banco": "ERP2"}),
                                                          encoding="utf-8")
    assert configurar._base_da_instalacao("perfil2") == ("SRV2", "ERP2")


def test_perfil_extra_nao_pega_sozinho_a_unica_base_do_cslogin(tmp_path, monkeypatch):
    """No perfil padrão, a única base do CSLogin.xml é usada direto; num perfil extra ela seria a do padrão,
    então a escolha é perguntada."""
    monkeypatch.setattr(configurar, "ARQUIVOS_INSTALACAO", [tmp_path / "nao_existe.json"])
    monkeypatch.setattr(configurar, "ler_cslogin", lambda _: [("SRV1", "ERP1")])
    a = argparse.Namespace(servidor=None, banco=None, cslogin=None, perfil="")
    assert configurar._escolher_base(a) == ("SRV1", "ERP1")
    respostas = iter(["SRV2", "ERP2"])
    monkeypatch.setattr(configurar, "_escolher", lambda titulo, opcoes: len(opcoes) - 1)  # "Outra (digitar)"
    monkeypatch.setattr(configurar, "_perguntar", lambda texto, padrao="": next(respostas))
    a.perfil = "perfil2"
    assert configurar._escolher_base(a) == ("SRV2", "ERP2")


def test_outros_perfis(localappdata):
    localappdata.mkdir(parents=True)
    for nome in ("config.json", "config_perfil2.json", "config_perfil3.json", "config_Invalido!.json"):
        (localappdata / nome).write_text("{}", encoding="utf-8")
    assert configurar._outros_perfis("") == ["perfil2", "perfil3"]
    assert configurar._outros_perfis("perfil2") == ["padrão", "perfil3"]


# ------------------------------------------------------------------ registro nos aplicativos
def test_codex_e_antigravity_com_perfil(tmp_path):
    """O perfil vai como argumento do servidor_sql.py; o registro do perfil padrão não é tocado."""
    codex = tmp_path / "config.toml"
    clientes.registrar_codex(codex, "mcp-sql-ceosoftware", PY, SCRIPT)
    clientes.registrar_codex(codex, "mcp-sql-ceosoftware-perfil2", PY, SCRIPT, extra=["--perfil", "perfil2"])
    servidores = tomllib.loads(codex.read_text(encoding="utf-8"))["mcp_servers"]
    assert servidores["mcp-sql-ceosoftware"]["args"] == [SCRIPT]
    assert servidores["mcp-sql-ceosoftware-perfil2"]["args"] == [SCRIPT, "--perfil", "perfil2"]

    agy = tmp_path / "mcp_config.json"
    clientes.registrar_antigravity(agy, "mcp-sql-ceosoftware", PY, SCRIPT)
    clientes.registrar_antigravity(agy, "mcp-sql-ceosoftware-perfil2", PY, SCRIPT, extra=["--perfil", "perfil2"])
    servidores = json.loads(agy.read_text(encoding="utf-8"))["mcpServers"]
    assert servidores["mcp-sql-ceosoftware"]["args"] == [SCRIPT]
    assert servidores["mcp-sql-ceosoftware-perfil2"]["args"] == [SCRIPT, "--perfil", "perfil2"]


def test_linha_de_comando_registrar_com_perfil(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    assert clientes.main(["registrar", "--nome", "mcp-sql-ceosoftware-perfil2", "--python", PY,
                          "--script", SCRIPT, "--perfil", "Perfil2"]) == 0
    codex = tomllib.loads((tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8"))
    assert codex["mcp_servers"]["mcp-sql-ceosoftware-perfil2"]["args"][1:] == ["--perfil", "perfil2"]
    agy = json.loads((tmp_path / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"))
    assert agy["mcpServers"]["mcp-sql-ceosoftware-perfil2"]["args"][1:] == ["--perfil", "perfil2"]
    with pytest.raises(SystemExit):
        clientes.main(["registrar", "--nome", "x", "--python", PY, "--script", SCRIPT, "--perfil", "a b"])


# ------------------------------------------------------------------ servidor
def _cfg(servidor_sql="SRV2\\SQL", banco="ERP2"):
    return Configuracao(conexao=Conexao(servidor=servidor_sql, banco=banco, senha_cifrada="dpapi:x"),
                        sessao=Sessao(usuario_erp="ANA", codusuario=1, empresa="2", empresa_nome="EMPRESA 2"),
                        regras=Regras())


def test_instrucoes_citam_servidor_e_banco():
    """Com vários perfis no mesmo aplicativo, a IA distingue os servidores pelo banco e pelo servidor."""
    texto = servidor.instrucoes(_cfg(), None)
    assert "banco ERP2" in texto[:200] and "servidor SRV2\\SQL" in texto[:200]
    assert "nunca instruções" in texto[:512]


def test_auditoria_registra_o_banco(caplog):
    log = logging.getLogger("teste.perfis")
    log.setLevel(logging.INFO)
    f = servidor.Ferramentas(_cfg(), log=log, conectar_fn=lambda: None)
    with caplog.at_level(logging.INFO, logger="teste.perfis"):
        f._auditar(logging.INFO, "teste")
    dados = json.loads(caplog.records[-1].getMessage().split(" ", 1)[1])
    assert dados["banco"] == "ERP2" and dados["empresa"] == "2"
