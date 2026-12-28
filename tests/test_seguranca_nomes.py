"""Brechas encontradas no pente fino de segurança (16/12/2026): nomes escritos de outro jeito que o SQL Server
entende como o mesmo objeto, e CTEs que escondiam uma tabela do filtro de empresa."""

import html
import re
from pathlib import Path

import pytest

from mcpsql import procedure_acesso
from mcpsql.conexao import padrao_like
from mcpsql.sql_guard import (
    COLUNAS_SENSIVEIS_PADRAO, ConsultaRecusada, RegrasConsulta, coluna_sensivel, nome_aceito, normalizar_nome,
    parse_lista, preparar_consulta,
)

RAIZ = Path(__file__).resolve().parent.parent
SENSIVEIS = parse_lista(COLUNAS_SENSIVEIS_PADRAO)
MAPA = {("dbo", "cnsvendasrefperiodo"): ("CodEmpresa", True), ("dbo", "empresas"): ("CodEmpresa", True)}
REGRAS = RegrasConsulta(codempresa="1", mapa_empresa=MAPA, colunas_sensiveis=SENSIVEIS)
FILTRO = re.compile(r"\bWHERE\b.*\.CodEmpresa = 1")  # filtro qualificado pela tabela, no WHERE


def _largura_total(texto: str) -> str:
    """'Senha' → 'Ｓｅｎｈａ' (letras de largura total, que o SQL Server iguala às comuns)."""
    return "".join(chr(ord(c) + 0xFEE0) for c in texto)


@pytest.mark.parametrize("nome, esperado", [
    ("Senha", "senha"), ("[Senha ]", "senha"), ("Sénha", "senha"), (_largura_total("Senha"), "senha"),
    ("  cnsVendas  ", "cnsvendas"), ("NomeMãe", "nomemae"),
])
def test_normalizar_nome_compara_como_o_sql_server(nome, esperado):
    assert normalizar_nome(nome) == esperado


def test_nome_aceito_recusa_caracteres_invisiveis():
    assert nome_aceito("Média Geral")
    assert not nome_aceito("Sen­ha")      # hífen invisível: a colação o ignora
    assert not nome_aceito("Sen​ha")      # espaço de largura zero
    assert not nome_aceito("Valor€")


@pytest.mark.parametrize("coluna", [
    _largura_total("SenhaSMTP"), "SénhaSMTP", "[SenhaSMTP ]", "CodeAutorizacaoAPICobranca", "SalarioMensal",
    "DataNascimento", "NomeMae", "FavCartaoNumero", "RendaMensal", "ClientSecret",
])
def test_coluna_sensivel_escrita_de_outro_jeito_e_recusada(coluna):
    with pytest.raises(ConsultaRecusada):
        preparar_consulta(f"SELECT [{coluna}] AS x FROM Empresas", REGRAS)


@pytest.mark.parametrize("coluna", ["NomePais", "SecretariaCaixaControle", "NomeCliente"])
def test_padroes_novos_nao_pegam_colunas_comuns(coluna):
    assert not coluna_sensivel(coluna, SENSIVEIS)


def test_hifen_invisivel_no_nome_e_recusado():
    with pytest.raises(ConsultaRecusada, match="caracteres não permitidos"):
        preparar_consulta("SELECT [Sen­haSMTP] AS x FROM Empresas", REGRAS)


@pytest.mark.parametrize("tabela", [
    "[cnsvendasrefperiodo ]", "[dbo ].[cnsvendasrefperiodo]", "[cnsvendasrefperíodo]",
    f"[{_largura_total('cnsvendasrefperiodo')}]", "CNSVENDASREFPERIODO",
])
def test_view_escrita_de_outro_jeito_recebe_o_filtro_de_empresa(tabela):
    assert FILTRO.search(preparar_consulta(f"SELECT CodEmpresa FROM {tabela}", REGRAS))


def test_tabela_bloqueada_com_espaco_no_fim_e_recusada():
    with pytest.raises(ConsultaRecusada):
        preparar_consulta("SELECT NomeUsuario FROM [Usuarios ]", REGRAS)


def test_cte_com_nome_de_view_filtrada_e_recusada():
    """A CTE declarada depois não vale dentro da anterior: lá o nome ainda é a view, sem filtro."""
    sql = ("WITH a AS (SELECT CodEmpresa FROM cnsvendasrefperiodo), cnsvendasrefperiodo AS (SELECT 1 AS y) "
           "SELECT CodEmpresa FROM a")
    with pytest.raises(ConsultaRecusada, match="nome de uma tabela"):
        preparar_consulta(sql, REGRAS)


