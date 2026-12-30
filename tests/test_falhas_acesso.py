"""Erros de acesso ao SQL Server em linguagem simples: servidor fora do ar, conta recusada, banco indisponível,
driver ausente e tempo esgotado. Os demais erros seguem com a mensagem técnica (a IA corrige a consulta)."""

import json
import logging

import pyodbc
import pytest

from mcpsql import servidor
from mcpsql.conexao import mensagem_falha_conexao
from tests.test_servidor import _Banco, _cfg, conta_ok  # noqa: F401 (fixture)

SERVIDOR, BANCO = "SRV-ERP", "BASE"


@pytest.mark.parametrize("erro,trecho", [
    (pyodbc.Error("08001", "[08001] [Microsoft][ODBC Driver 17 for SQL Server]Named Pipes Provider: Could not open "
                           "a connection to SQL Server [53]. (53)"), "O servidor SRV-ERP não respondeu"),
    (pyodbc.Error("HYT00", "[HYT00] [Microsoft][ODBC Driver 17 for SQL Server]Login timeout expired (0)"),
     "não respondeu"),
    (pyodbc.Error("08S01", "[08S01] Communication link failure (10054)"), "não respondeu"),
    (pyodbc.Error("28000", "[28000] [SQL Server]Login failed for user 'csagente_leitura'. (18456)"),
     "recusou a conta de acesso"),
    (pyodbc.Error("42000", "[42000] [SQL Server]Cannot open database \"BASE\" requested by the login. The login "
                           "failed. (4060) (SQLDriverConnect); [28000] Login failed for user 'x'. (18456)"),
     "O banco BASE não está disponível no servidor SRV-ERP"),
    (pyodbc.Error("IM002", "[IM002] [Microsoft][ODBC Driver Manager] Data source name not found"), "driver ODBC"),
    (pyodbc.Error("HYT00", "[HYT00] [Microsoft][ODBC Driver 17 for SQL Server]Query timeout expired (0)"),
     "passou do tempo limite"),
])
def test_erros_de_acesso_viram_explicacao_simples(erro, trecho):
    msg = mensagem_falha_conexao(erro, SERVIDOR, BANCO)
    assert msg and trecho in msg and "ODBC Driver 17" not in msg


@pytest.mark.parametrize("erro", [
    pyodbc.Error("42S22", "[SQL Server]Invalid column name 'Valorx'. (207)"),
    pyodbc.Error("22018", "Conversion failed"),
    RuntimeError("08001"),
])
def test_outros_erros_seguem_tecnicos(erro):
    assert mensagem_falha_conexao(erro, SERVIDOR, BANCO) is None


def _ferramentas_com_falha(erro, conta_ok_ja=True):
    def conectar():
        raise erro
    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=conectar)
    f._conta_ok = conta_ok_ja
    return f


def test_listar_tabelas_com_servidor_fora_do_ar(conta_ok):
    f = _ferramentas_com_falha(pyodbc.Error("08001", "TCP Provider: No such host is known. (11001)"))
    saida = json.loads(f.listar_tabelas("cns"))
    assert "não respondeu" in saida["erro"] and "11001" in saida["detalhe_tecnico"]


def test_primeira_chamada_com_conta_recusada_explica(conta_ok):
    f = _ferramentas_com_falha(pyodbc.Error("28000", "Login failed for user 'csagente_leitura'. (18456)"),
                               conta_ok_ja=False)
    saida = json.loads(f.consultar_sql("SELECT Nome FROM Clientes"))
    assert "recusou a conta de acesso" in saida["erro"] and "reconfigurar este perfil" in saida["erro"]


def test_consulta_que_passa_do_tempo_orienta_a_simplificar(conta_ok):
    class _BancoLento(_Banco):
        def responder(self, sql):
            if "CodEmpresa = 7" in sql:
                raise pyodbc.Error("HYT00", "[HYT00] Query timeout expired (0)")
            return super().responder(sql)

    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=lambda: _BancoLento())
    saida = json.loads(f.consultar_sql("SELECT Nome FROM Clientes"))
    assert "tempo limite" in saida["erro"] and "sql_executado" in saida and "detalhe_tecnico" in saida


def test_cnpj_da_licenca_com_banco_fora_do_ar_explica():
    f = _ferramentas_com_falha(pyodbc.Error("08001", "Named Pipes Provider: Could not open a connection (53)"))
    with pytest.raises(RuntimeError, match="banco do ERP não está acessível. O servidor .* não respondeu"):
        f.cnpjs_empresas()


def test_instrucoes_pedem_linha_de_conferencia_e_repasse_da_explicacao():
    texto = servidor.instrucoes(_cfg(), None)
    assert "linha curta de conferência" in texto and "detalhe_tecnico" in texto


def test_instrucoes_mandam_seguir_o_texto_da_pergunta_pronta():
    """Pedido de uma pergunta pronta oferecida numa resposta (ex.: o painel no fim da análise de churn): a IA
    pega o texto dela, em vez de repetir a consulta que já fez (que segue outra regra)."""
    texto = servidor.instrucoes(_cfg(), None)
    assert "pegue o texto dela em perguntas_prontas (com a categoria) e siga-o" in texto


def test_instrucoes_pedem_uma_consulta_de_cada_vez():
    """Consultas pesadas juntas estouram o tempo-limite: a IA é orientada a não chamá-las em paralelo."""
    assert "uma de cada vez, sem chamadas em paralelo" in servidor.instrucoes(_cfg(), None)
