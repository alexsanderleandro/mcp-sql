"""
sql_guard.py
============
Cópia de CSAgente/common/sql_guard.py: qualquer correção de segurança deve ser feita nos dois projetos.

Validação e reescrita de consultas SQL geradas pela IA.

Garantias aplicadas a toda consulta antes de chegar ao SQL Server:
  1. Somente leitura: um único comando SELECT / WITH, sem palavras proibidas.
  2. Sem acesso a outros bancos/servidores (nomes com 3 ou 4 partes são recusados).
  3. Tabelas bloqueadas (ex.: Usuarios, que guarda senhas) e o schema `sys` são recusados.
  4. Filtro obrigatório por empresa: toda tabela/view que possui a coluna de empresa recebe o
     filtro da empresa do login onde é usada, qualificado pelo nome ou alias dela:

        FROM dbo.Vendas v WHERE x            →   FROM dbo.Vendas v WHERE (x) AND v.CodEmpresa = 1
        LEFT JOIN Clientes c ON c.Id = v.Id  →   LEFT JOIN Clientes c ON (c.Id = v.Id) AND c.CodEmpresa = 1

     Onde isso mudaria o resultado (RIGHT/FULL JOIN, PIVOT, join aninhado), a tabela vira uma
     subconsulta filtrada: FROM (SELECT * FROM dbo.Vendas WHERE CodEmpresa = 1) AS v.
     Assim a IA não consegue ler dados de outra empresa, mesmo que tente.

Colunas sensíveis (dados pessoais: CPF, e-mail, telefone...): quando configuradas,
qualquer referência a elas é recusada, `SELECT *` não é aceito (as colunas precisam ser
nomeadas) e listas de colunas em aliases/CTEs são proibidas — assim um dado protegido
não consegue chegar ao resultado com outro nome. O servidor MCP ainda mascara, no
resultado, qualquer coluna cujo nome seja sensível (segunda barreira).

Modo "estrito": além disso, tabelas SEM a coluna de empresa só podem ser lidas se
estiverem na lista de tabelas globais (cadastros compartilhados). Use quando houver
tabelas-filhas (ex.: itens de pedido) que não têm a coluna de empresa.
"""

from __future__ import annotations

import fnmatch
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, Optional, Tuple

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

PALAVRAS_PROIBIDAS = frozenset({
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE", "EXEC", "EXECUTE",
    "MERGE", "GRANT", "REVOKE", "DENY", "BACKUP", "RESTORE", "INTO", "XP_CMDSHELL",
    "SP_EXECUTESQL", "OPENROWSET", "OPENQUERY", "OPENDATASOURCE", "OPENXML", "WAITFOR",
    "SHUTDOWN", "DBCC", "KILL", "RECONFIGURE", "BULK",
})

SCHEMAS_BLOQUEADOS = frozenset({"sys"})

# Padrão de colunas de dados pessoais (sobrescrito por SQL_COLUNAS_SENSIVEIS; vazio desativa).
COLUNAS_SENSIVEIS_PADRAO = (
    "*cpf*,rg,*_rg,*email*,*e_mail*,*senha*,*fone*,*celular*,*whatsapp*,*password*,*token*,*secret,*secretkey*,"
    "*secret_key*,*chave_api*,numerocartao,*numcartao*,*cartaonumero*,cvv,*autorizacaoapi*,*nascimento*,*nomemae,"
    "*nomepai,*rendamensal*,*salario*"
)

# (schema, tabela) em minúsculas → (coluna de empresa, coluna é numérica)
MapaEmpresa = Dict[Tuple[str, str], Tuple[str, bool]]


class ConsultaRecusada(Exception):
    """Consulta recusada pelas regras de segurança (mensagem segura para devolver à IA)."""


@dataclass(frozen=True)
class RegrasConsulta:
    """Regras aplicadas a uma consulta: empresa(s) da sessão (um código ou vários separados por vírgula),
    tabelas com coluna de empresa, bloqueadas, modo estrito, tabelas globais e colunas sensíveis.
    """
    codempresa: str
    mapa_empresa: MapaEmpresa = field(default_factory=dict)
    tabelas_bloqueadas: FrozenSet[str] = frozenset({"usuarios"})
    modo_estrito: bool = False
    tabelas_globais: FrozenSet[str] = frozenset()
    schema_padrao: str = "dbo"
    colunas_sensiveis: FrozenSet[str] = frozenset()  # padrões em minúsculas, aceitam * e ?
    # Tabelas e views das áreas do ERP sem permissão para o usuário (MenuEstrutura): (padrão, nome da área).
    padroes_bloqueados: Tuple[Tuple[str, str], ...] = ()


