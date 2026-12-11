"""Versionamento: formato do version.py, regra de revisão e propagação para o README."""

import re

import update_version
import version


def test_version_py_no_formato_esperado():
    """version.py tem VERSION no formato 'AA.MM.DD rev. N'."""
    assert re.fullmatch(r"\d{2}\.\d{2}\.\d{2} rev\. \d+", version.VERSION)


def test_mesmo_dia_incrementa_revisao():
    """No mesmo dia, a revisão sobe uma unidade."""
    assert update_version.proxima_versao('VERSION = "26.12.11 rev. 3"\n', "26.12.11") == "26.12.11 rev. 4"


def test_dia_novo_ou_arquivo_vazio_volta_para_rev_1():
    """Num dia novo, ou sem version.py, a revisão recomeça em 1."""
    assert update_version.proxima_versao('VERSION = "26.12.10 rev. 9"\n', "26.12.11") == "26.12.11 rev. 1"
    assert update_version.proxima_versao("", "26.12.11") == "26.12.11 rev. 1"


def test_gerar_versao_grava_e_propaga(tmp_path, monkeypatch):
    """gerar_versao grava o version.py e troca só a linha '> Versão:' do README."""
    arq_versao, readme = tmp_path / "version.py", tmp_path / "README.md"
    arq_versao.write_text('VERSION = "00.01.01 rev. 5"\n', encoding="utf-8")
    readme.write_text("# Título\n\n> Versão: 00.01.01 rev. 5\n\nTexto com > Versão: no meio.\n", encoding="utf-8")
    monkeypatch.setattr(update_version, "VERSION_FILE", arq_versao)
    monkeypatch.setattr(update_version, "PROPAGAR_PARA", readme)
    nova = update_version.gerar_versao()
    assert nova.endswith("rev. 1")
    assert arq_versao.read_text(encoding="utf-8") == f'VERSION = "{nova}"\n'
    assert readme.read_text(encoding="utf-8") == f"# Título\n\n> Versão: {nova}\n\nTexto com > Versão: no meio.\n"


def test_readme_sem_marcador_nao_e_alterado(tmp_path, monkeypatch, capsys):
    """Sem a linha '> Versão:', o README fica intacto e sai um aviso."""
    readme = tmp_path / "README.md"
    readme.write_text("# Título\n", encoding="utf-8")
    monkeypatch.setattr(update_version, "PROPAGAR_PARA", readme)
    update_version._propagar("26.12.11 rev. 1")
    assert readme.read_text(encoding="utf-8") == "# Título\n"
    assert "marcador" in capsys.readouterr().out
