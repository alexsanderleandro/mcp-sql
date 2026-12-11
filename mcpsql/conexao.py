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


def problemas_conta_leitura(conn: pyodbc.Connection, tabelas_bloqueadas: Iterable[str]) -> Diagnostico:
    """Confere no banco se a conta conectada é só de leitura e não lê as tabelas bloqueadas."""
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

    marcadores = ",".join("?" for _ in PROCEDURES_DIAGRAMA_SSMS)
    executa = cur.execute(
        "SELECT COUNT(*) FROM sys.objects o WHERE o.type IN ('P', 'PC', 'X') AND o.is_ms_shipped = 0 AND "
        "HAS_PERMS_BY_NAME(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name), 'OBJECT', 'EXECUTE') = 1 "
        f"AND NOT (SCHEMA_NAME(o.schema_id) = 'dbo' AND o.name IN ({marcadores}))",
        PROCEDURES_DIAGRAMA_SSMS,
    ).fetchone()[0]
    if executa:
        avisos.append(f"a conta pode executar {executa} procedure(s); o servidor MCP bloqueia EXEC, mas o ideal "
                      "é a conta não ter EXECUTE")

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
