"""Testes do registro no Codex (config.toml) e no Antigravity (mcp_config.json)."""

import json
import tomllib

import pytest

from mcpsql import clientes

PY = r"C:\Users\joão\CEOSoftware\mcp-sql\.venv\Scripts\python.exe"
SCRIPT = r"C:\Users\joão\CEOSoftware\mcp-sql\servidor_sql.py"
NOME = "mcp-sql-ceosoftware"

CODEX_EXISTENTE = '''model = "gpt-5"

[mcp_servers.context7]
command = "npx"
args = ["-y", "@upstash/context7-mcp"]

[mcp_servers.sqlserver-ceosoftware]
command = "C:\\\\antigo\\\\python.exe"
args = ["C:\\\\antigo\\\\servidor_sql.py"]

[mcp_servers.sqlserver-ceosoftware.env]
X = "1"

[profiles.rapido]
model = "gpt-5-mini"
'''


# ------------------------------------------------------------------ Codex
def test_codex_cria_arquivo_novo_com_toml_valido(tmp_path):
    """Sem config.toml: cria a pasta e o arquivo, com caminhos do Windows e acentos escapados."""
    cfg = tmp_path / ".codex" / "config.toml"
    clientes.registrar_codex(cfg, NOME, PY, SCRIPT)
    dados = tomllib.loads(cfg.read_text(encoding="utf-8"))
    s = dados["mcp_servers"][NOME]
    assert s["command"] == PY and s["args"] == [SCRIPT]
    assert s["startup_timeout_sec"] == clientes.CODEX_STARTUP_TIMEOUT
    assert s["tool_timeout_sec"] == clientes.CODEX_TOOL_TIMEOUT
    assert not cfg.with_name("config.toml.bak").exists()


def test_codex_preserva_o_resto_e_remove_nome_antigo(tmp_path):
    """Mantém outros servidores e configurações; tira o nome antigo, inclusive a subtabela .env."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(CODEX_EXISTENTE, encoding="utf-8")
    removidos = clientes.registrar_codex(cfg, NOME, PY, SCRIPT, antigos=["sqlserver-ceosoftware"])
    assert removidos == ["sqlserver-ceosoftware"]
    dados = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert dados["model"] == "gpt-5"
    assert dados["profiles"]["rapido"]["model"] == "gpt-5-mini"
    assert set(dados["mcp_servers"]) == {"context7", NOME}
    assert cfg.with_name("config.toml.bak").read_text(encoding="utf-8") == CODEX_EXISTENTE


def test_codex_registrar_duas_vezes_nao_duplica(tmp_path):
    """Reinstalar substitui o bloco (TOML não aceita a mesma tabela duas vezes)."""
    cfg = tmp_path / "config.toml"
    clientes.registrar_codex(cfg, NOME, r"C:\velho\python.exe", SCRIPT)
    clientes.registrar_codex(cfg, NOME, PY, SCRIPT)
    texto = cfg.read_text(encoding="utf-8")
    assert texto.count(f"[mcp_servers.{NOME}]") == 1
    assert texto.count(clientes._COMENTARIO_BLOCO) == 1
    assert tomllib.loads(texto)["mcp_servers"][NOME]["command"] == PY


def test_codex_cabecalho_com_aspas_e_crlf(tmp_path):
    """Reconhece [mcp_servers."nome"] e mantém as quebras de linha CRLF do arquivo."""
    cfg = tmp_path / "config.toml"
    original = f'model = "gpt-5"\r\n\r\n[mcp_servers."{NOME}"]\r\ncommand = "x"\r\n'
    cfg.write_bytes(original.encode("utf-8"))
    clientes.registrar_codex(cfg, NOME, PY, SCRIPT)
    bruto = cfg.read_bytes().decode("utf-8")
    assert "\n" not in bruto.replace("\r\n", "")
    dados = tomllib.loads(bruto)
    assert dados["mcp_servers"][NOME]["command"] == PY


def test_codex_toml_invalido_nao_e_alterado(tmp_path):
    """Arquivo que não é TOML válido fica como está (o usuário corrige à mão)."""
    cfg = tmp_path / "config.toml"
    cfg.write_text("isto nao e = = toml\n", encoding="utf-8")
    with pytest.raises(clientes.ArquivoInvalido):
        clientes.registrar_codex(cfg, NOME, PY, SCRIPT)
    assert cfg.read_text(encoding="utf-8") == "isto nao e = = toml\n"
    assert not cfg.with_name("config.toml.bak").exists()


def test_codex_remover_mantem_os_outros(tmp_path):
    """A desinstalação tira só os nomes do mcp-sql (e o comentário do instalador)."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(CODEX_EXISTENTE, encoding="utf-8")
    clientes.registrar_codex(cfg, NOME, PY, SCRIPT)
    removidos = clientes.remover_codex(cfg, [NOME, "sqlserver-ceosoftware"])
    assert removidos == [NOME, "sqlserver-ceosoftware"]
    texto = cfg.read_text(encoding="utf-8")
    assert clientes._COMENTARIO_BLOCO not in texto
    dados = tomllib.loads(texto)
    assert set(dados["mcp_servers"]) == {"context7"}
    assert dados["profiles"]["rapido"]["model"] == "gpt-5-mini"


