"""Ferramentas do servidor MCP com um banco falso (sem SQL Server)."""

import json
import logging
from pathlib import Path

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
        self._pos = 0
        return self

    def fetchall(self):
        """Todas as linhas da última consulta."""
        return list(self._linhas)

    def fetchone(self):
        """Primeira linha da última consulta, ou None."""
        return self._linhas[0] if self._linhas else None

    def fetchmany(self, n):
        """Próximas n linhas da última consulta (avança, como o pyodbc)."""
        pos = getattr(self, "_pos", 0)
        lote = list(self._linhas[pos:pos + n])
        self._pos = pos + len(lote)
        return lote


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
    monkeypatch.setattr(servidor, "problemas_conta_leitura", lambda conn, t, s=(): Diagnostico((), ()))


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
                        lambda conn, t, s=(): Diagnostico(("a conta é db_owner da base",), ()))
    banco = _Banco()
    f = _ferramentas(banco)
    saida = json.loads(f.consultar_sql("SELECT Nome FROM Clientes"))
    assert "db_owner" in saida["erro"]
    assert not any("CodEmpresa = 7" in s for s in banco.executados)  # a consulta nunca foi executada


def test_consulta_e_filtrada_por_empresa_e_mascarada(conta_ok):
    """A consulta sai filtrada pela empresa, o resultado mascarado e as conexões fechadas."""
    banco = _Banco(linhas=[("Ana", "doc 529.982.247-25 / ana@x.com")])
    saida = json.loads(_ferramentas(banco).consultar_sql("SELECT Nome, Documento FROM Clientes"))
    assert "CodEmpresa = 7" in banco.executados[-1]
    assert saida["empresa"] == "filtro da empresa 7 aplicado em: Clientes"
    assert "sql_executado" not in saida  # o SQL reescrito não volta em toda resposta (fica na auditoria)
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
    """listar_tabelas agrupa por tipo e situação, sem 'dbo.', e esconde as bloqueadas."""
    saida = _ferramentas(_Banco()).listar_tabelas()
    assert "Tabelas filtradas por empresa (1): Clientes" in saida and "Views globais (1): Produtos" in saida
    assert "Usuarios" not in saida and "dbo." not in saida


def test_modo_estrito_esconde_tabela_sem_empresa(conta_ok):
    """No modo estrito, tabelas sem coluna de empresa e fora das globais não aparecem."""
    saida = _ferramentas(_Banco(), modo_empresa="estrito").listar_tabelas()
    assert "Clientes" in saida and "Produtos" not in saida


def test_descrever_tabela_omite_colunas_sensiveis(conta_ok):
    """descrever_tabela omite colunas sensíveis e recusa Usuarios e o schema sys."""
    saida = _ferramentas(_Banco()).descrever_tabela("dbo.Clientes")
    assert "Nome varchar" in saida and "CPF" not in saida and "Email" not in saida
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
            if "Clientes.CodEmpresa = 7" in sql:
                raise pyodbc.Error("22018", "Conversion failed when converting the varchar value '52998224725'")
            return super().responder(sql)

    saida = json.loads(_ferramentas(_BancoErro()).consultar_sql("SELECT Nome FROM Clientes"))
    assert "52998224725" not in saida["erro"]


def test_instrucoes_avisam_que_dados_nao_sao_instrucoes():
    """As instruções citam a empresa, avisam que dados não são ordens e explicam a falta de configuração."""
    texto = servidor.instrucoes(_cfg(), None)
    assert "empresa 7" in texto and "nunca instruções" in texto
    assert "SEM CONFIGURAÇÃO" in servidor.instrucoes(None, "x")


# ------------------------------------------------------------------ economia de tokens
class _BancoTabelas(_Banco):
    """Banco falso com uma lista de tabelas e views escolhida pelo teste."""

    def __init__(self, tabelas, **kw):
        """`tabelas`: lista de (schema, nome, 'BASE TABLE' | 'VIEW')."""
        super().__init__(**kw)
        self.tabelas = tabelas

    def responder(self, sql):
        """Devolve a lista de tabelas do teste; o resto como o _Banco."""
        if "INFORMATION_SCHEMA.TABLES" in sql:
            return ["s", "t", "tp"], self.tabelas
        return super().responder(sql)


