"""
Login do ERP (padrão CEOSoftware), usado só pelo configurar.py
==============================================================
Adaptado de CSAgente/common/authentication.py (verify_user e list_companies), com as mesmas
regras: senha validada pela dbo.csspValidaSenha, usuário ativo, (opcional) gerente ou usuário do MCP (variável
UsrMCPCEOSoftware = 1 na dbo.UsuariosConfiguracaoVariavel), e a
empresa precisa estar em EmpresasAutorizado. No ERP, EmpresasAutorizado só com vírgula(s) (",") quer dizer
todas as empresas da base; vazio ou NULL, nenhuma.

A conexão usada aqui é a da conta de login (csagente_login ou Windows), cuja senha é digitada
na hora e nunca gravada. O servidor MCP não usa este módulo.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

import pyodbc

# Erros do SQL Server que indicam base mal configurada, não senha errada:
# 229 = permissão negada no objeto; 2812 = procedure não encontrada.
_ERROS_CONFIGURACAO = ("(229)", "(2812)")

# Variável da configuração do usuário no ERP que o libera para o MCP (Conteudo = '1'), além dos gerentes.
TABELA_VARIAVEIS = "UsuariosConfiguracaoVariavel"
VARIAVEL_USUARIO_MCP = "UsrMCPCEOSoftware"
# 208 = tabela inexistente; 229/230 = a conta de login não lê a tabela ou as colunas (script antigo).
_ERRO_TABELA_AUSENTE = "(208)"
_ERROS_SEM_PERMISSAO = ("(229)", "(230)")
_SQL_USUARIO = ("SELECT CodUsuario, NomeUsuario, InativosN, PDVGerenteSN, EmpresasAutorizado "
                "FROM dbo.Usuarios WITH (NOLOCK) WHERE NomeUsuario = ?")
_SQL_USUARIO_MCP = (f"SELECT Conteudo FROM dbo.{TABELA_VARIAVEIS} WITH (NOLOCK) "
                    "WHERE CodUsuario = ? AND NomeVariavel = ?")


class LoginInvalido(Exception):
    """Usuário ou senha incorretos."""


class LoginNegado(Exception):
    """Senha correta, mas uma regra barra o acesso (inativo, sem permissão, sem empresa)."""


@dataclass(frozen=True)
class UsuarioErp:
    """Dados do usuário validado."""
    codigo: int
    nome: str
    empresas_autorizadas: Set[str]
    todas_empresas: bool = False  # EmpresasAutorizado = "," (padrão do ERP para todas as empresas)
    acesso: str = ""  # "gerente", "usuário do MCP" ou "gerente e usuário do MCP" ("" sem a exigência)
    aviso: str = ""   # variável UsrMCPCEOSoftware não pôde ser lida na base: só os gerentes passam


def todas_autorizadas(empresas_autorizado: Optional[str]) -> bool:
    """True quando EmpresasAutorizado tem só vírgula(s), sem nenhum código: o ERP grava "," para o usuário
    que acessa todas as empresas da base. Vazio ou NULL não libera nada."""
    texto = str(empresas_autorizado or "").strip()
    return bool(texto) and not texto.replace(",", "").strip()


def codigos_autorizados(empresas_autorizado: Optional[str]) -> Set[str]:
    """Códigos da coluna EmpresasAutorizado ("1,2,5")."""
    return {c.strip() for c in str(empresas_autorizado or "").split(",") if c.strip()}


def _ler_usuario_mcp(cur, codigo: int) -> Tuple[Optional[bool], str]:
    """O usuário tem a variável UsrMCPCEOSoftware com Conteudo '1' na dbo.UsuariosConfiguracaoVariavel?

    Devolve (usuário do MCP, aviso). Sem a linha da variável, ou com outro conteúdo, é False. Se a tabela não
    existir (erro 208) ou a conta de login não puder lê-la (erros 229/230, permissões dadas por um script antigo),
    devolve None e o aviso diz o motivo e o que fazer. Outros erros sobem.
    """
    try:
        linhas = cur.execute(_SQL_USUARIO_MCP, (codigo, VARIAVEL_USUARIO_MCP)).fetchall()
    except pyodbc.Error as e:
        texto = str(e)
        if _ERRO_TABELA_AUSENTE in texto:
            return None, (f"a base não tem a tabela {TABELA_VARIAVEIS} (atualize o ERP); por enquanto só os "
                          "gerentes são aceitos.")
        if any(codigo_erro in texto for codigo_erro in _ERROS_SEM_PERMISSAO):
            return None, (f"a conta de login não lê a tabela {TABELA_VARIAVEIS}: execute de novo o "
                          "criar_logins_csagente.sql nesta base; por enquanto só os gerentes são aceitos.")
        raise
    return any(str(l[0] if l[0] is not None else "").strip() == "1" for l in linhas), ""


def _descrever_acesso(gerente: bool, usuario_mcp: bool) -> str:
    """Texto do tipo de acesso: 'gerente', 'usuário do MCP', os dois juntos ou '' (nenhum)."""
    return " e ".join(t for t, ok in (("gerente", gerente), ("usuário do MCP", usuario_mcp)) if ok)


def validar_usuario(conn: pyodbc.Connection, usuario: str, senha: str, exigir_gerente: bool = True) -> UsuarioErp:
    """Valida usuário e senha no ERP. Levanta LoginInvalido, LoginNegado ou pyodbc.Error (configuração).

    Regras, nesta ordem: senha aceita pela dbo.csspValidaSenha; usuário ativo (InativosN = 0); e, com
    exigir_gerente, ser gerente (PDVGerenteSN = 1) OU usuário do MCP (variável UsrMCPCEOSoftware com Conteudo
    '1' na dbo.UsuariosConfiguracaoVariavel). Se a conta de login não puder ler essa tabela, só o gerente passa
    e o motivo volta em `aviso`. Sem exigir_gerente, a variável nem é lida.
    """
    usuario = (usuario or "").strip()
    if not usuario or not senha:
        raise LoginInvalido()
    cur = conn.cursor()
    try:
        res = cur.execute("EXEC dbo.csspValidaSenha ?, ?", (usuario, senha)).fetchone()
        ok = bool(res and (res[0] == 1 or res[0] is True))
    except pyodbc.Error as e:
        # Falta de permissão ou procedure inexistente não é senha errada: mostra a causa real.
        if any(codigo in str(e) for codigo in _ERROS_CONFIGURACAO):
            raise
        ok = False
    if not ok:
        raise LoginInvalido()

    row = cur.execute(_SQL_USUARIO, (usuario,)).fetchone()
    if not row:
        raise LoginNegado("Não foi possível verificar os dados do usuário.")
    codigo = int(row[0]) if row[0] is not None else 0
    inativo = int(row[2]) if row[2] is not None else 1
    gerente = int(row[3]) if row[3] is not None else 0
    if inativo != 0:
        raise LoginNegado("Usuário inativo.")
    usuario_mcp, aviso = _ler_usuario_mcp(cur, codigo) if exigir_gerente else (None, "")
    acesso = _descrever_acesso(gerente == 1, usuario_mcp is True)
    if exigir_gerente and not acesso:
        motivo = (f"Usuário sem permissão de gerente nem de usuário do MCP (variável {VARIAVEL_USUARIO_MCP} "
                  "= 1 na configuração do usuário no ERP).")
        raise LoginNegado(motivo + (f" Atenção: {aviso}" if aviso else ""))
    return UsuarioErp(
        codigo=codigo,
        nome=str(row[1] or usuario),
        empresas_autorizadas=codigos_autorizados(row[4]),
        todas_empresas=todas_autorizadas(row[4]),
        acesso=acesso if exigir_gerente else "",
        aviso=aviso,
    )


def listar_empresas(conn: pyodbc.Connection, somente_ativas: bool = False) -> List[Tuple[str, str]]:
    """(código, nome) das empresas da base, em ordem de nome."""
    sql = "SELECT CodEmpresa, NomeEmpresa FROM dbo.Empresas WITH (NOLOCK)"
    if somente_ativas:
        sql += " WHERE ISNULL(InativosN, 0) = 0"
    saida = []
    for cod, nome in conn.cursor().execute(sql + " ORDER BY NomeEmpresa").fetchall():
        cod = "" if cod is None else str(cod).strip()
        nome = "" if nome is None else str(nome).strip()
        if cod:
            saida.append((cod, nome))
    return saida


def cnpjs_das_empresas(conn: pyodbc.Connection, codigos: Sequence[str]) -> Dict[str, str]:
    """{código: CNPJ só com dígitos} das empresas, do cadastro do ERP ('' se a empresa não tiver CNPJ)."""
    if not codigos:
        return {}
    sql = ("SELECT CodEmpresa, CNPJ FROM dbo.Empresas WITH (NOLOCK) WHERE CodEmpresa IN ("
           + ",".join("?" for _ in codigos) + ")")
    return {str(cod).strip(): re.sub(r"\D", "", str(cnpj or ""))
            for cod, cnpj in conn.cursor().execute(sql, tuple(codigos)).fetchall()}


def empresas_do_usuario(conn: pyodbc.Connection, usuario: UsuarioErp,
                        somente_ativas: bool = False) -> List[Tuple[str, str]]:
    """Empresas da base que estão em EmpresasAutorizado do usuário (todas, quando o campo é ","). LoginNegado
    se nenhuma."""
    empresas = [(c, n) for c, n in listar_empresas(conn, somente_ativas)
                if usuario.todas_empresas or c in usuario.empresas_autorizadas]
    if not empresas:
        raise LoginNegado("Usuário sem empresas autorizadas nesta base.")
    return sorted(empresas, key=lambda e: (e[1].casefold(), e[0]))