def test_cte_declarada_depois_vale_como_tabela_no_modo_estrito():
    regras = RegrasConsulta(codempresa="1", mapa_empresa=MAPA, modo_estrito=True, colunas_sensiveis=SENSIVEIS)
    sql = "WITH a AS (SELECT x FROM Itens), Itens AS (SELECT 1 AS x) SELECT x FROM a"
    with pytest.raises(ConsultaRecusada, match="não possui coluna de empresa"):
        preparar_consulta(sql, regras)


@pytest.mark.parametrize("sql", [
    "WITH v AS (SELECT CodEmpresa FROM cnsvendasrefperiodo) SELECT CodEmpresa FROM v",
    "WITH v AS (SELECT CodEmpresa FROM cnsvendasrefperiodo) SELECT CodEmpresa FROM v UNION ALL SELECT CodEmpresa FROM v",
    "WITH a AS (SELECT CodEmpresa FROM cnsvendasrefperiodo), b AS (SELECT CodEmpresa FROM a) SELECT CodEmpresa FROM b",
])
def test_ctes_normais_continuam_aceitas_e_filtradas(sql):
    assert FILTRO.search(preparar_consulta(sql, REGRAS))


def test_cte_recursiva_e_apelido_com_acento_continuam_aceitos():
    preparar_consulta("WITH n AS (SELECT 1 AS i UNION ALL SELECT i + 1 FROM n WHERE i < 3) SELECT i FROM n", REGRAS)
    assert FILTRO.search(preparar_consulta(
        "SELECT COUNT(1) AS [Média Geral] FROM cnsvendasrefperiodo ORDER BY [Média Geral]", REGRAS))


@pytest.mark.parametrize("padrao, like", [
    ("*cpf*", "%cpf%"), ("rg", "rg"), ("*_rg", "%[_]rg"), ("*e_mail*", "%e[_]mail%"), ("*nomemae", "%nomemae"),
])
def test_padrao_like(padrao, like):
    assert padrao_like(padrao) == like


@pytest.mark.parametrize("arquivo", ["criar_logins_csagente.sql", "Instalacao MCP SQL CEOSoftware.html"])
def test_script_sql_nega_as_mesmas_colunas_do_validador(arquivo):
    """O DENY por coluna do script e o bloqueio do validador usam a mesma lista (também no passo a passo)."""
    texto = html.unescape((RAIZ / arquivo).read_text(encoding="utf-8"))
    bloco = texto[texto.index("-- colunas sensíveis"):texto.index(") p(padrao)")]
    no_script = set(re.findall(r"N''([^']+)''", bloco))
    assert no_script == {padrao_like(p) for p in SENSIVEIS}


def test_sql_so_da_procedure_no_manual_e_igual_ao_do_script():
    """A dbo.mcpUsuarioAcesso está no script completo, num SQL separado do manual (que não mexe nas senhas) e no
    programa (o instalador cria a procedure onde ela faltar)."""
    script = (RAIZ / "criar_logins_csagente.sql").read_text(encoding="utf-8-sig")
    manual = html.unescape((RAIZ / "Instalacao MCP SQL CEOSoftware.html").read_text(encoding="utf-8"))
    separado = manual[manual.index('id="p0-procedure"'):]
    separado = separado[:separado.index("</details>")]
    padrao = r"CREATE PROCEDURE dbo\.mcpUsuarioAcesso.*?\nEND(?=')"

    def corpo(texto):
        return re.sub("'+", "'", re.search(padrao, texto, re.S).group(0))

    assert corpo(separado) == corpo(script) == re.sub("'+", "'", procedure_acesso.SQL_CRIAR)
    assert "GRANT EXECUTE ON dbo.mcpUsuarioAcesso TO csagente_leitura" in separado
    assert not re.search(r"PASSWORD|(CREATE|ALTER) (LOGIN|USER)", separado)


@pytest.mark.parametrize("arquivo", ["criar_logins_csagente.sql", "Instalacao MCP SQL CEOSoftware.html"])
def test_script_sql_nao_da_leitura_da_tabela_inteira_de_usuarios(arquivo):
    texto = html.unescape((RAIZ / arquivo).read_text(encoding="utf-8"))
    assert "GRANT SELECT ON dbo.Usuarios TO" not in texto
    assert "GRANT SELECT ON dbo.Empresas TO" not in texto
    assert "REVOKE SELECT ON dbo.Usuarios TO csagente_login" in texto
