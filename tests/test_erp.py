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
    """Conexão falsa do login: senha sempre aceita; o cadastro do usuário vem de `linha` e as linhas da variável
    UsrMCPCEOSoftware (Conteudo) de `variavel`.

    `erro_variavel` simula a base sem a tabela UsuariosConfiguracaoVariavel ('(208)') ou a conta de login sem
    permissão nela ('(229)', '(230)').
    """

    def __init__(self, linha, variavel=(), erro_variavel=None):
        self.linha, self.variavel, self.erro_variavel = linha, variavel, erro_variavel
        self.sqls, self.params, self._res = [], [], None

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        self.sqls.append(sql)
        self.params.append(params)
        if "csspValidaSenha" in sql:
            self._res = (1,)
        elif erp.TABELA_VARIAVEIS in sql:
            if self.erro_variavel:
                raise erp.pyodbc.Error("42S02", f"[SQL Server]tabela {self.erro_variavel}")
            self._res = [(c,) for c in self.variavel]
        else:
            self._res = self.linha
        return self

    def fetchone(self):
        return self._res

    def fetchall(self):
        return self._res


@pytest.mark.parametrize("gerente, variavel, acesso", [
    (1, (), "gerente"), (0, ("1",), "usuário do MCP"), (1, ("1",), "gerente e usuário do MCP"),
    (True, (None,), "gerente"), (0, (" 1 ",), "usuário do MCP"), (0, ("0", "1"), "usuário do MCP"),
])
def test_gerente_ou_usuario_do_mcp_passam(gerente, variavel, acesso):
    """Basta ser gerente (PDVGerenteSN = 1) ou ter a variável UsrMCPCEOSoftware com Conteudo '1'."""
    conn = _ConnLogin((7, "ANA", 0, gerente, "1"), variavel)
    u = erp.validar_usuario(conn, "ANA", "x")
    assert (u.codigo, u.acesso, u.aviso) == (7, acesso, "")
    assert conn.params[-1] == (7, "UsrMCPCEOSoftware")  # a variável é procurada pelo código do usuário


@pytest.mark.parametrize("variavel", [(), ("0",), (None,), ("",), ("S",)])
def test_sem_gerente_e_sem_mcp_e_negado(variavel):
    """Nem gerente nem a variável com '1': negado, citando a variável do ERP."""
    with pytest.raises(erp.LoginNegado, match="UsrMCPCEOSoftware"):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), variavel), "ANA", "x")


def test_nao_exigir_gerente_aceita_qualquer_usuario_ativo():
    """--nao-exigir-gerente: aceita sem olhar a variável (nem consulta a tabela)."""
    conn = _ConnLogin((7, "ANA", 0, 0, "1"), erro_variavel="(208)")
    u = erp.validar_usuario(conn, "ANA", "x", exigir_gerente=False)
    assert u.acesso == "" and u.aviso == ""
    assert not any(erp.TABELA_VARIAVEIS in s for s in conn.sqls)


def test_inativo_continua_negado_mesmo_sendo_usuario_do_mcp():
    with pytest.raises(erp.LoginNegado, match="inativo"):
        erp.validar_usuario(_ConnLogin((7, "ANA", 1, 0, "1"), ("1",)), "ANA", "x")


_ERROS_VARIAVEL = [("(208)", "atualize o ERP"), ("(229)", "criar_logins_csagente.sql"),
                   ("(230)", "criar_logins_csagente.sql")]


@pytest.mark.parametrize("erro, trecho", _ERROS_VARIAVEL)
def test_variavel_ilegivel_aceita_so_gerente_com_aviso(erro, trecho):
    """Sem a tabela (ERP antigo) ou sem permissão nela (script antigo): o gerente passa, com aviso do motivo."""
    u = erp.validar_usuario(_ConnLogin((7, "ANA", 0, 1, "1"), erro_variavel=erro), "ANA", "x")
    assert u.acesso == "gerente" and trecho in u.aviso


@pytest.mark.parametrize("erro, trecho", _ERROS_VARIAVEL)
def test_variavel_ilegivel_nega_quem_nao_e_gerente_explicando(erro, trecho):
    with pytest.raises(erp.LoginNegado, match=trecho):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), erro_variavel=erro), "ANA", "x")


def test_outro_erro_de_banco_sobe():
    """Erro que não é da variável do MCP não é escondido."""
    with pytest.raises(erp.pyodbc.Error):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 1, "1"), erro_variavel="(4060)"), "ANA", "x")
