"""Validação e reescrita do SQL (sql_guard): somente leitura, filtro de empresa, bloqueios e colunas sensíveis."""

import pytest

from mcpsql.sql_guard import ConsultaRecusada, RegrasConsulta, preparar_consulta

MAPA = {
    ("dbo", "vendas"): ("CodEmpresa", True),
    ("dbo", "clientes"): ("CodEmpresa", True),
    ("dbo", "vw_faturamento"): ("CodEmpresa", True),
    ("dbo", "filiais"): ("CodEmpresaTxt", False),
}
REGRAS = RegrasConsulta(codempresa="7", mapa_empresa=MAPA, tabelas_bloqueadas=frozenset({"usuarios"}))


def preparar(sql, regras=REGRAS):
    """Atalho para preparar_consulta com as regras padrão dos testes (empresa 7)."""
    return preparar_consulta(sql, regras)


def test_filtra_tabela_com_coluna_de_empresa_mantendo_alias():
    """Tabela com coluna de empresa recebe o filtro no WHERE, qualificado pelo alias (sem subconsulta com
    SELECT *, que esbarraria nas colunas sensíveis negadas à conta de leitura)."""
    sql = preparar("SELECT v.Total FROM dbo.Vendas v WHERE v.Total > 10")
    assert "WHERE (v.Total > 10) AND v.CodEmpresa = 7" in sql
    assert sql.count("SELECT") == 1


def test_filtra_sem_schema_e_sem_alias():
    """Tabela sem schema e sem alias também é filtrada, usando o próprio nome como alias."""
    sql = preparar("SELECT Vendas.Total FROM Vendas")
    assert sql.endswith("FROM Vendas WHERE Vendas.CodEmpresa = 7")


def test_filtra_todas_as_tabelas_do_join_e_subconsultas():
    """Todas as ocorrências (JOIN e subconsulta) recebem o filtro de empresa."""
    sql = preparar(
        "SELECT c.Nome, SUM(v.Total) FROM Vendas v JOIN Clientes c ON c.Id = v.IdCliente "
        "WHERE v.IdCliente IN (SELECT Id FROM Clientes WHERE Ativo = 1) GROUP BY c.Nome"
    )
    assert sql.count("CodEmpresa = 7") == 3


def test_tabela_sem_coluna_de_empresa_nao_e_filtrada_no_modo_padrao():
    """No modo filtrar, tabela sem coluna de empresa passa sem filtro."""
    sql = preparar("SELECT TOP 5 * FROM Produtos")
    assert "CodEmpresa" not in sql


def test_modo_estrito_recusa_tabela_sem_coluna_nao_liberada():
    """No modo estrito, só tabelas globais sem coluna de empresa são aceitas."""
    regras = RegrasConsulta(codempresa="7", mapa_empresa=MAPA, modo_estrito=True, tabelas_globais=frozenset({"produtos"}))
    assert "Produtos" in preparar("SELECT * FROM Produtos", regras)
    with pytest.raises(ConsultaRecusada):
        preparar("SELECT * FROM ItensVenda", regras)


def test_cte_nao_e_tratada_como_tabela_e_tabela_interna_e_filtrada():
    """Referência a CTE não é filtrada; a tabela dentro da CTE é."""
    sql = preparar("WITH t AS (SELECT IdCliente, SUM(Total) s FROM Vendas GROUP BY IdCliente) SELECT * FROM t")
    assert sql.count("CodEmpresa = 7") == 1


def test_coluna_texto_usa_literal_string():
    """Coluna de empresa textual recebe o código como string."""
    assert "CodEmpresaTxt = '7'" in preparar("SELECT * FROM Filiais")


def test_empresa_nao_numerica_em_coluna_numerica_e_recusada():
    """Código de empresa não numérico (tentativa de injeção) em coluna numérica é recusado."""
    regras = RegrasConsulta(codempresa="7 OR 1=1", mapa_empresa=MAPA)
    with pytest.raises(ConsultaRecusada):
        preparar("SELECT * FROM Vendas", regras)