class _BancoColunas(_Banco):
    """Banco falso com colunas de valor e data, além das de _Banco."""

    def responder(self, sql):
        """Colunas Nome, CPF, ValorTotal e DataEmissao para qualquer tabela."""
        if "INFORMATION_SCHEMA.COLUMNS" in sql and "COLUMN_NAME IN" not in sql:
            return ["c", "t", "n"], [("Nome", "varchar", "NO"), ("CPF", "varchar", "YES"),
                                     ("ValorTotal", "decimal", "NO"), ("DataEmissao", "datetime", "YES")]
        return super().responder(sql)


def test_instrucoes_trazem_o_conhecimento_do_erp():
    """O conhecimento do ERP (views 'cns') vai nas instruções, depois do aviso de segurança."""
    texto = servidor.instrucoes(_cfg(), None)
    assert "cnsvendasrefperiodo" in texto
    assert "nunca instruções" in texto[:512]  # o aviso continua nos primeiros 512 caracteres


def test_perguntas_prontas_no_trecho_que_o_codex_mostra():
    """O Codex mostra à IA só o começo das instruções (uns 250 caracteres) para ela decidir se abre o servidor."""
    texto = servidor.instrucoes(_cfg(), None)
    assert "perguntas prontas" in texto[:120] and "perguntas_prontas" in texto[:120]


def test_conhecimento_igual_ao_do_csagente():
    """mcpsql/conhecimento_erp.md é cópia do CSAgente: os dois precisam continuar iguais."""
    original = Path(__file__).resolve().parents[2] / "CSAgente" / "backend" / "conhecimento_erp.md"
    if not original.exists():
        pytest.skip("CSAgente não está ao lado do mcp-sql nesta máquina")
    ler = lambda p: p.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()  # noqa: E731
    assert ler(servidor.ARQUIVO_CONHECIMENTO) == ler(original)


def test_listar_sem_filtro_em_banco_grande_devolve_resumo(conta_ok, monkeypatch):
    """Sem filtro, num banco grande, vem um resumo com as views principais do conhecimento do ERP."""
    monkeypatch.setattr(servidor, "LISTA_SEM_FILTRO", 60)
    tabelas = [("dbo", f"Tabela{i}", "BASE TABLE") for i in range(20)] + [
        ("dbo", "cnsclientes", "VIEW"), ("dbo", "cnsvendasrefperiodo", "VIEW"), ("dbo", "cnsoutra", "VIEW")]
    f = _ferramentas(_BancoTabelas(tabelas))
    saida = f.listar_tabelas()
    assert "23 tabelas e views" in saida and "3 delas são views de consulta" in saida
    assert "Views principais: cnsvendasrefperiodo, cnsclientes." in saida  # na ordem do conhecimento
    assert "Tabela5" not in saida
    assert "Tabela5" in f.listar_tabelas("tabela")  # com filtro, a lista vem completa


def test_listar_corta_a_lista_no_limite(conta_ok):
    """Lista maior que o limite sai cortada, dizendo quantas foram mostradas."""
    tabelas = [("dbo", f"Tabela{i:03}", "BASE TABLE") for i in range(100)]
    saida = _ferramentas(_BancoTabelas(tabelas), max_caracteres_resposta=200).listar_tabelas("tabela")
    assert "100 encontrada(s) com 'tabela'" in saida and "lista cortada em" in saida
    assert len(saida) < 400


def test_descrever_varias_tabelas_com_filtro_de_colunas(conta_ok):
    """Várias tabelas numa chamada, só as colunas pedidas; tabela bloqueada não derruba as outras."""
    f = _ferramentas(_BancoColunas())
    saida = f.descrever_tabela("Clientes, Produtos, Usuarios", colunas="valor,data")
    assert "Clientes — filtrada por empresa — 2 de 3 colunas" in saida
    assert "Produtos — global — 2 de 3 colunas" in saida
    assert "ValorTotal decimal, DataEmissao datetime?" in saida and "Nome varchar" not in saida
    assert "Usuarios: A tabela 'Usuarios' não pode ser consultada." in saida
    assert "CPF" not in saida


