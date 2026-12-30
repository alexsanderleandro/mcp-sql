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
    permissão nela ('(229)', '(230)'); `erro_senha`, a conta de login sem permissão na csspValidaSenha.
    """

    def __init__(self, linha, variavel=(), erro_variavel=None, erro_senha=None):
        self.linha, self.variavel, self.erro_variavel, self.erro_senha = linha, variavel, erro_variavel, erro_senha
        self.sqls, self.params, self._res = [], [], None

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        self.sqls.append(sql)
        self.params.append(params)
        if "csspValidaSenha" in sql:
            if self.erro_senha:
                raise erp.pyodbc.Error("42000", self.erro_senha)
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
    assert (u.codigo, u.acesso, u.aviso, u.pendente) == (7, acesso, "", False)
    assert conn.params[-1] == (7, "UsrMCPCEOSoftware")  # a variável é procurada pelo código do usuário


def test_so_usuario_do_mcp_passa_sem_ser_gerente():
    """O gerente vai deixar de existir no ERP: só a variável UsrMCPCEOSoftware = 1 basta."""
    u = erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), ("1",)), "ANA", "x")
    assert (u.acesso, u.pendente) == ("usuário do MCP", False)


@pytest.mark.parametrize("variavel, trecho", [
    ((), "não está gravada"), (("0",), "'0', e precisa ser 1"), ((None,), "'', e precisa ser 1"),
    (("",), "'', e precisa ser 1"), (("S",), "'S', e precisa ser 1"),
])
def test_sem_gerente_e_sem_mcp_e_negado(variavel, trecho):
    """Nem gerente nem a variável com '1': negado, citando a variável do ERP e o que foi achado nela."""
    with pytest.raises(erp.LoginNegado, match="UsrMCPCEOSoftware") as exc:
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), variavel), "ANA", "x")
    assert trecho in str(exc.value)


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
def test_variavel_ilegivel_aceita_o_gerente_com_aviso(erro, trecho):
    """Sem a tabela (ERP antigo) ou sem permissão nela (script antigo): o gerente passa, com aviso do motivo."""
    u = erp.validar_usuario(_ConnLogin((7, "ANA", 0, 1, "1"), erro_variavel=erro), "ANA", "x")
    assert u.acesso == "gerente" and trecho in u.aviso and not u.pendente


@pytest.mark.parametrize("erro", ["(229)", "(230)"])
def test_conta_de_login_sem_permissao_deixa_pendente_quem_nao_e_gerente(erro):
    """Script antigo na base: quem não é gerente não é recusado aqui; fica pendente para a conta de leitura."""
    u = erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), erro_variavel=erro), "ANA", "x")
    assert (u.acesso, u.pendente) == ("", True)
    assert "criar_logins_csagente.sql" in u.aviso


def test_base_sem_a_tabela_nega_quem_nao_e_gerente_explicando():
    """ERP desatualizado (sem a UsuariosConfiguracaoVariavel): nenhuma conta lê a variável, então nega já."""
    with pytest.raises(erp.LoginNegado, match="atualize o ERP"):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 0, "1"), erro_variavel="(208)"), "ANA", "x")


@pytest.mark.parametrize("variavel, esperado", [
    (("1",), (True, ["1"])), ((" 1 ", "0"), (True, ["1", "0"])), ((), (False, [])), ((None,), (False, [""])),
])
def test_ler_usuario_mcp(variavel, esperado):
    """Leitura da variável usada também com a conta de leitura no configurar.py."""
    assert erp.ler_usuario_mcp(_ConnLogin(None, variavel), 7) == esperado


@pytest.mark.parametrize("erro, sem_permissao", [("(208)", False), ("(229)", True), ("(230)", True)])
def test_ler_usuario_mcp_ilegivel(erro, sem_permissao):
    with pytest.raises(erp.VariavelIlegivel) as exc:
        erp.ler_usuario_mcp(_ConnLogin(None, erro_variavel=erro), 7)
    assert exc.value.sem_permissao is sem_permissao


def test_outro_erro_de_banco_sobe():
    """Erro que não é da variável do MCP não é escondido."""
    with pytest.raises(erp.pyodbc.Error):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 1, "1"), erro_variavel="(4060)"), "ANA", "x")


_PERMISSAO_EXECUTE = ("('42000', \"[42000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]The EXECUTE "
                      "permission was denied on the object 'csspValidaSenha', database 'Local', schema 'dbo'. (229) "
                      "(SQLExecDirectW)\")")


def test_falha_de_permissao_na_procedure_explica_a_atualizacao_do_erp_e_o_que_rodar():
    """Depois de uma atualização do ERP a csspValidaSenha é recriada sem a permissão: o instalador diz o que rodar."""
    texto = erp.explicar_falha_login(Exception(_PERMISSAO_EXECUTE))
    assert "não tem permissão para executar a dbo.csspValidaSenha" in texto
    assert "atualização do ERP" in texto and "reaplicar_permissoes_pos_atualizacao.sql" in texto
    assert "não pede senha" in texto and "mesmas senhas" in texto
    assert texto.endswith(f"Detalhe técnico: {_PERMISSAO_EXECUTE}")


def test_falha_de_permissao_em_coluna_em_portugues_diz_o_objeto():
    erro = Exception("A permissão SELECT foi negada na coluna 'NomeEmpresa' do objeto 'Empresas', banco de dados "
                     "'X', esquema 'dbo'. (230)")
    texto = erp.explicar_falha_login(erro, "listar as empresas")
    assert "não tem permissão para ler a dbo.Empresas" in texto and "reaplicar_permissoes" in texto


def test_procedure_ausente_e_outros_erros():
    assert "não tem a procedure dbo.csspValidaSenha" in erp.explicar_falha_login(
        Exception("Could not find stored procedure 'dbo.csspValidaSenha'. (2812)"))
    assert erp.explicar_falha_login(Exception("tempo esgotado (HYT00)"), "listar as empresas") == (
        "Falha ao listar as empresas: tempo esgotado (HYT00)")


def test_erro_de_permissao_na_procedure_sobe_para_o_instalador_explicar():
    """229 na csspValidaSenha não vira 'senha inválida': sobe como pyodbc.Error para o configurar.py explicar."""
    with pytest.raises(erp.pyodbc.Error):
        erp.validar_usuario(_ConnLogin((7, "ANA", 0, 1, "1"), erro_senha=_PERMISSAO_EXECUTE), "ANA", "x")