def test_tentativa_de_burlar_filtro_com_or_continua_filtrada():
    """WHERE com OR 1=1 não escapa do filtro: a condição original fica entre parênteses."""
    sql = preparar("SELECT * FROM Vendas WHERE CodEmpresa = 1 OR 1=1")
    assert "WHERE (CodEmpresa = 1 OR 1 = 1) AND Vendas.CodEmpresa = 7" in sql


@pytest.mark.parametrize("sql", [
    "UPDATE Vendas SET Total = 0",
    "DELETE FROM Vendas",
    "SELECT * FROM Vendas; DROP TABLE Vendas",
    "SELECT * INTO #x FROM Vendas",
    "EXEC sp_who",
    "SELECT * FROM OPENROWSET('SQLNCLI', 'x', 'SELECT 1')",
    "SELECT * FROM OutroBanco.dbo.Vendas",
    "SELECT * FROM Usuarios",
    "SELECT * FROM dbo.Usuarios u",
    "SELECT * FROM sys.sql_logins",
    "SELECT 1; SELECT 2",
    "",
    "-- só comentário",
])
def test_recusa_comandos_perigosos(sql):
    """Escrita, múltiplos comandos, INTO, EXEC, OPENROWSET, outro banco, Usuarios, sys e vazio são recusados."""
    with pytest.raises(ConsultaRecusada):
        preparar(sql)


def test_palavras_proibidas_dentro_de_string_sao_permitidas():
    """Palavra proibida dentro de literal de texto não bloqueia a consulta."""
    sql = preparar("SELECT * FROM Produtos WHERE Descricao = 'DELETE'")
    assert "'DELETE'" in sql


def test_ponto_e_virgula_final_e_aceito():
    """Um ';' no final da consulta é aceito."""
    assert preparar("SELECT TOP 1 * FROM Produtos;")


def test_information_schema_e_permitido():
    """INFORMATION_SCHEMA pode ser consultado."""
    assert preparar("SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES")


# ------------------------------------------------------------ colunas sensíveis
import pytest as _pytest

from mcpsql.sql_guard import COLUNAS_SENSIVEIS_PADRAO, ConsultaRecusada as _Recusada, RegrasConsulta as _Regras
from mcpsql.sql_guard import coluna_sensivel, parse_lista, preparar_consulta as _preparar

_SENS = _Regras(codempresa="1", mapa_empresa={("dbo", "clientes"): ("CodEmpresa", True)},
                colunas_sensiveis=parse_lista(COLUNAS_SENSIVEIS_PADRAO))


@_pytest.mark.parametrize("sql", [
    "SELECT Nome, CPF FROM Clientes",
    "SELECT Nome AS n, [CpfCnpj] AS doc FROM Clientes",
    "SELECT Nome FROM Clientes WHERE Email LIKE '%@x.com'",
    "SELECT LEFT(c.Telefone1, 4) AS ddd FROM Clientes c",
    "SELECT COUNT(DISTINCT Celular) FROM Clientes",
    "SELECT * FROM Clientes",
    "SELECT c.* FROM Clientes c",
    "SELECT x.a FROM (SELECT * FROM Clientes) AS x",
    "WITH t(a) AS (SELECT Nome FROM Clientes) SELECT a FROM t",
    "SELECT Nome FROM Fornecedores UNION ALL SELECT RG FROM Clientes",
])
def test_colunas_sensiveis_recusadas(sql):
    """Colunas sensíveis são recusadas em qualquer posição, inclusive via SELECT *, alias de coluna e UNION."""
    with _pytest.raises(_Recusada):
        _preparar(sql, _SENS)


def test_consultas_normais_continuam_permitidas():
    """Com a lista de colunas sensíveis ativa, consultas comuns e COUNT(*) continuam aceitas."""
    sql = _preparar("SELECT c.Nome, COUNT(*) AS qtd FROM Clientes c GROUP BY c.Nome", _SENS)
    assert "CodEmpresa = 1" in sql and "COUNT(*)" in sql