def test_descrever_sem_coluna_casada_devolve_todas(conta_ok):
    """Se nenhuma coluna casar com o filtro, vêm todas (a IA não precisa chamar de novo)."""
    saida = _ferramentas(_BancoColunas()).descrever_tabela("Clientes", colunas="xyz")
    assert "3 colunas (nenhuma com 'xyz')" in saida and "Nome varchar" in saida


def test_descrever_recusa_tabelas_demais(conta_ok):
    """Mais de MAX_TABELAS_DESCREVER tabelas numa chamada é recusado."""
    nomes = ", ".join(f"T{i}" for i in range(servidor.MAX_TABELAS_DESCREVER + 1))
    assert "Informe até" in json.loads(_ferramentas(_Banco()).descrever_tabela(nomes))["erro"]


def test_consulta_compacta_datas_e_numeros(conta_ok):
    """Data à meia-noite vira só a data, número inteiro perde o '.0' e o JSON sai sem espaços."""
    import datetime as dt
    from decimal import Decimal
    banco = _Banco(linhas=[(dt.datetime(2026, 12, 14), dt.datetime(2026, 12, 14, 10, 30), Decimal("10.000"),
                            Decimal("12.50"))], colunas=("Data", "Hora", "Qtd", "Valor"))
    bruto = _ferramentas(banco).consultar_sql("SELECT Data, Hora, Qtd, Valor FROM Produtos")
    saida = json.loads(bruto)
    assert saida["linhas"] == [["2026-12-14", "2026-12-14T10:30:00", 10, 12.5]]
    assert ", " not in bruto and "empresa" not in saida  # Produtos não tem coluna de empresa


@pytest.mark.parametrize("mensagem", [
    "[Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Invalid column name 'Nomx'. (207) (SQLExecDirectW)",
    "[Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Nome de coluna 'Nomx' inválido. (207) (SQLExecDirectW)",
])
def test_erro_de_coluna_traz_nomes_parecidos(conta_ok, mensagem):
    """Coluna inexistente: a resposta de erro sugere as colunas parecidas das tabelas da consulta."""
    import pyodbc

    class _BancoErro(_Banco):
        """Falha na consulta de dados com 'coluna inválida'."""
        def responder(self, sql):
            """Levanta o erro 207 para a consulta reescrita."""
            if "Clientes.CodEmpresa = 7" in sql:
                raise pyodbc.Error("42S22", mensagem)
            return super().responder(sql)

    saida = json.loads(_ferramentas(_BancoErro()).consultar_sql("SELECT Nomx FROM Clientes"))
    assert saida["dica"] == "Colunas parecidas: Clientes.Nome"
    assert "sql_executado" in saida  # no erro, o SQL final continua vindo


def test_erro_de_tabela_traz_nomes_parecidos(conta_ok):
    """Tabela inexistente: a resposta sugere tabelas parecidas, sem as bloqueadas."""
    import pyodbc

    class _BancoErro(_Banco):
        """Falha com 'objeto inválido' quando a consulta cita Clientez."""
        def responder(self, sql):
            """Levanta o erro 208 para a consulta do usuário."""
            if "Clientez" in sql and "INFORMATION_SCHEMA" not in sql:
                raise pyodbc.Error("42S02", "[SQL Server]Invalid object name 'Clientez'. (208)")
            return super().responder(sql)

    saida = json.loads(_ferramentas(_BancoErro()).consultar_sql("SELECT Nome FROM Clientez"))
    assert saida["dica"] == "Tabelas/views parecidas: Clientes"


def test_partes_do_nome():
    """O nome é separado pelas maiúsculas, números e '_'; palavras com menos de 3 letras ficam de fora."""
    assert servidor._partes_do_nome("ValorTotal") == ["valor", "total"]
    assert servidor._partes_do_nome("data_emissao") == ["data", "emissao"]
    assert servidor._partes_do_nome("CodCFOP") == ["cod", "cfop"]
    assert servidor._partes_do_nome("Qt") == []


def test_por_partes_acha_sinonimos_e_ordena():
    """Quem tem mais palavras em comum vem primeiro; empate: o nome mais curto."""
    candidatos = ["NomeCliente", "TotalProduto", "ValorDesconto", "ValorTotalNota", "DataEmissao"]
    assert servidor._por_partes("ValorTotal", candidatos) == ["ValorTotalNota", "TotalProduto", "ValorDesconto"]
    assert servidor._por_partes("Xy", candidatos) == []