def test_codex_remover_sem_arquivo_ou_sem_registro(tmp_path):
    """Nada a remover: não cria nem regrava o arquivo."""
    cfg = tmp_path / "config.toml"
    assert clientes.remover_codex(cfg, [NOME]) == []
    assert not cfg.exists()
    cfg.write_text('model = "gpt-5"\n', encoding="utf-8")
    assert clientes.remover_codex(cfg, [NOME]) == []
    assert not cfg.with_name("config.toml.bak").exists()


def test_codex_nao_confunde_nome_com_prefixo(tmp_path):
    """[mcp_servers.mcp-sql-ceosoftware-teste] não é o mesmo servidor."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[mcp_servers.{NOME}-teste]\ncommand = "y"\n', encoding="utf-8")
    clientes.remover_codex(cfg, [NOME])
    assert f"{NOME}-teste" in tomllib.loads(cfg.read_text(encoding="utf-8"))["mcp_servers"]


# ------------------------------------------------------------------ Antigravity
def test_antigravity_cria_e_preserva(tmp_path):
    """Cria o arquivo; num existente mantém os outros servidores e tira o nome antigo."""
    cfg = tmp_path / ".gemini" / "config" / "mcp_config.json"
    clientes.registrar_antigravity(cfg, NOME, PY, SCRIPT)
    assert json.loads(cfg.read_text(encoding="utf-8")) == {"mcpServers": {NOME: {"command": PY, "args": [SCRIPT]}}}

    cfg.write_text(json.dumps({"mcpServers": {"github": {"serverUrl": "https://x"},
                                              "sqlserver-ceosoftware": {"command": "velho"}},
                               "outra": 1}), encoding="utf-8")
    removidos = clientes.registrar_antigravity(cfg, NOME, PY, SCRIPT, antigos=["sqlserver-ceosoftware"])
    assert removidos == ["sqlserver-ceosoftware"]
    dados = json.loads(cfg.read_text(encoding="utf-8"))
    assert set(dados["mcpServers"]) == {"github", NOME} and dados["outra"] == 1
    assert cfg.with_name("mcp_config.json.bak").exists()


def test_antigravity_aceita_bom_e_recusa_json_invalido(tmp_path):
    """JSON com BOM (editores do Windows) é lido; JSON inválido não é sobrescrito."""
    cfg = tmp_path / "mcp_config.json"
    cfg.write_bytes(b"\xef\xbb\xbf" + json.dumps({"mcpServers": {}}).encode())
    clientes.registrar_antigravity(cfg, NOME, PY, SCRIPT)
    assert NOME in json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]

    cfg.write_text("{ quebrado", encoding="utf-8")
    with pytest.raises(clientes.ArquivoInvalido):
        clientes.registrar_antigravity(cfg, NOME, PY, SCRIPT)
    assert cfg.read_text(encoding="utf-8") == "{ quebrado"


def test_antigravity_remover(tmp_path):
    """Remove só os nomes do mcp-sql."""
    cfg = tmp_path / "mcp_config.json"
    cfg.write_text(json.dumps({"mcpServers": {"github": {}, NOME: {}}}), encoding="utf-8")
    assert clientes.remover_antigravity(cfg, [NOME, "sqlserver-ceosoftware"]) == [NOME]
    assert json.loads(cfg.read_text(encoding="utf-8")) == {"mcpServers": {"github": {}}}
    assert clientes.remover_antigravity(tmp_path / "nao-existe.json", [NOME]) == []


# ------------------------------------------------------------------ linha de comando
@pytest.fixture
def perfil(tmp_path, monkeypatch):
    """Perfil do Windows falso (USERPROFILE) sem CODEX_HOME."""
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return tmp_path


def test_main_registra_e_remove_nos_dois(perfil, capsys):
    """Fluxo do instalar.ps1 e do desinstalar.ps1, incluindo o arquivo de versões antigas do Antigravity."""
    antigo = perfil / ".gemini" / "antigravity" / "mcp_config.json"
    antigo.parent.mkdir(parents=True)
    antigo.write_text("{}", encoding="utf-8")

    assert clientes.main(["registrar", "--nome", NOME, "--python", PY, "--script", SCRIPT,
                          "--antigos", "sqlserver-ceosoftware"]) == 0
    codex = perfil / ".codex" / "config.toml"
    novo = perfil / ".gemini" / "config" / "mcp_config.json"
    assert NOME in tomllib.loads(codex.read_text(encoding="utf-8"))["mcp_servers"]
    for arq in (novo, antigo):
        assert NOME in json.loads(arq.read_text(encoding="utf-8"))["mcpServers"]

    assert clientes.main(["remover", "--nomes", f"{NOME},sqlserver-ceosoftware"]) == 0
    assert "mcp_servers" not in tomllib.loads(codex.read_text(encoding="utf-8"))
    for arq in (novo, antigo):
        assert json.loads(arq.read_text(encoding="utf-8"))["mcpServers"] == {}
    assert "removido" in capsys.readouterr().out


def test_main_respeita_codex_home_e_sem_antigravity(perfil, tmp_path_factory):
    """CODEX_HOME muda a pasta do Codex; --sem-antigravity não toca no .gemini."""
    outra = tmp_path_factory.mktemp("codexhome")
    import os
    os.environ["CODEX_HOME"] = str(outra)
    try:
        assert clientes.main(["registrar", "--nome", NOME, "--python", PY, "--script", SCRIPT,
                              "--sem-antigravity"]) == 0
    finally:
        del os.environ["CODEX_HOME"]
    assert (outra / "config.toml").exists()
    assert not (perfil / ".gemini").exists()


def test_main_falha_num_arquivo_continua_nos_outros(perfil, capsys):
    """config.toml inválido: avisa, devolve 2 e ainda registra no Antigravity."""
    codex = perfil / ".codex" / "config.toml"
    codex.parent.mkdir(parents=True)
    codex.write_text("= quebrado", encoding="utf-8")
    assert clientes.main(["registrar", "--nome", NOME, "--python", PY, "--script", SCRIPT]) == 2
    assert "AVISO Codex" in capsys.readouterr().out
    assert (perfil / ".gemini" / "config" / "mcp_config.json").exists()


def test_main_recusa_nome_invalido(perfil):
    """O nome vira chave TOML sem aspas: só letras, números, '-' e '_'."""
    with pytest.raises(SystemExit):
        clientes.main(["registrar", "--nome", "a]b", "--python", PY, "--script", SCRIPT])
