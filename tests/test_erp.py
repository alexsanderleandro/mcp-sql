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


class _ConnLogin:
    """Conexão falsa do login: senha sempre aceita; o cadastro do usuário vem de `linha`.

    `erro_coluna` simula a base sem o campo UsrMCPCEOSoftware ('(207)') ou a conta sem permissão nele ('(230)').
    """

    def __init__(self, linha, erro_coluna=None):
        self.linha, self.erro_coluna, self.sqls, self._res = linha, erro_coluna, [], None

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        self.sqls.append(sql)
        if "csspValidaSenha" in sql:
            self._res = (1,)
        elif erp.COLUNA_USUARIO_MCP in sql and self.erro_coluna:
            raise erp.pyodbc.Error("42S22", f"[SQL Server]coluna {self.erro_coluna}")
        else:
            self._res = self.linha if erp.COLUNA_USUARIO_MCP in sql else self.linha[:5]
        return self

    def fetchone(self):
        return self._res


@pytest.mark.parametrize("gerente, mcp, acesso", [
    (1, 0, "gerente"), (0, 1, "usuário do MCP"), (1, 1, "gerente e usuário do MCP"), (True, None, "gerente"),
])
def test_gerente_ou_usuario_do_mcp_passam(gerente, mcp, acesso):
    """Basta ser gerente (PDVGerenteSN = 1) ou usuário do MCP (UsrMCPCEOSoftware = 1)."""
    u = erp.validar_usuario(_ConnLogin((7, "ANA", 0, gerente, "1", mcp)), "ANA", "x")
    assert (u.codigo, u.acesso, u.aviso) == (7, acesso, "")


@pytest.mark.parametrize("mcp", [0, None, False])
def test_sem_gerente_e_sem_mcp_e_negado(mcp):
    """Nem gerente nem usuário do MCP: negado, citando o campo do ERP."""
    with pytest.raises(erp.LoginNegado, match="UsrMCPCEOSoftware"):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1", mcp)), "ANA", "x")


def test_nao_exigir_gerente_aceita_qualquer_usuario_ativo():
    """--nao-exigir-gerente: aceita sem olhar os dois campos."""
    u = erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1", 0)), "ANA", "x", exigir_gerente=False)
    assert u.acesso == ""


def test_inativo_continua_negado_mesmo_sendo_usuario_do_mcp():
    with pytest.raises(erp.LoginNegado, match="inativo"):
        erp.validar_usuario(_ConnLogin((7, "ANA", 1, 0, "1", 1)), "ANA", "x")


@pytest.mark.parametrize("erro, trecho", [("(207)", "atualize o ERP"), ("(230)", "criar_logins_csagente.sql")])
def test_base_sem_o_campo_aceita_so_gerente_com_aviso(erro, trecho):
    """Sem o campo (ERP antigo) ou sem permissão nele (script antigo): o gerente passa, com aviso do motivo."""
    conn = _ConnLogin((7, "ANA", 0, 1, "1"), erro_coluna=erro)
    u = erp.validar_usuario(conn, "ANA", "x")
    assert u.acesso == "gerente" and trecho in u.aviso
    assert erp.COLUNA_USUARIO_MCP not in conn.sqls[-1]  # releu o cadastro sem o campo


@pytest.mark.parametrize("erro, trecho", [("(207)", "atualize o ERP"), ("(230)", "criar_logins_csagente.sql")])
def test_base_sem_o_campo_nega_quem_nao_e_gerente_explicando(erro, trecho):
    with pytest.raises(erp.LoginNegado, match=trecho):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), erro_coluna=erro), "ANA", "x")


def test_outro_erro_de_banco_sobe():
    """Erro que não é do campo do MCP não é escondido."""
    with pytest.raises(erp.pyodbc.Error):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 1, "1"), erro_coluna="(4060)"), "ANA", "x")