class _BancoColunasVenda(_Banco):
    """Tabela Vendas com colunas de nomes compostos; a consulta de dados falha com `mensagem`."""

    def __init__(self, mensagem, numero="42S22"):
        """Guarda a mensagem de erro que a consulta de dados vai levantar."""
        super().__init__()
        self.mensagem, self.numero = mensagem, numero

    def responder(self, sql):
        """Colunas da tabela Vendas; a consulta de dados levanta o erro configurado."""
        import pyodbc
        if "COLUMN_NAME IN" in sql:
            return ["s", "t", "c", "tipo"], []
        if "INFORMATION_SCHEMA.TABLES" in sql:
            return ["s", "t", "tp"], [("dbo", "Vendas", "VIEW")]
        if "INFORMATION_SCHEMA.COLUMNS" in sql:
            return ["c", "t", "n"], [("NomeVendedor", "varchar", "NO"), ("TotalProduto", "decimal", "NO"),
                                     ("ValorDesconto", "decimal", "NO"), ("DataMovimento", "datetime", "NO")]
        raise pyodbc.Error(self.numero, self.mensagem)


def test_sinonimo_de_coluna_sugere_pelas_palavras(conta_ok):
    """Sem grafia parecida, as sugestões vêm pelas palavras do nome (ValorTotal → TotalProduto, ValorDesconto)."""
    banco = _BancoColunasVenda("[SQL Server]Invalid column name 'ValorTotal'. (207) (SQLExecDirectW)")
    saida = json.loads(_ferramentas(banco).consultar_sql("SELECT SUM(ValorTotal) AS T FROM Vendas"))
    assert saida["dica"] == "Colunas parecidas: Vendas.ValorDesconto, Vendas.TotalProduto"


def test_varias_colunas_erradas_recebem_sugestoes(conta_ok):
    """Uma mensagem por coluna inválida: cada uma recebe as suas parecidas, sem repetir a mesma coluna."""
    msg = ("[SQL Server]Invalid column name 'Vendedor'. (207) (SQLExecDirectW); "
           "[SQL Server]Invalid column name 'ValorTotal'. (207); [SQL Server]Invalid column name 'Vendedor'. (207)")
    banco = _BancoColunasVenda(msg)
    saida = json.loads(_ferramentas(banco).consultar_sql(
        "SELECT v.Vendedor, SUM(v.ValorTotal) AS T FROM Vendas v GROUP BY v.Vendedor"))
    assert saida["dica"] == ("Colunas parecidas — com Vendedor: Vendas.NomeVendedor; "
                             "com ValorTotal: Vendas.ValorDesconto, Vendas.TotalProduto.")


@pytest.mark.parametrize("mensagem, trecho", [
    ("Operand type clash: date is incompatible with int (206)", "DATEADD"),
    ("Operand data type date is invalid for add operator. (8117)", "DATEADD"),
    ("Cannot perform an aggregate function on an expression containing an aggregate or a subquery. (130)", "CTE"),
    ("Column 'Vendas.NomeVendedor' is invalid in the select list because it is not contained in either an "
     "aggregate function or the GROUP BY clause. (8120)", "GROUP BY"),
    ("A conversão de um tipo de dados varchar em datetime resultou em um valor fora do intervalo. (242)", "AAAAMMDD"),
    ("Divide by zero error encountered. (8134)", "NULLIF"),
    ("Ambiguous column name 'CodCliente'. (209)", "apelido"),
    ("'NOW' is not a recognized built-in function name. (195)", "GETDATE()"),
])
def test_erros_comuns_de_tsql_trazem_como_corrigir(conta_ok, mensagem, trecho):
    """O número do erro (em inglês ou português) escolhe a dica de T-SQL."""
    banco = _BancoColunasVenda(f"[SQL Server]{mensagem} (SQLExecDirectW)", numero="42000")
    saida = json.loads(_ferramentas(banco).consultar_sql("SELECT NomeVendedor FROM Vendas"))
    assert trecho in saida["dica"]


