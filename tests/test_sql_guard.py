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
    """Tabela com coluna de empresa vira subconsulta filtrada, mantendo o alias."""
    sql = preparar("SELECT v.Total FROM dbo.Vendas v WHERE v.Total > 10")
    assert "CodEmpresa = 7" in sql
    assert "AS v" in sql
    assert sql.count("SELECT") == 2


def test_filtra_sem_schema_e_sem_alias():
    """Tabela sem schema e sem alias também é filtrada, usando o próprio nome como alias."""
    sql = preparar("SELECT Vendas.Total FROM Vendas")
    assert "CodEmpresa = 7" in sql
    assert "AS Vendas" in sql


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
    """WHERE com OR 1=1 não escapa do filtro, que fica na subconsulta interna."""
    sql = preparar("SELECT * FROM Vendas WHERE CodEmpresa = 1 OR 1=1")
    assert "(SELECT * FROM Vendas WHERE CodEmpresa = 7) AS Vendas" in sql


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
