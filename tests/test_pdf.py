"""PDF do dashboard (mcpsql/pdf.py): onde acha o navegador, como chama e o que faz quando falha."""

import subprocess
from pathlib import Path

import pytest

from mcpsql import pdf


def _html(tmp_path):
    h = tmp_path / "painel.html"
    h.write_text("<!DOCTYPE html><html><body>ok</body></html>", encoding="utf-8")
    return h


def test_candidatos_na_ordem_edge_primeiro_e_so_com_variavel():
    amb = {"ProgramFiles(x86)": r"C:\PF86", "LOCALAPPDATA": r"C:\Users\a\AppData\Local"}
    nomes = [str(c) for c in pdf.candidatos(amb)]
    assert nomes[0] == r"C:\PF86\Microsoft\Edge\Application\msedge.exe"
    assert any(n.endswith("chrome.exe") for n in nomes)
    assert not any("ProgramFiles" in n for n in nomes)  # variável ausente não vira caminho


def test_localizar_devolve_o_primeiro_que_existe_ou_none():
    amb = {"ProgramFiles": r"C:\PF", "LOCALAPPDATA": r"C:\L"}
    chrome = Path(r"C:\PF\Google\Chrome\Application\chrome.exe")
    assert pdf.localizar_navegador(amb, existe=lambda p: p == chrome) == chrome
    assert pdf.localizar_navegador(amb, existe=lambda p: False) is None


def test_argumentos_imprimem_sem_cabecalho_com_perfil_temporario(tmp_path):
    args = pdf.argumentos(Path(r"C:\Edge\msedge.exe"), _html(tmp_path), tmp_path / "s.pdf", tmp_path / "perfil")
    assert args[0] == r"C:\Edge\msedge.exe" and "--headless" in args
    assert "--no-pdf-header-footer" in args
    assert f"--print-to-pdf={tmp_path / 's.pdf'}" in args
    assert f"--user-data-dir={tmp_path / 'perfil'}" in args
    assert args[-1].startswith("file:///") and args[-1].endswith("painel.html")


def test_gera_o_pdf_sem_shell_e_apaga_o_perfil(tmp_path):
    chamadas = []

    def executar(args, **kw):
        chamadas.append((args, kw))
        perfil = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
        assert perfil.is_dir()  # o perfil temporário existe enquanto o navegador roda
        Path(next(a for a in args if a.startswith("--print-to-pdf=")).split("=", 1)[1]).write_bytes(b"%PDF-1.7 x")
        return subprocess.CompletedProcess(args, 0)

    saida = pdf.gerar_pdf(_html(tmp_path), tmp_path / "s.pdf", navegador=Path("msedge.exe"), executar=executar)
    assert saida == tmp_path / "s.pdf" and saida.read_bytes().startswith(b"%PDF-")
    args, kw = chamadas[0]
    assert isinstance(args, list) and kw["shell"] is False and kw["timeout"] == pdf.TEMPO_LIMITE
    perfil = Path(next(a for a in args if a.startswith("--user-data-dir=")).split("=", 1)[1])
    assert not perfil.exists()  # apagado no fim


def test_sem_navegador_explica(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "localizar_navegador", lambda: None)
    with pytest.raises(pdf.PdfIndisponivel, match="Edge"):
        pdf.gerar_pdf(_html(tmp_path), tmp_path / "s.pdf")


@pytest.mark.parametrize("efeito, trecho", [
    ("timeout", "demorou mais de"),
    ("oserror", "não foi possível abrir o navegador"),
    ("vazio", "não gerou o arquivo PDF"),
    ("nao_pdf", "não gerou o arquivo PDF"),
    ("nada", "não gerou o arquivo PDF"),
])
def test_falhas_viram_pdf_indisponivel_sem_deixar_arquivo(tmp_path, efeito, trecho):
    destino = tmp_path / "s.pdf"

    def executar(args, **kw):
        if efeito == "timeout":
            destino.write_bytes(b"%PDF-incompleto")
            raise subprocess.TimeoutExpired(args, kw["timeout"])
        if efeito == "oserror":
            raise OSError(2, "arquivo não encontrado")
        if efeito == "vazio":
            destino.write_bytes(b"")
        elif efeito == "nao_pdf":
            destino.write_bytes(b"<html>erro</html>")
        return subprocess.CompletedProcess(args, 1)

    with pytest.raises(pdf.PdfIndisponivel, match=trecho):
        pdf.gerar_pdf(_html(tmp_path), destino, navegador=Path("msedge.exe"), executar=executar)
    assert not destino.exists()
