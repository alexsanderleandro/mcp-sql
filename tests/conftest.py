"""Configuração do pytest: coloca a raiz do projeto no sys.path para importar mcpsql e configurar."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def pytest_configure(config):
    """Marcador dos testes que usam a leitura real das permissões do ERP (MenuEstrutura)."""
    config.addinivalue_line("markers", "permissoes_erp: lê as permissões do ERP pelo banco falso do teste")


@pytest.fixture(autouse=True)
def _sem_permissoes_erp(request, monkeypatch):
    """Os bancos falsos dos testes não têm a MenuEstrutura: fora dos testes marcados com permissoes_erp, as
    permissões do ERP ficam desligadas (nada bloqueado), como num banco sem a tabela."""
    if request.node.get_closest_marker("permissoes_erp"):
        return
    from mcpsql import permissoes, servidor
    monkeypatch.setattr(servidor.Ferramentas, "permissoes_erp",
                        lambda self, atualizar=False: permissoes.Permissoes(permissoes.DESLIGADO))