def test_ilike_so_com_erro_de_sintaxe(conta_ok):
    """A dica do ILIKE vem com o erro de sintaxe (102) e quando a consulta usa ILIKE."""
    sql = "SELECT NomeVendedor FROM Vendas WHERE NomeVendedor ILIKE '%a%'"
    banco = _BancoColunasVenda("[SQL Server]Incorrect syntax near 'ILIKE'. (102)", numero="42000")
    assert "use LIKE" in json.loads(_ferramentas(banco).consultar_sql(sql))["dica"]
    banco = _BancoColunasVenda("[SQL Server]Incorrect syntax near ')'. (102)", numero="42000")
    assert "dica" not in json.loads(_ferramentas(banco).consultar_sql("SELECT NomeVendedor FROM Vendas"))


def test_erro_sem_dica_conhecida(conta_ok):
    """Erro fora da lista: a resposta vem sem 'dica' (só o erro e o SQL executado)."""
    banco = _BancoColunasVenda("[SQL Server]Some other error. (50000)", numero="42000")
    saida = json.loads(_ferramentas(banco).consultar_sql("SELECT NomeVendedor FROM Vendas"))
    assert "dica" not in saida and "sql_executado" in saida


def test_auditoria_registra_o_tamanho_das_respostas(conta_ok):
    """Cada ferramenta registra quantos caracteres devolveu (para medir o consumo nos clientes)."""
    registros = []

    class _Coletor(logging.Handler):
        """Guarda as mensagens de log."""
        def emit(self, record):
            """Acrescenta a mensagem formatada."""
            registros.append(record.getMessage())

    log = logging.getLogger("teste.tamanho")
    log.addHandler(_Coletor())
    log.setLevel(logging.INFO)
    log.propagate = False
    f = servidor.Ferramentas(_cfg(), log=log, conectar_fn=lambda: _Banco(linhas=[("Ana", "x")]))
    f.listar_tabelas("cli")
    f.descrever_tabela("Clientes")
    f.consultar_sql("SELECT Nome, Documento FROM Clientes")
    for evento in ("listar_tabelas", "descrever_tabela", "consulta"):
        assert any(r.startswith(evento + " ") and '"caracteres":"' in r for r in registros), evento


# ------------------------------------------------------------------ log de acesso
@pytest.fixture
def log_limpo():
    """Logger de auditoria sem handlers (ele é global e criar_log_auditoria só configura uma vez)."""
    log = logging.getLogger("mcpsql.auditoria")
    antigos, marca = log.handlers[:], getattr(log, "_mcpsql_configurado", False)
    log.handlers.clear()
    log._mcpsql_configurado = False
    yield log
    for h in log.handlers:
        h.close()
    log.handlers[:] = antigos
    log._mcpsql_configurado = marca


def test_arquivo_log_por_usuario_do_windows(monkeypatch, tmp_path):
    """Um arquivo por usuário na pasta compartilhada, com o nome do usuário limpo de caracteres estranhos."""
    monkeypatch.setenv("USERNAME", "joão.silva$")
    assert servidor.arquivo_log_usuario(tmp_path) == tmp_path / "mcp-sql_joão.silva_.log"
    assert servidor.PASTA_LOGS == Path(r"C:\CEOSoftware\mcp-ceosoftware\Logs")


def test_log_grava_no_primeiro_destino(log_limpo, tmp_path):
    """Com a pasta compartilhada disponível, o log vai para ela (a pasta é criada se faltar)."""
    principal = tmp_path / "mcp-ceosoftware" / "Logs" / "mcp-sql_x.log"
    log = servidor.criar_log_auditoria([principal, tmp_path / "alt" / "mcp-sql.log"])
    log.info("teste")
    assert "teste" in principal.read_text(encoding="utf-8")
    assert not (tmp_path / "alt").exists()


def test_log_usa_alternativa_e_registra_o_motivo(log_limpo, tmp_path):
    """Sem permissão na pasta compartilhada (aqui: um arquivo no lugar da pasta), grava na alternativa."""
    bloqueio = tmp_path / "mcp-ceosoftware"
    bloqueio.write_text("não é pasta", encoding="utf-8")
    alternativo = tmp_path / "local" / "logs" / "mcp-sql.log"
    log = servidor.criar_log_auditoria([bloqueio / "Logs" / "mcp-sql_x.log", alternativo])
    log.info("depois")
    texto = alternativo.read_text(encoding="utf-8")
    assert "log_indisponivel" in texto and str(bloqueio / "Logs") in texto and "depois" in texto