def mensagem_sem_permissao(area: str) -> str:
    """Recusa por falta de permissão no ERP (rotinas do menu do usuário)."""
    return (f"Sem permissão no ERP: a área '{area}' não está liberada para este usuário. Não tente obter esses "
            "dados por outras tabelas ou views; explique ao usuário que, se ele precisar dessas informações, deve pedir a "
            "liberação ao seu supervisor. Se ele disser que já foi liberada, chame situacao_licenca, que confere de novo.")


def normalizar_nome(nome: Optional[str]) -> str:
    """Nome de tabela, schema ou coluna como o SQL Server o compara nas colações do ERP (ex.: Latin1_General_CI_AI):
    sem diferença de maiúsculas, acentos e largura das letras ('Ｓｅｎｈａ' e 'Sénha' valem 'senha'), sem colchetes
    e sem os espaços das pontas ('[Tabela ]' é a mesma Tabela)."""
    texto = unicodedata.normalize("NFKD", str(nome or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.strip().strip("[]").strip().casefold()


def nome_aceito(nome: Optional[str]) -> bool:
    """True se, depois de normalizado, o nome só tem caracteres ASCII visíveis (e espaço).

    Outros caracteres podem ser ignorados ou equiparados pela colação do SQL Server (hífen invisível,
    caracteres de formatação...) e deixar um nome protegido passar com outra grafia: são recusados.
    """
    return all(" " <= c <= "~" for c in normalizar_nome(nome))


def coluna_sensivel(nome: str, padroes: Iterable[str]) -> bool:
    """True se o nome da coluna casa com algum padrão (ex.: 'cpf', '*email*', '*fone*'), comparando como o
    SQL Server compara (normalizar_nome)."""
    n = normalizar_nome(nome)
    return any(fnmatch.fnmatchcase(n, p) for p in padroes)


def _verificar_colunas_sensiveis(arvore: exp.Expression, padroes: FrozenSet[str]) -> None:
    """Recusa SELECT * (exceto COUNT(*)), listas de colunas em aliases/CTEs e qualquer coluna com nome
    sensível.
    """
    for estrela in arvore.find_all(exp.Star):
        if not isinstance(estrela.parent, exp.Count):
            raise ConsultaRecusada(
                "SELECT * não é permitido: informe as colunas pelo nome (use descrever_tabela para vê-las)."
            )
    for alias in arvore.find_all(exp.TableAlias):
        if alias.args.get("columns"):
            raise ConsultaRecusada("Listas de colunas em aliases ou CTEs não são permitidas; use 'expressão AS nome'.")
    for coluna in arvore.find_all(exp.Column):
        if coluna_sensivel(coluna.name, padroes):
            raise ConsultaRecusada(
                f"A coluna '{coluna.name}' contém dados protegidos (pessoais ou senhas) e não pode ser consultada."
            )


def _remover_comentarios(sql: str) -> str:
    """Remove comentários -- e /* */ do SQL."""
    sql = re.sub(r"--.*?$", "", sql, flags=re.MULTILINE)
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    return sql.strip()


def validar_somente_leitura(sql: str) -> str:
    """Primeira barreira (textual). Devolve o SQL limpo ou levanta ConsultaRecusada."""
    limpa = _remover_comentarios(sql or "")
    if not limpa:
        raise ConsultaRecusada("Consulta vazia.")
    limpa = limpa.rstrip().rstrip(";").strip()
    if ";" in limpa:
        raise ConsultaRecusada("Múltiplos comandos (;) não são permitidos.")
    if not re.match(r"^(SELECT|WITH)\b", limpa, flags=re.IGNORECASE):
        raise ConsultaRecusada("Apenas consultas SELECT ou WITH são permitidas.")
    sem_strings = re.sub(r"'([^']|'')*'", "''", limpa)
    tokens = set(re.findall(r"\b[A-Z_]+\b", sem_strings.upper()))
    bloqueadas = tokens & PALAVRAS_PROIBIDAS
    if bloqueadas:
        raise ConsultaRecusada(f"Comando proibido detectado ({', '.join(sorted(bloqueadas))}).")
    return limpa


def _literal_empresa(codempresa: str, numerica: bool) -> exp.Expression:
    """Literal SQL do código da empresa: número validado para coluna numérica, texto nos demais casos."""
    if numerica:
        if not re.fullmatch(r"-?\d+", codempresa.strip()):
            raise ConsultaRecusada("Código de empresa inválido para coluna numérica.")
        return exp.Literal.number(codempresa.strip())
    return exp.Literal.string(codempresa)


def _filtro_empresa(coluna: str, codempresa: str, numerica: bool,
                    tabela: Optional[exp.Identifier] = None) -> exp.Expression:
    """coluna = código (uma empresa) ou coluna IN (códigos) (várias empresas na mesma configuração).
    `tabela`: nome ou alias que qualifica a coluna (filtro aplicado direto na consulta)."""
    codigos = [c for c in (p.strip() for p in codempresa.split(",")) if c] if "," in codempresa else [codempresa]
    if not codigos:
        raise ConsultaRecusada("Nenhuma empresa configurada.")
    literais = [_literal_empresa(c, numerica) for c in codigos]
    col = exp.Column(this=exp.to_identifier(coluna), table=tabela.copy() if tabela is not None else None)
    if len(literais) == 1:
        return exp.EQ(this=col, expression=literais[0])
    return exp.In(this=col, expressions=literais)


def _e(condicao: Optional[exp.Expression], filtro: exp.Expression) -> exp.Expression:
    """(condição original) AND filtro: os parênteses impedem que um OR da consulta escape do filtro."""
    return filtro if condicao is None else exp.And(this=exp.Paren(this=condicao), expression=filtro)


def _filtrar_no_lugar(tabela: exp.Table, filtro_de) -> bool:
    """Põe o filtro de empresa direto onde a tabela é usada: no WHERE do SELECT (tabela do FROM ou de join
    interno sem ON) ou no ON do próprio join (inclusive LEFT JOIN, que continua trazendo as linhas da tabela
    principal). Devolve False nos casos em que isso mudaria o resultado (RIGHT/FULL JOIN no mesmo SELECT, PIVOT,
    join aninhado, USING): aí a tabela é trocada por uma subconsulta filtrada.

    Filtrar no lugar evita o 'SELECT *' da subconsulta, que faria o SQL Server conferir TODAS as colunas da
    tabela e recusar a consulta inteira por causa das colunas sensíveis negadas à conta de leitura."""
    if tabela.args.get("pivots") or tabela.args.get("joins"):
        return False
    pai = tabela.parent
    select = pai.parent if isinstance(pai, (exp.From, exp.Join)) else None
    if not isinstance(select, exp.Select) or (isinstance(pai, exp.Join) and pai.this is not tabela):
        return False
    if any((j.side or "").upper() in ("RIGHT", "FULL") for j in select.args.get("joins") or []):
        return False
    alias = tabela.args.get("alias")
    nome = alias.this if alias is not None and alias.this is not None else tabela.this
    filtro = filtro_de(nome)
    if isinstance(pai, exp.Join):
        if pai.args.get("using"):
            return False
        if pai.args.get("on") is not None:
            pai.set("on", _e(pai.args["on"], filtro))
            return True
        if (pai.side or "").upper() == "LEFT":
            return False
    select.set("where", exp.Where(this=_e(select.args["where"].this if select.args.get("where") else None, filtro)))
    return True


def _ctes_visiveis(arvore: exp.Expression, protegidas: Iterable[str]) -> Dict[int, FrozenSet[str]]:
    """Para cada tabela citada (id do nó), os nomes de CTE que ela enxerga, pela regra do T-SQL.

    O corpo de uma CTE só enxerga ela mesma (recursão) e as CTEs declaradas ANTES dela; um nome declarado
    depois ainda é a tabela de verdade. Sem essa regra, 'WITH a AS (SELECT ... FROM Vendas), Vendas AS (...)'
    leria a tabela Vendas sem o filtro de empresa. Recusa WITH fora do início da consulta e CTE com o nome de
    uma tabela filtrada por empresa ou bloqueada.
    """
    blocos = list(arvore.find_all(exp.With))
    if any(w.parent is not arvore for w in blocos):
        raise ConsultaRecusada("WITH só é aceito no início da consulta.")
    ctes = [c for w in blocos for c in w.expressions if isinstance(c, exp.CTE)]
    nomes = [normalizar_nome(c.alias_or_name) for c in ctes]
    protegidas = set(protegidas)
    for cte, nome in zip(ctes, nomes):
        if nome in protegidas:
            raise ConsultaRecusada(
                f"A CTE '{cte.alias_or_name}' tem o nome de uma tabela ou view do banco: use outro nome.")
    todas = frozenset(nomes)
    visiveis: Dict[int, FrozenSet[str]] = {id(t): todas for t in arvore.find_all(exp.Table)}
    for i, cte in enumerate(ctes):
        anteriores = frozenset(nomes[:i + 1])
        for t in cte.this.find_all(exp.Table):
            visiveis[id(t)] = anteriores
    return visiveis


def preparar_consulta(sql: str, regras: RegrasConsulta) -> str:
    """
    Valida e reescreve a consulta aplicando todas as garantias.
    Devolve o SQL final (T-SQL) a ser executado ou levanta ConsultaRecusada.
    """
    limpa = validar_somente_leitura(sql)

    try:
        comandos = [c for c in sqlglot.parse(limpa, read="tsql") if c is not None]
    except SqlglotError as e:
        raise ConsultaRecusada(f"Não foi possível interpretar o SQL: {str(e).splitlines()[0]}") from e

    if len(comandos) != 1 or not isinstance(comandos[0], exp.Query):
        raise ConsultaRecusada("Apenas um único comando SELECT é permitido.")
    arvore = comandos[0]

    if any(isinstance(n, exp.Into) for n in arvore.walk()):
        raise ConsultaRecusada("SELECT ... INTO não é permitido.")

    for identificador in arvore.find_all(exp.Identifier):
        if not nome_aceito(identificador.name):
            raise ConsultaRecusada(
                f"O nome '{identificador.name}' tem caracteres não permitidos: use os nomes como aparecem em "
                "descrever_tabela, sem caracteres especiais."
            )

    if regras.colunas_sensiveis:
        _verificar_colunas_sensiveis(arvore, regras.colunas_sensiveis)

    # Nomes normalizados como o SQL Server os compara: '[Tabela ]', 'Tabéla' e 'ＴＡＢＥＬＡ' são a mesma tabela.
    mapa = {(normalizar_nome(s), normalizar_nome(t)): v for (s, t), v in regras.mapa_empresa.items()}
    bloqueadas = {normalizar_nome(b) for b in regras.tabelas_bloqueadas}
    globais = {normalizar_nome(g) for g in regras.tabelas_globais}
    visiveis = _ctes_visiveis(arvore, {t for _, t in mapa} | bloqueadas)

    for tabela in list(arvore.find_all(exp.Table)):
        if not isinstance(tabela.this, exp.Identifier):
            raise ConsultaRecusada("Funções de tabela não são permitidas no FROM.")

        nome = normalizar_nome(tabela.name)
        schema = normalizar_nome(tabela.db)
        if tabela.catalog or tabela.args.get("catalog"):
            raise ConsultaRecusada("Referências a outros bancos de dados não são permitidas.")
        if nome.startswith("#") or nome.startswith("@"):
            raise ConsultaRecusada("Tabelas temporárias e variáveis de tabela não são permitidas.")
        if not schema and nome in visiveis.get(id(tabela), ()):
            continue  # referência a uma CTE da própria consulta, já definida neste ponto
        if schema in SCHEMAS_BLOQUEADOS:
            raise ConsultaRecusada(f"O schema '{schema}' não pode ser consultado.")
        if nome in bloqueadas or f"{schema}.{nome}" in bloqueadas:
            raise ConsultaRecusada(f"A tabela '{tabela.name}' não pode ser consultada.")
        for padrao, area in regras.padroes_bloqueados:
            if fnmatch.fnmatchcase(nome, padrao):
                raise ConsultaRecusada(mensagem_sem_permissao(area))
        if schema == "information_schema":
            continue

        chave = (schema or normalizar_nome(regras.schema_padrao), nome)
        info = mapa.get(chave)
        if info is None:
            if regras.modo_estrito and nome not in globais:
                raise ConsultaRecusada(
                    f"A tabela '{tabela.name}' não possui coluna de empresa e não está liberada para consulta."
                )
            continue

        coluna, numerica = info
        if _filtrar_no_lugar(tabela, lambda nome: _filtro_empresa(coluna, regras.codempresa, numerica, nome)):
            continue
        interna = tabela.copy()
        interna.set("alias", None)
        filtrada = (
            exp.select("*")
            .from_(interna)
            .where(_filtro_empresa(coluna, regras.codempresa, numerica))
        )
        alias = tabela.alias_or_name
        tabela.replace(exp.Subquery(this=filtrada, alias=exp.TableAlias(this=exp.to_identifier(alias))))

    return arvore.sql(dialect="tsql")


def parse_lista(valor: Optional[str]) -> FrozenSet[str]:
    """'Usuarios, dbo.Senhas' → frozenset({'usuarios', 'dbo.senhas'})"""
    return frozenset(p.strip().lower() for p in (valor or "").split(",") if p.strip())
