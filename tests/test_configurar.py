"""configurar.py: base gravada pelo formulário do instalar.ps1 (instalacao.json)."""

import argparse
import json

import configurar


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
    monkeypatch.setattr(configurar, "ARQUIVO_INSTALACAO", arq)
    assert configurar._escolher_base(_args()) == ("SRV\\INST", "ERP")


def test_argumentos_tem_prioridade(tmp_path, monkeypatch):
    """--servidor/--banco têm prioridade sobre o instalacao.json."""
    arq = tmp_path / "instalacao.json"
    arq.write_text(json.dumps({"servidor": "SRV", "banco": "ERP"}), encoding="utf-8")
    monkeypatch.setattr(configurar, "ARQUIVO_INSTALACAO", arq)
    assert configurar._escolher_base(_args(servidor="OUTRO", banco="BASE")) == ("OUTRO", "BASE")


def test_instalacao_json_invalido_ou_com_injecao_e_ignorado(tmp_path, monkeypatch):
    """instalacao.json ausente, quebrado, com injeção ou em formato errado é ignorado."""
    arq = tmp_path / "instalacao.json"
    monkeypatch.setattr(configurar, "ARQUIVO_INSTALACAO", arq)
    assert configurar._base_da_instalacao() is None  # não existe
    arq.write_text("{quebrado", encoding="utf-8")
    assert configurar._base_da_instalacao() is None
    arq.write_text(json.dumps({"servidor": "SRV;UID=sa", "banco": "ERP"}), encoding="utf-8")
    assert configurar._base_da_instalacao() is None
    arq.write_text(json.dumps(["SRV", "ERP"]), encoding="utf-8")
    assert configurar._base_da_instalacao() is None
