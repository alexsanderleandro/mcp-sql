"""
PDF do dashboard (gerar_dashboard com pdf=true)
================================================
O dashboard já é um HTML pronto para impressão (A4 paisagem, sem JavaScript, sem nada externo). Para o PDF, o
MCP pede ao próprio navegador do Windows que imprima esse arquivo em PDF, sem abrir janela:

  - usa o Microsoft Edge, que vem com o Windows (e, se ele não existir, o Google Chrome);
  - roda em modo invisível (--headless) com uma pasta de perfil temporária, apagada no fim, para não mexer no
    navegador do usuário nem disputar o perfil dele;
  - os argumentos vão em lista, sem passar por shell, e o arquivo de origem é sempre o HTML que o MCP acabou de
    gravar na pasta de exportações (o caminho nunca vem da IA);
  - --no-pdf-header-footer tira o cabeçalho e o rodapé padrão do navegador (data, endereço do arquivo); o rodapé
    da LGPD vem do CSS do dashboard (@page @bottom-center) e sai em todas as páginas;
  - tempo-limite: um painel grande imprime em poucos segundos; passou de TEMPO_LIMITE, desiste.

Qualquer falha levanta PdfIndisponivel com o motivo em português: quem chama mantém o HTML e orienta o usuário a
imprimir pelo navegador (Imprimir → Salvar como PDF).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, List, Optional

TEMPO_LIMITE = 60  # segundos

# Onde o Edge e o Chrome ficam no Windows (instalação por máquina e por usuário), na ordem de preferência.
_NAVEGADORES = (
    ("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
    ("LOCALAPPDATA", r"Microsoft\Edge\Application\msedge.exe"),
    ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
    ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
    ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe"),
)


class PdfIndisponivel(Exception):
    """Não foi possível gerar o PDF; a mensagem explica o motivo em português."""


def candidatos(ambiente: Optional[dict] = None) -> List[Path]:
    """Caminhos possíveis do Edge e do Chrome, na ordem de preferência (só os que têm a variável definida)."""
    amb = os.environ if ambiente is None else ambiente
    saida: List[Path] = []
    for variavel, relativo in _NAVEGADORES:
        base = amb.get(variavel)
        if base:
            saida.append(Path(base) / relativo)
    return saida


def localizar_navegador(ambiente: Optional[dict] = None,
                        existe: Callable[[Path], bool] = Path.is_file) -> Optional[Path]:
    """O primeiro Edge ou Chrome instalado, ou None."""
    for caminho in candidatos(ambiente):
        if existe(caminho):
            return caminho
    return None


def argumentos(navegador: Path, html: Path, pdf: Path, perfil: Path) -> List[str]:
    """Linha de comando (em lista, sem shell) que imprime `html` em `pdf`."""
    return [
        str(navegador),
        "--headless",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-background-networking",
        f"--user-data-dir={perfil}",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf}",
        html.resolve().as_uri(),
    ]


def _eh_pdf(caminho: Path) -> bool:
    """O arquivo existe, não está vazio e começa como um PDF."""
    try:
        with open(caminho, "rb") as f:
            return f.read(5) == b"%PDF-"
    except OSError:
        return False


def gerar_pdf(html: Path, pdf: Path, navegador: Optional[Path] = None, tempo_limite: int = TEMPO_LIMITE,
              executar: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> Path:
    """Imprime o dashboard `html` em `pdf` com o Edge (ou o Chrome) e devolve o caminho do PDF.

    Levanta PdfIndisponivel se não houver navegador, se ele falhar ou demorar demais, ou se o arquivo gerado não
    for um PDF. Um PDF incompleto que tenha ficado no lugar é apagado.
    """
    nav = navegador or localizar_navegador()
    if nav is None:
        raise PdfIndisponivel("o Microsoft Edge (nem o Google Chrome) não foi encontrado neste computador")
    perfil = Path(tempfile.mkdtemp(prefix="mcpsql_pdf_"))
    opcoes = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform == "win32" else {}
    try:
        try:
            pdf.unlink(missing_ok=True)
            executar(argumentos(nav, html, pdf, perfil), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, timeout=tempo_limite, check=False, shell=False, **opcoes)
        except subprocess.TimeoutExpired:
            pdf.unlink(missing_ok=True)
            raise PdfIndisponivel(f"o navegador demorou mais de {tempo_limite} segundos para gerar o PDF")
        except OSError as e:
            raise PdfIndisponivel(f"não foi possível abrir o navegador ({e.strerror or e})")
        if not _eh_pdf(pdf):
            pdf.unlink(missing_ok=True)
            raise PdfIndisponivel("o navegador não gerou o arquivo PDF")
        return pdf
    finally:
        shutil.rmtree(perfil, ignore_errors=True)