def test_sem_lista_sensivel_select_estrela_permitido():
    """Sem colunas sensíveis configuradas, SELECT * é aceito."""
    assert "CodEmpresa = 1" in _preparar("SELECT * FROM Clientes", _Regras(
        codempresa="1", mapa_empresa={("dbo", "clientes"): ("CodEmpresa", True)}))


def test_coluna_sensivel_padroes():
    """Padrões com curinga casam com CPF, e-mail, telefone e RG, mas não com colunas comuns."""
    p = parse_lista(COLUNAS_SENSIVEIS_PADRAO)
    assert coluna_sensivel("CPF_CNPJ", p) and coluna_sensivel("[EMail]", p) and coluna_sensivel("Telefone2", p)
    assert coluna_sensivel("RG", p) and not coluna_sensivel("Cargo", p) and not coluna_sensivel("NomeCliente", p)


# ------------------------------------------------------------------ filtro de empresa no lugar (sem SELECT *)
def test_left_join_recebe_o_filtro_no_on_e_a_principal_no_where():
    """No LEFT JOIN, o filtro da tabela juntada vai no ON (as linhas da principal continuam vindo)."""
    sql = preparar("SELECT v.Total, c.Nome FROM Vendas v LEFT JOIN Clientes c ON c.Id = v.IdCliente")
    assert "LEFT JOIN Clientes AS c ON (c.Id = v.IdCliente) AND c.CodEmpresa = 7 WHERE v.CodEmpresa = 7" in sql
    assert "SELECT *" not in sql


def test_or_no_on_nao_escapa_do_filtro():
    """Um OR no ON fica entre parênteses, antes do AND do filtro."""
    sql = preparar("SELECT v.Total FROM Vendas v JOIN Clientes c ON c.Id = v.IdCliente OR 1=1")
    assert "ON (c.Id = v.IdCliente OR 1 = 1) AND c.CodEmpresa = 7" in sql


def test_join_por_virgula_filtra_as_duas_no_where():
    """FROM a, b: os dois filtros entram no WHERE."""
    sql = preparar("SELECT v.Total FROM Vendas v, Clientes c WHERE c.Id = v.IdCliente")
    assert "v.CodEmpresa = 7" in sql and "c.CodEmpresa = 7" in sql and "SELECT *" not in sql


def test_right_e_full_join_usam_a_subconsulta_filtrada():
    """RIGHT/FULL JOIN: filtrar no WHERE mudaria o resultado, então as tabelas viram subconsultas filtradas."""
    for juncao in ("RIGHT", "FULL"):
        sql = preparar(f"SELECT v.Total FROM Vendas v {juncao} JOIN Clientes c ON c.Id = v.IdCliente")
        assert "(SELECT * FROM Vendas WHERE CodEmpresa = 7) AS v" in sql
        assert "(SELECT * FROM Clientes WHERE CodEmpresa = 7) AS c" in sql


def test_subconsulta_union_e_cte_sao_filtradas_cada_uma():
    """Cada SELECT recebe o filtro da sua tabela, com o nome que ela tem naquele SELECT."""
    sql = preparar("SELECT Nome FROM Clientes WHERE Id IN (SELECT IdCliente FROM Vendas) "
                   "UNION ALL SELECT x.Nome FROM Clientes x")
    assert "FROM Vendas WHERE Vendas.CodEmpresa = 7" in sql
    assert "Clientes.CodEmpresa = 7" in sql and "x.CodEmpresa = 7" in sql


def test_varias_empresas_qualificadas_pelo_alias():
    """Várias empresas: IN qualificado pelo alias da tabela."""
    sql = preparar("SELECT v.Total FROM Vendas v", RegrasConsulta(codempresa="3,8", mapa_empresa=MAPA))
    assert "WHERE v.CodEmpresa IN (3, 8)" in sql
