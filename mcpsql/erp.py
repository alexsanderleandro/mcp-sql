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

Se a conta de login não puder ler a dbo.UsuariosConfiguracaoVariavel (criar_logins_csagente.sql anterior a
24/12/2026 na base), quem não é gerente fica `pendente`: o configurar.py confere a variável com a conta de
leitura (ler_usuario_mcp), depois que a senha dela é digitada. Assim o usuário só do MCP não depende do gerente.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

import pyodbc

# Erros do SQL Server que indicam base mal configurada, não senha errada:
# 229 = permissão negada no objeto; 2812 = procedure não encontrada.
_ERROS_CONFIGURACAO = ("(229)", "(2812)")
# Nome do objeto na mensagem de permissão negada, em inglês ("on the object 'X'") ou português ("no objeto 'X'").
_RE_OBJETO = re.compile(r"(?:object|objeto) '([^']+)'", re.I)
# Onde o analista acha o SQL que devolve as permissões que a atualização do ERP apaga.
COMO_REAPLICAR = ("Rode nesta base, como sysadmin, o SQL \"Depois de cada atualização do ERP\" do manual de "
                  "instalação (Passo 0; arquivo reaplicar_permissoes_pos_atualizacao.sql), que não pede senha, ou o "
                  "criar_logins_csagente.sql de novo com as mesmas senhas, e instale de novo.")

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
    aviso: str = ""   # por que a variável UsrMCPCEOSoftware não pôde ser lida com a conta de login
    pendente: bool = False  # não é gerente e a conta de login não lê a variável: conferir com a conta de leitura


class VariavelIlegivel(Exception):
    """A variável UsrMCPCEOSoftware não pôde ser lida. `sem_permissao` True: a conta conectada não lê a tabela
    (outra conta pode ler); False: a base não tem a tabela (ERP desatualizado)."""

    def __init__(self, sem_permissao: bool):
        """Guarda o motivo e monta a mensagem."""
        self.sem_permissao = sem_permissao
        super().__init__(f"a conta não lê a tabela {TABELA_VARIAVEIS}" if sem_permissao
                         else f"a base não tem a tabela {TABELA_VARIAVEIS} (atualize o ERP)")


def todas_autorizadas(empresas_autorizado: Optional[str]) -> bool:
    """True quando EmpresasAutorizado tem só vírgula(s), sem nenhum código: o ERP grava "," para o usuário
    que acessa todas as empresas da base. Vazio ou NULL não libera nada."""
    texto = str(empresas_autorizado or "").strip()
    return bool(texto) and not texto.replace(",", "").strip()


def codigos_autorizados(empresas_autorizado: Optional[str]) -> Set[str]:
    """Códigos da coluna EmpresasAutorizado ("1,2,5")."""
    return {c.strip() for c in str(empresas_autorizado or "").split(",") if c.strip()}


def ler_usuario_mcp(cur, codigo: int) -> Tuple[bool, List[str]]:
    """O usuário tem a variável UsrMCPCEOSoftware com Conteudo '1' na dbo.UsuariosConfiguracaoVariavel?

    Devolve (usuário do MCP, conteúdos achados para ele). Sem a linha da variável, ou com outro conteúdo, é False;
    os conteúdos servem para explicar a recusa (motivo_sem_acesso). Se a tabela não existir (erro 208) ou a conta
    conectada não puder lê-la (erros 229/230), levanta VariavelIlegivel. Outros erros sobem.
    """
    try:
        linhas = cur.execute(_SQL_USUARIO_MCP, (codigo, VARIAVEL_USUARIO_MCP)).fetchall()
    except pyodbc.Error as e:
        texto = str(e)
        if _ERRO_TABELA_AUSENTE in texto:
            raise VariavelIlegivel(sem_permissao=False) from e
        if any(codigo_erro in texto for codigo_erro in _ERROS_SEM_PERMISSAO):
            raise VariavelIlegivel(sem_permissao=True) from e
        raise
    conteudos = [str(l[0] if l[0] is not None else "").strip() for l in linhas]
    return "1" in conteudos, conteudos


def motivo_sem_acesso(conteudos: Sequence[str]) -> str:
    """Texto da recusa de quem não é gerente nem usuário do MCP, dizendo o que foi achado na variável."""
    texto = (f"Usuário não liberado para o MCP: marque-o como usuário do MCP no cadastro de usuários do ERP "
             f"(variável {VARIAVEL_USUARIO_MCP} = 1 na configuração do usuário).")
    if not conteudos:
        return texto + " A variável não está gravada para ele nesta base."
    return texto + " A variável está gravada com " + ", ".join(repr(c) for c in conteudos) + ", e precisa ser 1."


