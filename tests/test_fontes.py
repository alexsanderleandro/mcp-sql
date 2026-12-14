"""Confere que nenhum fonte do projeto gera SyntaxWarning (ex.: "C:\\CEOSoftware" sem barra dupla numa docstring).

O aviso aparece no console do usuário a cada execução do configurar.py e, em versões futuras do Python,
vira erro de sintaxe.
"""

import warnings
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
FONTES = sorted(p for p in RAIZ.rglob("*.py") if ".venv" not in p.parts and "__pycache__" not in p.parts)


@pytest.mark.parametrize("arquivo", FONTES, ids=lambda p: str(p.relative_to(RAIZ)))
def test_fonte_sem_syntaxwarning(arquivo):
    """Compila o arquivo tratando SyntaxWarning como erro."""
    codigo = arquivo.read_text(encoding="utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        compile(codigo, str(arquivo), "exec")
