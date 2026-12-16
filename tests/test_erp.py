"""Login do ERP: leitura do EmpresasAutorizado e empresas que o usuário pode escolher."""

import pytest

from mcpsql import erp


@pytest.mark.parametrize("valor, todas, codigos", [
    (",", True, set()), (",,", True, set()), (" , ", True, set()),
    ("1,2,5", False, {"1", "2", "5"}), (",3,", False, {"3"}), ("", False, set()), (None, False, set()),
])
def test_empresas_autorizado(valor, todas, codigos):
    """Só vírgula = todas as empresas; vazio ou NULL = nenhuma; códigos = só esses."""
    assert erp.todas_autorizadas(valor) is todas
    assert erp.codigos_autorizados(valor) == codigos


class _Conn:
    """Conexão falsa que devolve as empresas da base."""

    def cursor(self):
        return self

    def execute(self, sql, *params):
        return self

    def fetchall(self):
        return [(1, "EMPRESA 1234"), (2, "LOJAO"), (3, "EMPILHATEC")]


def test_usuario_com_todas_as_empresas():
    """EmpresasAutorizado = ',' mostra todas as empresas da base para escolha."""
    usuario = erp.UsuarioErp(1, "ANA", set(), todas_empresas=True)
    assert [c for c, _ in erp.empresas_do_usuario(_Conn(), usuario)] == ["3", "1", "2"]


def test_usuario_sem_empresas_e_negado():
    """Sem códigos e sem o ',' de todas: login negado."""
    with pytest.raises(erp.LoginNegado):
        erp.empresas_do_usuario(_Conn(), erp.UsuarioErp(1, "ANA", set()))


def test_usuario_com_codigos_ve_so_os_dele():
    """Com códigos, só essas empresas."""
    usuario = erp.UsuarioErp(1, "ANA", {"2"})
    assert erp.empresas_do_usuario(_Conn(), usuario) == [("2", "LOJAO")]
