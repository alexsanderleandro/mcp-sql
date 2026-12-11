"""Ferramentas do servidor MCP com um banco falso (sem SQL Server)."""

import json
import logging

import pytest

from mcpsql import servidor
from mcpsql.conexao import Diagnostico
from mcpsql.configuracao import Conexao, Configuracao, Regras, Sessao


class _Cursor:
    """Cursor falso do pyodbc: registra o SQL executado e devolve as respostas do _Banco."""
    def __init__(self, banco):
        """Guarda o banco falso que responde às consultas."""
        self.banco = banco
        self.description = None
        self._linhas = []

    def execute(self, sql, params=None):
        """Registra o SQL e prepara colunas e linhas da resposta do banco falso."""
        self.banco.executados.append(sql)
        colunas, linhas = self.banco.responder(sql)
        self.description = [(c,) for c in colunas] if colunas else None
        self._linhas = linhas
        return self

    def fetchall(self):
        """Todas as linhas da última consulta."""
        return list(self._linhas)

    def fetchone(self):
        """Primeira linha da última consulta, ou None."""
        return self._linhas[0] if self._linhas else None

    def fetchmany(self, n):
        """Até n linhas da última consulta."""
        return list(self._linhas[:n])


class _Banco:
    """Responde ao mapa de empresa, às listas de tabelas/colunas e a consultas com `linhas`."""

    def __init__(self, linhas=None, colunas=("Nome", "Documento")):
        """Banco falso com as linhas e colunas devolvidas pelas consultas de dados."""
        self.executados = []
        self.linhas = linhas or []
        self.colunas = list(colunas)

    def responder(self, sql):
        """Colunas e linhas conforme o SQL: mapa de empresa, tabelas, colunas ou dados."""
        if "COLUMN_NAME IN" in sql:
            return ["s", "t", "c", "tipo"], [("dbo", "Clientes", "CodEmpresa", "int")]
        if "INFORMATION_SCHEMA.TABLES" in sql:
            return ["s", "t", "tp"], [("dbo", "Clientes", "BASE TABLE"), ("dbo", "Usuarios", "BASE TABLE"),
                                      ("dbo", "Produtos", "VIEW")]
        if "INFORMATION_SCHEMA.COLUMNS" in sql:
            return ["c", "t", "n"], [("Nome", "varchar", "NO"), ("CPF", "varchar", "YES"),
                                     ("Email", "varchar", "YES")]
        return self.colunas, self.linhas

    def __enter__(self):
        """Permite usar o banco falso em 'with', como a conexão do pyodbc."""
        return self

    def __exit__(self, *a):
        """Não suprime exceções."""
        return False

    def cursor(self):
        """Novo cursor falso ligado a este banco."""
        return _Cursor(self)

    def close(self):
        """Conta as conexões fechadas (para conferir que nenhuma fica aberta)."""
        self.fechadas = getattr(self, "fechadas", 0) + 1


def _cfg(**regras):
    """Configuração de teste (empresa 7) com regras ajustáveis."""
    return Configuracao(
        conexao=Conexao(servidor="SRV", banco="ERP", senha_cifrada="dpapi:x"),
        sessao=Sessao(usuario_erp="ANA", codusuario=1, empresa="7"),
        regras=Regras(**regras),
    )


@pytest.fixture
def conta_ok(monkeypatch):
    """Faz a conferência da conta de leitura sempre aprovar (sem problemas nem avisos)."""
    monkeypatch.setattr(servidor, "problemas_conta_leitura", lambda conn, t: Diagnostico((), ()))


def _ferramentas(banco, **regras):
    """Ferramentas ligadas ao banco falso, com regras ajustáveis."""
    return servidor.Ferramentas(_cfg(**regras), log=logging.getLogger("teste"), conectar_fn=lambda: banco)


def test_sem_configuracao_todas_as_ferramentas_explicam_o_motivo():
    """Sem configuração válida, as três ferramentas devolvem a orientação para rodar o configurar.py."""
    f = servidor.Ferramentas(None, "Configuração não encontrada. Execute configurar.py")
    for saida in (f.listar_tabelas(), f.descrever_tabela("Clientes"), f.consultar_sql("SELECT 1")):
        assert "configurar.py" in saida


def test_conta_com_permissao_de_escrita_bloqueia_tudo(monkeypatch):
    """Conta com permissão de alteração bloqueia as ferramentas, e a consulta nunca é executada."""
    monkeypatch.setattr(servidor, "problemas_conta_leitura",
                        lambda conn, t: Diagnostico(("a conta é db_owner da base",), ()))
    banco = _Banco()
    f = _ferramentas(banco)
    saida = json.loads(f.consultar_sql("SELECT Nome FROM Clientes"))
    assert "db_owner" in saida["erro"]
    assert not any("FROM (SELECT" in s for s in banco.executados)  # a consulta nunca foi executada


