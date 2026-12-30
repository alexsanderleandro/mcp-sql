"""
Gera mcpsql/rodape_lgpd.png: o aviso da LGPD em imagem, para o rodapé de impressão das planilhas
=================================================================================================
O Excel limita o texto do rodapé a 255 caracteres, e o aviso da LGPD (exportacao.RODAPE_LGPD) tem 287. Por isso o
rodapé da planilha usa uma imagem com o texto. Este script desenha essa imagem com o Microsoft Edge (sem janela):

  - largura de 17 cm (cabe na área útil de uma folha A4 em pé ou deitada), fonte 7 em itálico, centralizada;
  - 300 dpi (o PNG leva a densidade no bloco pHYs; o xlsxwriter usa esse valor para dar à imagem o tamanho real).

Rode de novo só se o texto da LGPD mudar, e confira a imagem antes do commit:

    .\\.venv\\Scripts\\python.exe ferramentas\\gerar_rodape_lgpd.py
"""

from __future__ import annotations

import html
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from mcpsql import exportacao, pdf  # noqa: E402

LARGURA_PX = 642          # 17 cm a 96 pontos por polegada (cabe na folha A4 em pé com as margens do Excel)
ALTURA_PX = 26            # duas linhas de fonte 7 (confira a imagem: o texto não pode ser cortado)
DPI = 300
ESCALA = DPI / 96         # o Edge desenha a 300 dpi: 642 px viram 2006 px


def _com_dpi(png: bytes, dpi: int) -> bytes:
    """Devolve o PNG com o bloco pHYs (densidade em pixels por metro), trocando o que houver."""
    assinatura, resto = png[:8], png[8:]
    blocos = []
    while resto:
        tamanho = struct.unpack(">I", resto[:4])[0]
        tipo = resto[4:8]
        bloco = resto[:12 + tamanho]
        resto = resto[12 + tamanho:]
        if tipo != b"pHYs":
            blocos.append((tipo, bloco))
    por_metro = round(dpi / 0.0254)
    dados = struct.pack(">IIB", por_metro, por_metro, 1)
    phys = struct.pack(">I", len(dados)) + b"pHYs" + dados + struct.pack(">I", zlib.crc32(b"pHYs" + dados))
    saida = [assinatura]
    for tipo, bloco in blocos:
        saida.append(bloco)
        if tipo == b"IHDR":
            saida.append(phys)
    return b"".join(saida)


def main() -> int:
    """Desenha a imagem com o Edge e grava em mcpsql/rodape_lgpd.png."""
    navegador = pdf.localizar_navegador()
    if navegador is None:
        print("Microsoft Edge não encontrado.")
        return 1
    temp = Path(tempfile.mkdtemp(prefix="rodape_lgpd_"))
    try:
        pagina = temp / "rodape.html"
        pagina.write_text(
            "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
            "html,body{margin:0;background:#fff}"
            f"p{{margin:0;width:{LARGURA_PX}px;font:italic 7pt/1.25 Calibri,'Segoe UI',sans-serif;"
            "text-align:center;color:#333}"
            f"</style></head><body><p>{html.escape(exportacao.RODAPE_LGPD)}</p></body></html>",
            encoding="utf-8")
        imagem = temp / "rodape.png"
        subprocess.run([str(navegador), "--headless", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                        f"--user-data-dir={temp / 'perfil'}", f"--window-size={LARGURA_PX},{ALTURA_PX}",
                        f"--force-device-scale-factor={ESCALA}", "--default-background-color=ffffffff",
                        f"--screenshot={imagem}", pagina.as_uri()],
                       check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        destino = exportacao.RODAPE_LGPD_IMAGEM
        destino.write_bytes(_com_dpi(imagem.read_bytes(), DPI))
        largura, altura = struct.unpack(">II", destino.read_bytes()[16:24])
        print(f"{destino}: {largura} x {altura} px a {DPI} dpi "
              f"({largura / DPI * 2.54:.1f} x {altura / DPI * 2.54:.2f} cm)")
        return 0
    finally:
        shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
