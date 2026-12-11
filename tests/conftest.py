"""Configuração do pytest: coloca a raiz do projeto no sys.path para importar mcpsql e configurar."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