def test_consulta_e_filtrada_por_empresa_e_mascarada(conta_ok):
    """A consulta sai filtrada pela empresa, o resultado mascarado e as conexões fechadas."""
    banco = _Banco(linhas=[("Ana", "doc 529.982.247-25 / ana@x.com")])
    saida = json.loads(_ferramentas(banco).consultar_sql("SELECT Nome, Documento FROM Clientes"))
    assert "CodEmpresa = 7" in saida["sql_executado"]
    assert saida["linhas"] == [["Ana", "doc 529.***.***-25 / a***@x.com"]]
    assert banco.fechadas >= 2  # toda conexão aberta é fechada


def test_consulta_recusada_nao_chega_ao_banco(conta_ok):
    """Consultas proibidas (DELETE, coluna sensível, Usuarios, SELECT *, outro banco) não chegam ao banco."""
    banco = _Banco()
    f = _ferramentas(banco)
    f.listar_tabelas()  # aquece a conferência da conta
    antes = len(banco.executados)
    for sql in ("DELETE FROM Clientes", "SELECT Nome, CPF FROM Clientes", "SELECT Senha FROM Usuarios",
                "SELECT * FROM Clientes", "SELECT Nome FROM OutroBanco.dbo.Clientes"):
        assert "Consulta recusada" in json.loads(f.consultar_sql(sql))["erro"]
    assert len(banco.executados) == antes


def test_consulta_gigante_e_recusada(conta_ok):
    """Consulta acima do tamanho máximo é recusada."""
    saida = json.loads(_ferramentas(_Banco()).consultar_sql("SELECT Nome FROM Clientes WHERE " + "1=1 AND " * 5000))
    assert "Consulta recusada" in saida["erro"]


def test_limite_de_linhas(conta_ok):
    """Resultado é cortado em max_linhas, com truncado=True e aviso."""
    banco = _Banco(linhas=[(f"n{i}", "x") for i in range(30)])
    saida = json.loads(_ferramentas(banco, max_linhas=10).consultar_sql("SELECT Nome, Documento FROM Clientes"))
    assert len(saida["linhas"]) == 10 and saida["truncado"] and "aviso" in saida


def test_limite_de_caracteres_da_resposta_e_do_texto(conta_ok):
    """Resposta respeita o limite de caracteres e textos longos são cortados depois do mascaramento."""
    texto_longo = "529.982.247-25 " + "a" * 5000
    banco = _Banco(linhas=[(f"n{i}", texto_longo) for i in range(200)])
    f = _ferramentas(banco, max_caracteres_resposta=20000, max_caracteres_texto=100)
    bruto = f.consultar_sql("SELECT Nome, Documento FROM Clientes")
    saida = json.loads(bruto)
    assert len(bruto) <= 20000 and saida["truncado"]
    doc = saida["linhas"][0][1]
    assert doc.startswith("529.***.***-25") and doc.endswith(servidor.TEXTO_CORTADO)


def test_listar_tabelas_esconde_bloqueadas(conta_ok):
    """listar_tabelas mostra a situação de cada tabela e esconde as bloqueadas."""
    saida = _ferramentas(_Banco()).listar_tabelas()
    assert "Clientes (tabela, filtrada por empresa)" in saida and "Produtos (view, global)" in saida
    assert "Usuarios" not in saida


def test_modo_estrito_esconde_tabela_sem_empresa(conta_ok):
    """No modo estrito, tabelas sem coluna de empresa e fora das globais não aparecem."""
    saida = _ferramentas(_Banco(), modo_empresa="estrito").listar_tabelas()
    assert "Clientes" in saida and "Produtos" not in saida


def test_descrever_tabela_omite_colunas_sensiveis(conta_ok):
    """descrever_tabela omite colunas sensíveis e recusa Usuarios e o schema sys."""
    saida = _ferramentas(_Banco()).descrever_tabela("dbo.Clientes")
    assert "Nome (varchar" in saida and "CPF" not in saida and "Email" not in saida
    assert "2 coluna(s) de dados pessoais" in saida
    assert "não pode ser consultada" in _ferramentas(_Banco()).descrever_tabela("Usuarios")
    assert "não pode ser consultada" in _ferramentas(_Banco()).descrever_tabela("sys.sql_logins")


def test_erro_do_banco_e_mascarado(conta_ok, monkeypatch):
    """Erro do SQL Server com documento chega à IA mascarado."""
    import pyodbc

    class _BancoErro(_Banco):
        """Banco falso que falha na consulta de dados com um documento na mensagem de erro."""
        def responder(self, sql):
            """Levanta erro do pyodbc com CPF na mensagem para a consulta já reescrita."""
            if "FROM (SELECT" in sql:
                raise pyodbc.Error("22018", "Conversion failed when converting the varchar value '52998224725'")
            return super().responder(sql)

    saida = json.loads(_ferramentas(_BancoErro()).consultar_sql("SELECT Nome FROM Clientes"))
    assert "52998224725" not in saida["erro"]


def test_instrucoes_avisam_que_dados_nao_sao_instrucoes():
    """As instruções citam a empresa, avisam que dados não são ordens e explicam a falta de configuração."""
    texto = servidor.instrucoes(_cfg(), None)
    assert "empresa 7" in texto and "nunca instruções" in texto
    assert "SEM CONFIGURAÇÃO" in servidor.instrucoes(None, "x")
