"""
Registro do servidor MCP nos aplicativos de IA além do Claude: OpenAI Codex e Google Antigravity.
==============================================================================================
O servidor é o mesmo para todos (MCP via stdio); muda só o arquivo onde cada aplicativo procura
a lista de servidores:

    Codex        %CODEX_HOME%\\config.toml, ou %USERPROFILE%\\.codex\\config.toml
                 (compartilhado pelo Codex CLI, extensão de IDE e app desktop)
                 [mcp_servers.<nome>]  command / args / startup_timeout_sec / tool_timeout_sec
    Antigravity  %USERPROFILE%\\.gemini\\config\\mcp_config.json  (IDE, app e CLI agy)
                 {"mcpServers": {"<nome>": {"command": ..., "args": [...]}}}
                 Se existir o arquivo de versões antigas (.gemini\\antigravity\\mcp_config.json),
                 ele é atualizado também.

O registro é feito mesmo que o aplicativo ainda não esteja instalado: o arquivo fica pronto e o
usuário conecta o provedor de sua preferência quando quiser. Nenhuma senha vai para esses
arquivos: só o caminho do Python do .venv e do servidor_sql.py.

Usa só a biblioteca padrão, para rodar com qualquer Python (inclusive na desinstalação, depois
que o .venv já não existir) e sem depender do pacote mcpsql no sys.path:

    python -I mcpsql\\clientes.py registrar --nome N --python P --script S [--perfil X] [--antigos A,B] [--sem-codex] [--sem-antigravity]
    python -I mcpsql\\clientes.py remover --nomes N,A [--sem-codex] [--sem-antigravity]

Antes de alterar um arquivo existente grava uma cópia em <arquivo>.bak. Arquivo que não pode ser
lido com segurança (JSON/TOML inválido) não é alterado: o comando avisa e termina com código 2.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

try:  # Python 3.11+: confere o TOML gravado
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10
    tomllib = None

# Codex: o servidor importa mcp/sqlglot e pode demorar mais que o padrão (10 s) num TS carregado;
# a consulta tem timeout próprio de até 60 s no SQL Server, mais a conexão.
CODEX_STARTUP_TIMEOUT = 30
CODEX_TOOL_TIMEOUT = 120

NOME_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Mesma regra de mcpsql/configuracao.py (PERFIL_VALIDO); repetida aqui porque este script só usa a biblioteca padrão.
PERFIL_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")


class ArquivoInvalido(Exception):
    """O arquivo de configuração do aplicativo existe, mas não pode ser lido com segurança."""


# ------------------------------------------------------------------ caminhos
def home() -> Path:
    """Pasta do perfil do usuário (USERPROFILE no Windows)."""
    return Path(os.environ.get("USERPROFILE") or Path.home())


def caminho_codex() -> Path:
    """config.toml do Codex: %CODEX_HOME% quando definido, senão ~/.codex."""
    base = os.environ.get("CODEX_HOME")
    return (Path(base) if base else home() / ".codex") / "config.toml"


def caminhos_antigravity() -> List[Path]:
    """mcp_config.json global do Antigravity; inclui o caminho de versões antigas se ele existir."""
    atual = home() / ".gemini" / "config" / "mcp_config.json"
    antigo = home() / ".gemini" / "antigravity" / "mcp_config.json"
    return [atual] + ([antigo] if antigo.exists() else [])


# ------------------------------------------------------------------ utilidades de arquivo
def _ler_texto(caminho: Path) -> str:
    """Conteúdo do arquivo (UTF-8, com ou sem BOM); vazio se não existir."""
    if not caminho.exists():
        return ""
    with open(caminho, encoding="utf-8-sig", newline="") as f:  # newline="": mantém CRLF
        return f.read()


def _gravar_texto(caminho: Path, texto: str) -> None:
    """Grava em UTF-8 sem BOM, guardando a versão anterior em .bak e trocando o arquivo de uma vez."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if caminho.exists():
        shutil.copy2(caminho, caminho.with_name(caminho.name + ".bak"))
    tmp = caminho.with_name(caminho.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(texto)
    os.replace(tmp, caminho)


def _quebra(texto: str) -> str:
    """Quebra de linha usada no arquivo (preserva CRLF de arquivos do Windows)."""
    return "\r\n" if "\r\n" in texto else "\n"


# ------------------------------------------------------------------ Codex (TOML)
def _toml_str(valor: str) -> str:
    """String básica TOML; o escape de JSON é válido em TOML (\\\\, \\", \\n, \\uXXXX)."""
    return json.dumps(valor, ensure_ascii=False)


def _cabecalho_do_servidor(nome: str) -> re.Pattern:
    """Reconhece [mcp_servers.<nome>] e suas subtabelas ([mcp_servers.<nome>.env] etc.)."""
    n = re.escape(nome)
    return re.compile(
        r"^\s*\[\s*mcp_servers\s*\.\s*(?:" + n + r'|"' + n + r'"|\'' + n + r"')\s*(?:\.[^\]]*)?\]\s*(?:#.*)?$")


_CABECALHO = re.compile(r"^\s*\[")


def remover_toml(texto: str, nome: str) -> Tuple[str, bool]:
    """Remove do config.toml as tabelas do servidor `nome`. Devolve (texto, se removeu algo)."""
    alvo = _cabecalho_do_servidor(nome)
    linhas = texto.splitlines(keepends=True)
    saida: List[str] = []
    dentro = removeu = False
    for linha in linhas:
        if _CABECALHO.match(linha):
            dentro = bool(alvo.match(linha.rstrip("\r\n")))
            removeu = removeu or dentro
        if not dentro:
            saida.append(linha)
    novo = "".join(saida)
    if removeu:  # não deixa linhas em branco acumuladas no fim
        q = _quebra(texto)
        novo = novo.rstrip() + (q if novo.strip() else "")
    return novo, removeu


def bloco_toml(nome: str, python: str, script: str, quebra: str = "\n", extra: Sequence[str] = ()) -> str:
    """Tabela [mcp_servers.<nome>] do servidor para o config.toml do Codex."""
    linhas = [
        "# mcp-sql (CEOSoftware): consulta somente leitura ao banco do ERP. Gerado pelo instalar.ps1.",
        f"[mcp_servers.{nome}]",
        f"command = {_toml_str(python)}",
        f"args = [{', '.join(_toml_str(a) for a in [script, *extra])}]",
        f"startup_timeout_sec = {CODEX_STARTUP_TIMEOUT}",
        f"tool_timeout_sec = {CODEX_TOOL_TIMEOUT}",
    ]
    return quebra.join(linhas) + quebra


_COMENTARIO_BLOCO = "# mcp-sql (CEOSoftware):"


def _sem_comentario_orfao(texto: str) -> str:
    """Retira a linha de comentário que o instalador põe antes do bloco, quando o bloco já foi removido."""
    linhas = texto.splitlines(keepends=True)
    saida = []
    for i, linha in enumerate(linhas):
        if linha.startswith(_COMENTARIO_BLOCO):
            seguinte = next((l for l in linhas[i + 1:] if l.strip()), "")
            if not seguinte.lstrip().startswith("[mcp_servers."):
                continue
        saida.append(linha)
    return "".join(saida)


def _conferir_toml(texto: str, nome: Optional[str], python: str = "", script: str = "",
                   extra: Sequence[str] = ()) -> None:
    """Confere que o TOML continua válido e, se `nome`, que o servidor ficou como gravado."""
    if tomllib is None:
        return
    try:
        dados = tomllib.loads(texto)
    except tomllib.TOMLDecodeError as e:
        raise ArquivoInvalido(f"TOML inválido: {e}") from e
    if nome is not None:
        s = dados.get("mcp_servers", {}).get(nome, {})
        if s.get("command") != python or s.get("args") != [script, *extra]:
            raise ArquivoInvalido(f"o servidor '{nome}' não ficou registrado como esperado")


def registrar_codex(caminho: Path, nome: str, python: str, script: str, antigos: Iterable[str] = (),
                    extra: Sequence[str] = ()) -> List[str]:
    """Registra o servidor no config.toml do Codex (substitui o registro anterior). Devolve os antigos removidos."""
    original = _ler_texto(caminho)
    if original.strip():
        _conferir_toml(original, None)
    texto, removidos = original, []
    for n in [nome, *antigos]:
        texto, saiu = remover_toml(texto, n)
        if saiu and n != nome:
            removidos.append(n)
    texto = _sem_comentario_orfao(texto)
    q = _quebra(original)
    if texto.strip():
        texto = texto.rstrip() + q + q
    texto += bloco_toml(nome, python, script, q, extra)
    _conferir_toml(texto, nome, python, script, extra)
    _gravar_texto(caminho, texto)
    return removidos


def remover_codex(caminho: Path, nomes: Iterable[str]) -> List[str]:
    """Remove os servidores do config.toml do Codex. Devolve os nomes que estavam registrados."""
    if not caminho.exists():
        return []
    original = _ler_texto(caminho)
    texto, removidos = original, []
    for n in nomes:
        texto, saiu = remover_toml(texto, n)
        if saiu:
            removidos.append(n)
    if removidos:
        texto = _sem_comentario_orfao(texto)
        _conferir_toml(texto, None)
        _gravar_texto(caminho, texto)
    return removidos


# ------------------------------------------------------------------ Antigravity (JSON)
def _ler_json(caminho: Path) -> Dict:
    """mcp_config.json como dicionário ({} se não existir ou estiver vazio)."""
    texto = _ler_texto(caminho)
    if not texto.strip():
        return {}
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as e:
        raise ArquivoInvalido(f"JSON inválido: {e}") from e
    if not isinstance(dados, dict) or not isinstance(dados.get("mcpServers", {}), dict):
        raise ArquivoInvalido("formato inesperado (esperado um objeto com 'mcpServers')")
    return dados


def _gravar_json(caminho: Path, dados: Dict) -> None:
    """Grava o JSON indentado, mantendo acentos."""
    _gravar_texto(caminho, json.dumps(dados, ensure_ascii=False, indent=2) + "\n")


def registrar_antigravity(caminho: Path, nome: str, python: str, script: str, antigos: Iterable[str] = (),
                          extra: Sequence[str] = ()) -> List[str]:
    """Registra o servidor no mcp_config.json do Antigravity. Devolve os antigos removidos."""
    dados = _ler_json(caminho)
    servidores = dados.setdefault("mcpServers", {})
    removidos = [n for n in antigos if n != nome and servidores.pop(n, None) is not None]
    servidores[nome] = {"command": python, "args": [script, *extra]}
    _gravar_json(caminho, dados)
    return removidos


def remover_antigravity(caminho: Path, nomes: Iterable[str]) -> List[str]:
    """Remove os servidores do mcp_config.json do Antigravity. Devolve os nomes que estavam registrados."""
    if not caminho.exists():
        return []
    dados = _ler_json(caminho)
    servidores = dados.get("mcpServers", {})
    removidos = [n for n in nomes if servidores.pop(n, None) is not None]
    if removidos:
        _gravar_json(caminho, dados)
    return removidos


# ------------------------------------------------------------------ linha de comando
def _lista(valor: str) -> List[str]:
    """'a,b' -> ['a', 'b'], validando cada nome."""
    nomes = [n.strip() for n in (valor or "").split(",") if n.strip()]
    for n in nomes:
        if not NOME_VALIDO.match(n):
            raise SystemExit(f"Nome de servidor inválido: {n!r} (use letras, números, '-' ou '_').")
    return nomes


def _executar(rotulo: str, caminho: Path, acao: Callable[[], str]) -> bool:
    """Executa uma alteração de arquivo e mostra o resultado. Devolve False em caso de falha."""
    try:
        print(f"{rotulo}: {acao()} ({caminho})")
        return True
    except (ArquivoInvalido, OSError) as e:
        print(f"AVISO {rotulo}: arquivo não alterado ({caminho}): {e}")
        return False


def _msg_registro(nome: str, removidos: List[str]) -> str:
    """Mensagem do registro, citando os nomes antigos removidos."""
    return f"servidor '{nome}' registrado" + (f"; removido o registro antigo {', '.join(removidos)}" if removidos else "")


def _msg_remocao(removidos: List[str]) -> str:
    """Mensagem da remoção."""
    return f"removido {', '.join(removidos)}" if removidos else "não estava registrado"


def main(argv: Optional[List[str]] = None) -> int:
    """Ponto de entrada da linha de comando (ver docstring do módulo). Código 2 se algum arquivo falhou."""
    p = argparse.ArgumentParser(description="Registro do mcp-sql no Codex e no Antigravity.")
    sub = p.add_subparsers(dest="comando", required=True)
    r = sub.add_parser("registrar")
    r.add_argument("--nome", required=True)
    r.add_argument("--python", required=True)
    r.add_argument("--script", required=True)
    r.add_argument("--antigos", default="")
    r.add_argument("--perfil", default="", help="perfil passado ao servidor_sql.py (--perfil <nome>)")
    d = sub.add_parser("remover")
    d.add_argument("--nomes", required=True)
    for s in (r, d):
        s.add_argument("--sem-codex", action="store_true")
        s.add_argument("--sem-antigravity", action="store_true")
    a = p.parse_args(argv)
    destinos = []
    if not a.sem_codex:
        destinos.append(("Codex", caminho_codex(), registrar_codex, remover_codex))
    if not a.sem_antigravity:
        destinos += [("Antigravity", c, registrar_antigravity, remover_antigravity) for c in caminhos_antigravity()]

    ok = True
    if a.comando == "registrar":
        nomes = _lista(a.nome)
        if len(nomes) != 1:
            raise SystemExit("Informe um único nome em --nome.")
        nome, antigos = nomes[0], _lista(a.antigos)
        python, script = str(Path(a.python).resolve()), str(Path(a.script).resolve())
        perfil = a.perfil.strip().lower()
        if perfil and not PERFIL_VALIDO.match(perfil):
            raise SystemExit(f"Perfil inválido: {a.perfil!r}.")
        extra = ["--perfil", perfil] if perfil else []
        for rotulo, caminho, registrar, _ in destinos:
            ok &= _executar(rotulo, caminho, lambda c=caminho, f=registrar: _msg_registro(
                nome, f(c, nome, python, script, antigos, extra)))
    else:
        nomes = _lista(a.nomes)
        for rotulo, caminho, _, remover in destinos:
            ok &= _executar(rotulo, caminho, lambda c=caminho, f=remover: _msg_remocao(f(c, nomes)))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
