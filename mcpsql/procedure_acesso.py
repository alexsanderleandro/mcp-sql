"""
Criação da procedure dbo.mcpUsuarioAcesso pelo instalador
=========================================================
O app confere na primeira pergunta do dia se o usuário do ERP continua ativo e gerente ou usuário do MCP
(mcpsql/acesso_erp.py), pela procedure dbo.mcpUsuarioAcesso. O criar_logins_csagente.sql já a cria, mas num servidor
configurado antes dela alguém precisaria lembrar de rodar um SQL. Por isso o instalador confere cada base no final e
cria a procedure onde faltar (configurar.py --criar-procedure).

As contas do MCP não têm permissão para criar nada (é de propósito): a criação usa uma conta administradora, a do
Windows de quem instala ou uma conta SQL digitada na hora, que não é gravada. Só a base do perfil é alterada, e só com
esta procedure: contas e senhas não mudam.

O texto da procedure é o mesmo do criar_logins_csagente.sql e do guia do analista (tests/test_seguranca_nomes.py
confere as três cópias).
"""

from __future__ import annotations

from typing import Tuple

import pyodbc

from mcpsql.acesso_erp import PROCEDURE

SQL_CRIAR = """CREATE PROCEDURE dbo.mcpUsuarioAcesso @CodUsuario int
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    -- Inativo, Gerente e UsuarioMCP do usuário; UsuarioMCP vem NULL se a base não tiver a UsuariosConfiguracaoVariavel
    IF OBJECT_ID(N'dbo.UsuariosConfiguracaoVariavel', N'U') IS NULL
        SELECT CAST(ISNULL(InativosN, 1) AS int) AS Inativo, CAST(ISNULL(PDVGerenteSN, 0) AS int) AS Gerente,
               CAST(NULL AS int) AS UsuarioMCP
        FROM dbo.Usuarios WITH (NOLOCK) WHERE CodUsuario = @CodUsuario;
    ELSE
        EXEC sp_executesql N'SELECT CAST(ISNULL(u.InativosN, 1) AS int) AS Inativo,
            CAST(ISNULL(u.PDVGerenteSN, 0) AS int) AS Gerente,
            CASE WHEN EXISTS (SELECT 1 FROM dbo.UsuariosConfiguracaoVariavel v WITH (NOLOCK)
                              WHERE v.CodUsuario = u.CodUsuario AND v.NomeVariavel = @nome
                                AND LTRIM(RTRIM(v.Conteudo)) = @valor) THEN 1 ELSE 0 END AS UsuarioMCP
            FROM dbo.Usuarios u WITH (NOLOCK) WHERE u.CodUsuario = @c',
            N'@c int, @nome nvarchar(100), @valor nvarchar(10)', @c = @CodUsuario,
            @nome = N'UsrMCPCEOSoftware', @valor = N'1';
END"""


def _entre_colchetes(nome: str) -> str:
    """Nome de banco ou de usuário como identificador do SQL Server ('a]b' → '[a]]b]')."""
    return "[" + nome.replace("]", "]]") + "]"


def _na_base(cur: pyodbc.Cursor, banco: str, comando: str) -> pyodbc.Cursor:
    """Executa o comando no contexto da base, sem trocar a base da conexão."""
    return cur.execute(f"EXEC {_entre_colchetes(banco)}.sys.sp_executesql ?", (comando,))


def falta(conn: pyodbc.Connection) -> Tuple[bool, str]:
    """(falta a procedure ou o EXECUTE nela?, usuário da conta de leitura na base), pela conexão da conta de leitura."""
    executa, usuario = conn.cursor().execute(
        "SELECT HAS_PERMS_BY_NAME(?, 'OBJECT', 'EXECUTE'), USER_NAME()", (PROCEDURE,)).fetchone()
    return executa != 1, usuario


def pode_criar(conn: pyodbc.Connection, banco: str) -> bool:
    """A conta conectada é administradora do servidor ou dona da base? (WITH EXECUTE AS OWNER exige isso.)"""
    try:
        linha = _na_base(conn.cursor(), banco,
                         "SELECT IS_SRVROLEMEMBER('sysadmin'), IS_ROLEMEMBER('db_owner')").fetchone()
    except pyodbc.Error:  # sem acesso à base
        return False
    return linha is not None and 1 in tuple(linha)


def criar(conn: pyodbc.Connection, banco: str, usuario_leitura: str) -> None:
    """Cria (ou recria) a procedure na base e dá o EXECUTE à conta de leitura, numa transação: ou tudo, ou nada."""
    conn.autocommit = False
    try:
        cur = conn.cursor()
        _na_base(cur, banco, f"IF OBJECT_ID(N'{PROCEDURE}', N'P') IS NOT NULL DROP PROCEDURE {PROCEDURE};")
        _na_base(cur, banco, SQL_CRIAR)
        _na_base(cur, banco, f"GRANT EXECUTE ON {PROCEDURE} TO {_entre_colchetes(usuario_leitura)};")
        conn.commit()
    except pyodbc.Error:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True
