"""
Login do ERP (padrão CEOSoftware), usado só pelo configurar.py
==============================================================
Adaptado de CSAgente/common/authentication.py (verify_user e list_companies), com as mesmas
regras: senha validada pela dbo.csspValidaSenha, usuário ativo, (opcional) gerente, e a empresa
precisa estar em EmpresasAutorizado. No ERP, EmpresasAutorizado só com vírgula(s) (",") quer dizer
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


def todas_autorizadas(empresas_autorizado: Optional[str]) -> bool:
    """True quando EmpresasAutorizado tem só vírgula(s), sem nenhum código: o ERP grava "," para o usuário
    que acessa todas as empresas da base. Vazio ou NULL não libera nada."""
    texto = str(empresas_autorizado or "").strip()
    return bool(texto) and not texto.replace(",", "").strip()


def codigos_autorizados(empresas_autorizado: Optional[str]) -> Set[str]:
    """Códigos da coluna EmpresasAutorizado ("1,2,5")."""
    return {c.strip() for c in str(empresas_autorizado or "").split(",") if c.strip()}


def validar_usuario(conn: pyodbc.Connection, usuario: str, senha: str, exigir_gerente: bool = True) -> UsuarioErp:
    """Valida usuário e senha no ERP. Levanta LoginInvalido, LoginNegado ou pyodbc.Error (configuração)."""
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

    row = cur.execute(
        "SELECT CodUsuario, NomeUsuario, InativosN, PDVGerenteSN, EmpresasAutorizado "
        "FROM dbo.Usuarios WITH (NOLOCK) WHERE NomeUsuario = ?",
        (usuario,),
    ).fetchone()
    if not row:
        raise LoginNegado("Não foi possível verificar os dados do usuário.")
    inativo = int(row[2]) if row[2] is not None else 1
    gerente = int(row[3]) if row[3] is not None else 0
    if inativo != 0:
        raise LoginNegado("Usuário inativo.")
    if exigir_gerente and gerente != 1:
        raise LoginNegado("Usuário sem permissão de gerente.")
    return UsuarioErp(
        codigo=int(row[0]) if row[0] is not None else 0,
        nome=str(row[1] or usuario),
        empresas_autorizadas=codigos_autorizados(row[4]),
        todas_empresas=todas_autorizadas(row[4]),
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
