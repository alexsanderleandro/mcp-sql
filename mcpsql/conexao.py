"""
Conexão com o SQL Server e conferência da conta de leitura
==========================================================
- `montar_conn_str`: connection string ODBC com todos os valores escapados, para que um
  servidor, usuário ou senha com ';' ou '}' não consiga acrescentar atributos.
- `conectar_leitura`: conexão da IA (ApplicationIntent=ReadOnly, autocommit, timeout por consulta).
- `problemas_conta_leitura`: confere, no próprio banco, que a conta usada pela IA é mesmo só de
  leitura e não lê as tabelas bloqueadas. É a barreira que o usuário da máquina não contorna,
  então o servidor recusa trabalhar se ela não estiver de pé.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import pyodbc

from mcpsql.configuracao import BANCO_VALIDO, SERVIDOR_VALIDO, Conexao

CSLOGIN_PADRAO = Path(r"C:\CEOSoftware\CSLogin.xml")

# Permissões de banco que a conta da IA não pode ter (qualquer uma delas permite alterar dados).
PERMISSOES_PROIBIDAS = (
    "INSERT", "UPDATE", "DELETE", "ALTER", "CONTROL", "TAKE OWNERSHIP", "IMPERSONATE",
    "CREATE TABLE", "CREATE PROCEDURE", "CREATE VIEW", "CREATE FUNCTION", "CREATE SCHEMA",
    "ALTER ANY SCHEMA", "ALTER ANY USER", "ALTER ANY ROLE", "BACKUP DATABASE",
)


# Procedures de diagramas criadas pelo SSMS com EXECUTE para public. Conferem por dentro se quem chama
# é dono do diagrama e o EXEC já é bloqueado pelo sql_guard: não entram no aviso de EXECUTE.
PROCEDURES_DIAGRAMA_SSMS = (
    "sp_helpdiagrams", "sp_helpdiagramdefinition", "sp_creatediagram", "sp_renamediagram",
    "sp_alterdiagram", "sp_dropdiagram", "sp_upgraddiagrams",
)
# Procedure que o criar_logins_csagente.sql cria e libera para a conta de leitura: devolve só se o usuário do ERP
# está ativo e é gerente ou usuário do MCP (mcpsql/acesso_erp.py). Não conta como EXECUTE indevido.
PROCEDURE_ACESSO = "mcpUsuarioAcesso"
PROCEDURES_PERMITIDAS = PROCEDURES_DIAGRAMA_SSMS + (PROCEDURE_ACESSO,)


def valor_odbc(valor: str) -> str:
    """Escapa um valor de atributo ODBC: entre chaves, com '}' duplicado."""
    return "{" + str(valor).replace("}", "}}") + "}"


def montar_conn_str(conexao: Conexao, usuario: Optional[str], senha: Optional[str],
                    somente_leitura: bool = True) -> str:
    """Connection string. Sem usuário = Windows Authentication (Trusted_Connection)."""
    partes = [
        f"DRIVER={valor_odbc(conexao.driver)}",
        f"SERVER={valor_odbc(conexao.servidor)}",
        f"DATABASE={valor_odbc(conexao.banco)}",
        f"Encrypt={conexao.encrypt}",
        f"TrustServerCertificate={conexao.trust_server_certificate}",
        f"Connection Timeout={int(conexao.timeout_conexao)}",
        "APP={CEOSoftware mcp-sql}",
    ]
    if usuario:
        if not senha:
            raise ValueError("Senha da conta SQL não informada.")
        partes += [f"UID={valor_odbc(usuario)}", f"PWD={valor_odbc(senha)}"]
    else:
        partes.append("Trusted_Connection=yes")
    if somente_leitura:
        partes.append("ApplicationIntent=ReadOnly")
    return ";".join(partes) + ";"


def conectar(conexao: Conexao, usuario: Optional[str], senha: Optional[str], timeout_consulta: int = 60,
             somente_leitura: bool = True) -> pyodbc.Connection:
    """Abre a conexão (autocommit: nenhuma transação fica aberta) com timeout por consulta."""
    conn = pyodbc.connect(montar_conn_str(conexao, usuario, senha, somente_leitura),
                          readonly=somente_leitura, autocommit=True)
    conn.timeout = timeout_consulta
    return conn


def mensagem_falha_conexao(e: BaseException, servidor: str, banco: str) -> Optional[str]:
    """Explicação simples, para o usuário, quando o erro é de acesso ao SQL Server: servidor fora do ar ou sem rede,
    conta recusada, banco indisponível, driver ausente ou consulta que passou do tempo. None quando é outro erro
    (ex.: SQL inválido), que segue com a mensagem técnica para a IA corrigir a consulta.

    Usa o SQLSTATE e os números de erro entre parênteses, que não mudam com o idioma do driver."""
    if not isinstance(e, pyodbc.Error):
        return None
    estado = str(e.args[0]) if e.args else ""
    texto = " ".join(str(a) for a in e.args)
    baixo = texto.lower()
    if estado == "IM002" or "data source name not found" in baixo:
        return ("O driver ODBC do SQL Server não está instalado neste computador. Peça ao responsável pela "
                "instalação para rodar o instalador do MCP SQL de novo.")
    if "(4060)" in texto:
        return (f"O banco {banco} não está disponível no servidor {servidor} (pode estar em manutenção, sendo "
                "restaurado ou ter mudado de nome). Tente de novo mais tarde; se continuar, chame o responsável pelo "
                "SQL Server.")
    if estado == "28000" or "(18456)" in texto:
        return (f"O SQL Server {servidor} recusou a conta de acesso do MCP SQL: a senha pode ter sido trocada ou a "
                "conta desativada. Peça ao responsável pela instalação para reconfigurar este perfil.")
    if estado in ("08001", "08S01", "08004") or (estado == "HYT00" and "login" in baixo):
        return (f"O servidor {servidor} não respondeu. Confira se este computador está na rede da empresa (ou "
                "conectado à VPN) e se o servidor está ligado. Se continuar, chame o suporte de TI.")
    if estado in ("HYT00", "HYT01"):
        return ("A consulta passou do tempo limite e foi cancelada. Refaça com um período menor, mais filtros ou "
                "resumida (agrupada), ou ofereça ao usuário exportar para o Excel.")
    return None


@dataclass(frozen=True)
class Diagnostico:
    """Resultado da conferência da conta: `graves` impedem o uso; `avisos` só são registrados."""
    graves: Tuple[str, ...]
    avisos: Tuple[str, ...]


def _nome_tabela(nome: str) -> str:
    """'Usuarios' → '[dbo].[Usuarios]'; 'x.Tab' → '[x].[Tab]' (para HAS_PERMS_BY_NAME)."""
    partes = [p.strip("[] ") for p in nome.split(".")]
    schema, tabela = (partes[-2], partes[-1]) if len(partes) >= 2 else ("dbo", partes[0])
    return f"[{schema.replace(']', ']]')}].[{tabela.replace(']', ']]')}]"


def padrao_like(padrao: str) -> str:
    """Padrão de coluna sensível (fnmatch: * e ?) no formato do LIKE do SQL Server ('*_rg' → '%[_]rg')."""
    return (padrao.lower().replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")
            .replace("*", "%").replace("?", "_"))


def problemas_conta_leitura(conn: pyodbc.Connection, tabelas_bloqueadas: Iterable[str],
                            colunas_sensiveis: Iterable[str] = ()) -> Diagnostico:
    """Confere no banco se a conta conectada é só de leitura e não lê as tabelas bloqueadas.

    Avisa (sem impedir o uso) quando a conta ainda lê colunas sensíveis: o script criar_logins_csagente.sql
    nega essas colunas no próprio banco e precisa ser rodado de novo nas bases configuradas antes dele.
    """
    cur = conn.cursor()
    graves: List[str] = []
    avisos: List[str] = []

    sysadmin, dono, gravador, ddl = cur.execute(
        "SELECT IS_SRVROLEMEMBER('sysadmin'), IS_ROLEMEMBER('db_owner'), "
        "IS_ROLEMEMBER('db_datawriter'), IS_ROLEMEMBER('db_ddladmin')"
    ).fetchone()
    if sysadmin == 1:
        graves.append("a conta é sysadmin no servidor")
    if dono == 1:
        graves.append("a conta é db_owner da base")
    if gravador == 1:
        graves.append("a conta é db_datawriter (pode gravar)")
    if ddl == 1:
        graves.append("a conta é db_ddladmin (pode alterar estruturas)")

    marcadores = ",".join("?" for _ in PERMISSOES_PROIBIDAS)
    proibidas = [r[0] for r in cur.execute(
        f"SELECT permission_name FROM fn_my_permissions(NULL, 'DATABASE') WHERE permission_name IN ({marcadores})",
        PERMISSOES_PROIBIDAS,
    ).fetchall()]
    if proibidas:
        graves.append("a conta tem permissões de alteração na base: " + ", ".join(sorted(set(proibidas))))

    # Concessões por objeto (GRANT INSERT/UPDATE/DELETE ON tabela) não aparecem no nível da base.
    escrita = cur.execute(
        "SELECT TOP 5 QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name) "
        "FROM sys.objects o WHERE o.type IN ('U', 'V') AND o.is_ms_shipped = 0 AND ("
        " HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'INSERT') = 1"
        " OR HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'UPDATE') = 1"
        " OR HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'DELETE') = 1)"
    ).fetchall()
    if escrita:
        graves.append("a conta pode gravar em: " + ", ".join(r[0] for r in escrita) + (" ..." if len(escrita) == 5 else ""))

    for tabela in tabelas_bloqueadas:
        nome = _nome_tabela(tabela)
        existe, le = cur.execute(
            "SELECT CASE WHEN OBJECT_ID(?) IS NULL THEN 0 ELSE 1 END, HAS_PERMS_BY_NAME(?, 'OBJECT', 'SELECT')",
            (nome, nome),
        ).fetchone()
        if existe == 1 and le == 1:
            graves.append(f"a conta consegue ler a tabela bloqueada {nome} (falta o DENY SELECT)")

    padroes = sorted({padrao_like(p) for p in colunas_sensiveis})
    if padroes:
        condicao = " OR ".join("LOWER(c.name) LIKE ?" for _ in padroes)
        abertas = cur.execute(
            "SELECT TOP 3 QUOTENAME(OBJECT_SCHEMA_NAME(o.object_id)) + '.' + QUOTENAME(o.name) + '.' + c.name "
            "FROM sys.columns c JOIN sys.objects o ON o.object_id = c.object_id "
            f"WHERE o.type IN ('U', 'V') AND o.is_ms_shipped = 0 AND ({condicao}) AND HAS_PERMS_BY_NAME("
            "QUOTENAME(OBJECT_SCHEMA_NAME(o.object_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'SELECT', c.name, 'COLUMN') = 1",
            padroes,
        ).fetchall()
        if abertas:
            avisos.append("a conta ainda lê colunas sensíveis (ex.: " + ", ".join(r[0] for r in abertas)
                          + "): rode de novo o script criar_logins_csagente.sql neste servidor, para o banco "
                          "negar essas colunas")

    marcadores = ",".join("?" for _ in PROCEDURES_PERMITIDAS)
    executa = cur.execute(
        "SELECT COUNT(*) FROM sys.objects o WHERE o.type IN ('P', 'PC', 'X') AND o.is_ms_shipped = 0 AND "
        "HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'EXECUTE') = 1 "
        f"AND NOT (SCHEMA_NAME(o.schema_id) = 'dbo' AND o.name IN ({marcadores}))",
        PROCEDURES_PERMITIDAS,
    ).fetchone()[0]
    if executa:
        avisos.append(f"a conta pode executar {executa} procedure(s); o servidor MCP bloqueia EXEC, mas o ideal "
                      "é a conta não ter EXECUTE")

    acesso = cur.execute("SELECT HAS_PERMS_BY_NAME(?, 'OBJECT', 'EXECUTE')", (f"dbo.{PROCEDURE_ACESSO}",)).fetchone()
    if not acesso or acesso[0] != 1:
        avisos.append(f"falta a procedure dbo.{PROCEDURE_ACESSO} (ou o EXECUTE nela): o app não confere a cada dia se "
                      "o usuário do ERP continua gerente ou usuário do MCP. O instalador cria a procedure no final; "
                      "se ela continuar faltando, rode o SQL da procedure (Passo 0 do guia de instalação)")

    return Diagnostico(tuple(graves), tuple(avisos))


def ler_cslogin(caminho: Path = CSLOGIN_PADRAO) -> List[Tuple[str, str]]:
    """(servidor, banco) das bases SQL Server do CSLogin.xml do ERP, sem repetição. Vazio se não houver."""
    try:
        raiz = ET.parse(caminho).getroot()
    except (OSError, ET.ParseError):
        return []
    vistas, saida = set(), []
    for conf in raiz.findall(".//Configuracao"):
        tipo = (conf.findtext("TipoBanco") or "").strip().upper()
        servidor = (conf.findtext("NomeServidor") or "").strip()
        banco = (conf.findtext("NomeBanco") or "").strip()
        if not (tipo == "" or "SQL" in tipo or tipo == "MSDE"):
            continue
        if not SERVIDOR_VALIDO.match(servidor) or not BANCO_VALIDO.match(banco):
            continue
        chave = (servidor.lower(), banco.lower())
        if chave not in vistas:
            vistas.add(chave)
            saida.append((servidor, banco))
    return saida