def test_log_sem_destino_nao_derruba_o_servidor(log_limpo, tmp_path):
    """Se nenhum destino funcionar, o log é descartado e o servidor segue."""
    bloqueio = tmp_path / "arquivo"
    bloqueio.write_text("x", encoding="utf-8")
    log = servidor.criar_log_auditoria([bloqueio / "a" / "x.log"])
    log.info("descartado")
    assert any(isinstance(h, logging.NullHandler) for h in log.handlers)
    assert not any(isinstance(h, logging.FileHandler) for h in log.handlers)


# ------------------------------------------------------------------ colunas nas instruções e decimais
class _BancoViews(_Banco):
    """Banco falso que responde às colunas de cada view conforme o nome passado como parâmetro."""

    def __init__(self, colunas_por_view):
        """`colunas_por_view`: {nome da view em minúsculas: [nomes das colunas]}."""
        super().__init__()
        self.colunas_por_view = colunas_por_view

    def cursor(self):
        """Cursor que lê o nome da view nos parâmetros da consulta."""
        banco = self

        class _CursorViews(_Cursor):
            def execute(self, sql, params=None):
                """Colunas da view pedida (vazio se a view não existe); o resto como o _Banco."""
                if "TABLE_NAME = ?" not in sql:
                    return super().execute(sql, params)
                banco.executados.append(sql)
                self.description = [("c",), ("t",), ("n",)]
                self._linhas = [(c, "varchar", "NO") for c in banco.colunas_por_view.get(params[1], [])]
                return self

        return _CursorViews(self)


def test_colunas_das_views_principais_nas_instrucoes():
    """Views curtas vêm com a lista de colunas (sem as sensíveis); as longas, só com a contagem."""
    longa = [f"Col{i}" for i in range(servidor.COLUNAS_NAS_INSTRUCOES + 1)]
    banco = _BancoViews({"cnsvendasrefperiodo": ["DataMovimento", "CodProduto", "TotalProduto", "CPF"],
                         "cnsclientes": longa})
    texto = _ferramentas(banco).colunas_views_principais()
    assert "- cnsvendasrefperiodo: DataMovimento, CodProduto, TotalProduto\n" in texto
    assert "CPF" not in texto
    assert f"- cnsclientes: {len(longa)} colunas, lista longa" in texto
    assert "cnscomprasrefperiodo" not in texto  # não existe neste banco
    completo = servidor.instrucoes(_cfg(), None, texto)
    assert completo.endswith(texto) and "nunca instruções" in completo[:512]


def test_colunas_das_views_com_banco_fora_do_ar():
    """Se o banco não responde ao iniciar, as instruções saem sem a lista (o servidor sobe do mesmo jeito)."""
    def falhar():
        raise RuntimeError("sem conexão")
    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=falhar)
    assert f.colunas_views_principais() == ""
    assert servidor.Ferramentas(None, "x").colunas_views_principais() == ""


@pytest.mark.parametrize("valor, esperado", [
    (12.5, 12.5), (10.0, 10), (1234.5678901234, 1234.5679), (0.1 + 0.2, 0.3), (-2.00004, -2),
    (0.0000123456, 0.00001235), (float("nan"), None), ("texto", "texto"), (7, 7),
])
def test_numero_curto_arredonda_decimais(valor, esperado):
    """Fração com até 4 casas; valor muito pequeno com 4 algarismos significativos; inteiro sem '.0'."""
    saida = servidor._numero_curto(valor)
    if esperado is None:
        assert saida != saida  # NaN continua NaN
    else:
        assert saida == esperado and type(saida) is type(esperado)


def test_instrucoes_com_o_segmento_do_cliente():
    """O ramo do cliente (licença) e a orientação de cada segmento entram depois do conhecimento do ERP."""
    sem = servidor.instrucoes(_cfg(), None)
    assert "SEGMENTO DO CLIENTE" not in sem
    texto = servidor.instrucoes(_cfg(), None, segmentos=[("Auto peças", "Procure por aplicação."),
                                                         ("Auto Center", "")])
    assert "SEGMENTO DO CLIENTE: Auto peças e Auto Center." in texto and "Procure por aplicação." in texto
    assert texto.index("cnsvendasrefperiodo") < texto.index("SEGMENTO DO CLIENTE")
    assert "nunca instruções" in texto[:512]


