"""
Atualiza a versão do mcp-sql (version.py) e a propaga para o README.md
======================================================================
Formato: "AA.MM.DD rev. N". No mesmo dia a revisão é incrementada; num dia novo volta a "rev. 1".

Rode antes de cada commit/entrega:
    python update_version.py

A versão aparece para o Claude (campo `version` do servidor MCP), no log de auditoria, no
`configurar.py --mostrar` e no início do instalar.ps1 / desinstalar.ps1.
"""

from datetime import datetime
from pathlib import Path
import re

VERSION_FILE = Path(__file__).with_name("version.py")
PROPAGAR_PARA = Path(__file__).with_name("README.md")
MARCADOR = re.compile(r"^> Versão: .*$", re.MULTILINE)


def proxima_versao(conteudo_atual: str, hoje: str) -> str:
    """Próxima versão: incrementa a revisão se a data do version.py é `hoje`, senão começa em rev. 1."""
    rev = 1
    m = re.search(r"(\d{2}\.\d{2}\.\d{2}) rev\. (\d+)", conteudo_atual or "")
    if m:
        data_antiga, rev_antigo = m.groups()
        rev = int(rev_antigo) + 1 if data_antiga == hoje else 1
    return f"{hoje} rev. {rev}"


def gerar_versao() -> str:
    """Grava a nova versão no version.py, propaga para o README.md e devolve a versão."""
    hoje = datetime.now().strftime("%y.%m.%d")
    atual = VERSION_FILE.read_text(encoding="utf-8") if VERSION_FILE.exists() else ""
    versao = proxima_versao(atual, hoje)
    VERSION_FILE.write_text(f'VERSION = "{versao}"\n', encoding="utf-8")
    print(f"Versao atualizada para: {versao}")
    _propagar(versao)
    return versao


def _propagar(versao: str) -> None:
    """Troca a linha '> Versão: ...' do README.md pela versão nova (avisa se o marcador não existir)."""
    if not PROPAGAR_PARA.exists():
        print(f"Aviso: {PROPAGAR_PARA} nao encontrado - versao nao propagada.")
        return
    conteudo = PROPAGAR_PARA.read_text(encoding="utf-8")
    novo, n = MARCADOR.subn(f"> Versão: {versao}", conteudo, count=1)
    if n == 0:
        print(f"Aviso: marcador '> Versão: ...' nao encontrado em {PROPAGAR_PARA}.")
        return
    PROPAGAR_PARA.write_text(novo, encoding="utf-8")
    print(f"{PROPAGAR_PARA.name} atualizado para: {versao}")


if __name__ == "__main__":
    gerar_versao()