def _descrever_acesso(gerente: bool, usuario_mcp: bool) -> str:
    """Texto do tipo de acesso: 'gerente', 'usuário do MCP', os dois juntos ou '' (nenhum)."""
    return " e ".join(t for t, ok in (("gerente", gerente), ("usuário do MCP", usuario_mcp)) if ok)


def explicar_falha_login(erro: Exception, acao: str = "validar a senha do ERP") -> str:
    """Explica, para quem instala, um erro do SQL Server da conta de login (csagente_login).

    Permissão negada (229 no objeto, 230 na coluna) quase sempre vem de uma atualização do ERP: ela apaga e cria
    de novo a dbo.csspValidaSenha (ou uma tabela), e o SQL Server descarta as permissões do objeto recriado. Nesse
    caso o texto diz o objeto, a causa e o SQL que devolve as permissões. 2812 é a procedure que não existe na
    base escolhida. Outros erros voltam como "Falha ao <acao>". O texto original vai no fim, como detalhe técnico.
    """
    texto = str(erro)
    if "(2812)" in texto:
        causa = ("A base escolhida não tem a procedure dbo.csspValidaSenha: confira se o banco é uma base do ERP "
                 "e se a atualização do ERP terminou.")
    elif "(229)" in texto or "(230)" in texto:
        achado = _RE_OBJETO.search(texto)
        objeto = f"dbo.{achado.group(1)}" if achado else "um objeto do ERP"
        verbo = "executar" if "EXECUTE" in texto.upper() else "ler"
        causa = (f"A conta de login (csagente_login) não tem permissão para {verbo} a {objeto} nesta base. "
                 "Isso acontece depois de uma atualização do ERP, que recria esses objetos e apaga as permissões "
                 f"deles. {COMO_REAPLICAR}")
    else:
        return f"Falha ao {acao}: {texto}"
    return f"{causa}\nDetalhe técnico: {texto}"


def validar_usuario(conn: pyodbc.Connection, usuario: str, senha: str, exigir_gerente: bool = True) -> UsuarioErp:
    """Valida usuário e senha no ERP. Levanta LoginInvalido, LoginNegado ou pyodbc.Error (configuração).

    Regras, nesta ordem: senha aceita pela dbo.csspValidaSenha; usuário ativo (InativosN = 0); e, com
    exigir_gerente, ser gerente (PDVGerenteSN = 1) OU usuário do MCP (variável UsrMCPCEOSoftware com Conteudo
    '1' na dbo.UsuariosConfiguracaoVariavel). Se a conta de login não tiver permissão nessa tabela, quem não é
    gerente volta `pendente` (o configurar.py confere com a conta de leitura) e o motivo vai em `aviso`; sem a
    tabela na base, só o gerente passa. Sem exigir_gerente, a variável nem é lida.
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
    usuario_mcp, conteudos, aviso, pendente = False, [], "", False
    if exigir_gerente:
        try:
            usuario_mcp, conteudos = ler_usuario_mcp(cur, codigo)
        except VariavelIlegivel as e:
            if e.sem_permissao:
                aviso = (f"a conta de login não lê a tabela {TABELA_VARIAVEIS}: rode de novo o "
                         "criar_logins_csagente.sql nesta base (como sysadmin), ou o "
                         "reaplicar_permissoes_pos_atualizacao.sql, se o ERP foi atualizado.")
                pendente = gerente != 1
            else:
                aviso = f"{e}: a variável {VARIAVEL_USUARIO_MCP} não pôde ser conferida."
    acesso = _descrever_acesso(gerente == 1, usuario_mcp)
    if exigir_gerente and not acesso and not pendente:
        raise LoginNegado(motivo_sem_acesso(conteudos) + (f" Atenção: {aviso}" if aviso else ""))
    return UsuarioErp(
        codigo=codigo,
        nome=str(row[1] or usuario),
        empresas_autorizadas=codigos_autorizados(row[4]),
        todas_empresas=todas_autorizadas(row[4]),
        acesso=acesso if exigir_gerente else "",
        aviso=aviso,
        pendente=pendente,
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