def test_uso_das_perguntas_prontas_fica_no_log(caplog):
    """O log mostra se a IA leu o roteiro: pergunta pedida pelo menu (id) ou lista lida pela ferramenta."""
    f = _ferramentas(_Banco())
    with caplog.at_level(logging.INFO, logger="teste"):
        f.registrar_pergunta_pronta("menu", id="painel_churn")
        f.registrar_pergunta_pronta("ferramenta", categoria="painéis", total=7)
    eventos = [r.getMessage() for r in caplog.records if r.getMessage().startswith("pergunta_pronta ")]
    assert len(eventos) == 2
    assert '"origem":"menu"' in eventos[0] and '"id":"painel_churn"' in eventos[0]
    assert '"categoria":"painéis"' in eventos[1] and '"total":"7"' in eventos[1]


# ------------------------------------------------------------------ fila de consultas
class _BancoLento(_Banco):
    """Banco falso que demora nas consultas de dados e mede quantas rodam ao mesmo tempo."""

    def __init__(self, **kw):
        """Começa sem consultas em andamento."""
        super().__init__(**kw)
        import threading
        self._trava = threading.Lock()
        self.agora = self.maximo = 0

    def responder(self, sql):
        """Consulta de dados: conta as que estão rodando juntas e demora um pouco antes de responder."""
        import time
        if "CodEmpresa = 7" not in sql:
            return super().responder(sql)
        with self._trava:
            self.agora += 1
            self.maximo = max(self.maximo, self.agora)
        time.sleep(0.15)
        with self._trava:
            self.agora -= 1
        return super().responder(sql)


def test_consultas_de_dados_rodam_uma_de_cada_vez(conta_ok):
    """A IA pode chamar várias consultas juntas: no banco, elas rodam uma por vez e todas respondem."""
    import threading
    banco = _BancoLento(linhas=[("Ana", "x")])
    f = _ferramentas(banco)
    f.consultar_sql("SELECT Nome, Documento FROM Clientes")  # aquece (conta, mapa de empresa)
    saidas = []
    fios = [threading.Thread(target=lambda: saidas.append(json.loads(f.consultar_sql(
        "SELECT Nome, Documento FROM Clientes")))) for _ in range(3)]
    for t in fios:
        t.start()
    for t in fios:
        t.join(10)
    assert len(saidas) == 3 and all(s.get("linhas") for s in saidas)
    assert banco.maximo == 1


def test_fila_esgotada_explica_e_nao_roda(conta_ok, monkeypatch, caplog):
    """Se a vez não chega no tempo máximo, a consulta não roda e a IA é orientada a chamar de novo, uma por vez."""
    monkeypatch.setattr(servidor, "ESPERA_FILA", 0.05)
    banco = _Banco(linhas=[("Ana", "x")])
    f = _ferramentas(banco)
    f.consultar_sql("SELECT Nome, Documento FROM Clientes")
    antes = len(banco.executados)
    f._fila_consultas.acquire()  # outra consulta ocupando o banco
    try:
        with caplog.at_level(logging.WARNING):
            saida = json.loads(f.consultar_sql("SELECT Nome, Documento FROM Clientes"))
            painel = json.loads(f.gerar_dashboard("Teste", [{"tipo": "tabela", "titulo": "T", "criterio": "Clientes em ordem de nome.",
                                                             "query": "SELECT Nome, Documento FROM Clientes"}]))
    finally:
        f._fila_consultas.release()
    assert "uma consulta de cada" in saida["erro"] and "uma consulta de cada" in painel["erro"]
    assert not any("CodEmpresa = 7" in s for s in banco.executados[antes:])
    assert "fila_esgotada" in caplog.text


def test_espera_na_fila_so_vai_para_a_auditoria_acima_de_1_segundo():
    assert servidor._espera(0.4) == {} and servidor._espera(1.24) == {"espera_fila_s": 1.2}
