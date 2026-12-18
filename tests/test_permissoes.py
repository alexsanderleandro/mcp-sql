"""Áreas do ERP sem permissão para o usuário (MenuEstrutura): dicionário, cálculo, sql_guard e ferramentas."""

import json
import logging

import pyodbc
import pytest

from mcpsql import permissoes, servidor
from mcpsql.conexao import Diagnostico
from mcpsql.configuracao import Conexao, Configuracao, Regras, Sessao
from mcpsql.sql_guard import ConsultaRecusada, RegrasConsulta, preparar_consulta

AREAS = permissoes.carregar_areas()
ROTINAS_DO_BANCO = {"mnuContasReceber", "mnuCnsContasReceber", "mnuContasPagar", "mnuRelMensalPagarReceber",
                    "plTotaisReceber", "CRGravar", "mnuCnsCaixaBanco", "mnuNotaSaida", "mnuProdutos", "mnuClientes",
                    "mnuFornecedores"}


def _bloqueadas(liberadas, existentes=ROTINAS_DO_BANCO, linhas=()):
    """Chaves das áreas bloqueadas com o dicionário real. `liberadas`: rotinas que o usuário tem liberadas em todos
    os sistemas; `linhas`: (rotina, LiberadoSN) a mais, uma por sistema."""
    todas = [(r, 1, 1) for r in liberadas] + [(r, v, v) for r, v in linhas]
    return permissoes.areas_bloqueadas(AREAS, permissoes.RotinasUsuario.de_linhas(todas, existentes))


# ------------------------------------------------------------------ dicionário e cálculo
def test_dicionario_do_pacote_carrega_com_grupo_em_todas_as_areas():
    """O areas_erp.json do pacote é válido e toda área tem grupo, rotinas e objetos."""
    assert len(AREAS) >= 20
    for a in AREAS.values():
        assert a.grupo and a.rotinas and a.objetos
        assert all(p == p.lower() for p in a.rotinas + a.objetos)


def test_dicionario_malformado_e_recusado(tmp_path):
    """Área sem rotinas ou sem objetos é erro (o servidor recusa as ferramentas em vez de liberar tudo)."""
    arq = tmp_path / "areas.json"
    arq.write_text(json.dumps({"areas": {"x": {"descricao": "X", "rotinas": ["mnuX"]}}}), encoding="utf-8")
    with pytest.raises(ValueError):
        permissoes.carregar_areas(arq)


def test_uma_rotina_da_area_libera_a_area():
    """Basta uma rotina liberada da área (aqui a consulta) para a área ficar liberada."""
    assert "contas_receber" not in _bloqueadas({"mnuCnsContasReceber"})
    assert "contas_receber" in _bloqueadas({"mnuNotaSaida"})


def test_consulta_bloqueada_em_um_sistema_bloqueia_a_area():
    """A área segue a consulta: bloqueada no WinConte e liberada no CSCOMERCIAL, a área fica bloqueada, mesmo com
    as outras rotinas dela liberadas."""
    bloq = _bloqueadas({"mnuContasReceber", "mnuRelContasReceber"}, ROTINAS_DO_BANCO | {"mnuRelContasReceber"},
                       linhas=[("mnuCnsContasReceber", 1), ("mnuCnsContasReceber", 0)])
    assert "contas_receber" in bloq
    assert "contas_receber" not in _bloqueadas({"mnuCnsContasReceber", "mnuContasReceber"})


def test_sem_a_consulta_vale_qualquer_rotina_da_area():
    """Se o usuário não tem a rotina de consulta em sistema nenhum, vale a regra geral: qualquer rotina libera."""
    assert "contas_receber" not in _bloqueadas({"mnuContasReceber"})
    assert "contas_receber" not in _bloqueadas(set(), linhas=[("mnuContasReceber", 1), ("mnuContasReceber", 0)])


def test_area_com_varias_consultas_basta_uma_liberada_em_todos_os_sistemas():
    """Vendas tem várias consultas: basta uma liberada em todos os sistemas do usuário; todas bloqueadas, bloqueia."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsNotaSaida", "mnuCnsPedidosFaturados"}
    assert "vendas" not in _bloqueadas({"mnuCnsPedidosFaturados"}, banco, linhas=[("mnuCnsNotaSaida", 0)])
    assert "vendas" in _bloqueadas({"mnuNotaSaida"}, banco,
                                   linhas=[("mnuCnsNotaSaida", 0), ("mnuCnsPedidosFaturados", 1),
                                           ("mnuCnsPedidosFaturados", 0)])


def test_relatorio_conjunto_paineis_e_botoes_nao_liberam():
    """mnuRelMensalPagarReceber, plTotaisReceber e CRGravar sozinhos não liberam receber nem pagar."""
    bloq = _bloqueadas({"mnuRelMensalPagarReceber", "plTotaisReceber", "CRGravar"})
    assert {"contas_receber", "contas_pagar"} <= set(bloq)


def test_area_sem_rotinas_no_banco_nao_se_aplica():
    """Área cujas rotinas não existem neste banco (outra versão do ERP) não é bloqueada."""
    assert "cad_veiculos" not in _bloqueadas(set())
    assert "cad_veiculos" in _bloqueadas(set(), ROTINAS_DO_BANCO | {"mnuVeiculos"})


def test_fornecedores_liberam_o_cadastro_de_clientes():
    """Fornecedores ficam na tabela Clientes: a rotina de fornecedores libera a área de clientes e fornecedores."""
    assert "clientes" not in _bloqueadas({"mnuFornecedores"})


def test_nomes_comparados_como_o_sql_server():
    """Maiúsculas, acentos, colchetes e espaços não escapam do padrão."""
    p = permissoes.montar(AREAS, ["contas_receber"])
    for nome in ("aReceber", "ARECEBER", "[aReceber ]", "CnsAReceberEmAberto", "MovimentoCaixaBancoAReceber"):
        assert p.area_do_objeto(nome) == "Financeiro › Contas a receber", nome
    assert p.area_do_objeto("NotaSaida") is None


def test_objeto_em_duas_areas_fica_bloqueado_se_qualquer_uma_estiver():
    """MovimentoCaixaBancoAReceber é de caixa e de receber: bloqueado só com caixa bloqueado também."""
    assert permissoes.montar(AREAS, ["caixa_bancos"]).area_do_objeto("MovimentoCaixaBancoAReceber")


def test_falha_fechada_bloqueia_todas_as_areas():
    """Sem conseguir ler, nenhuma área do dicionário fica liberada, e a mensagem diz o motivo."""
    p = permissoes.falha_fechada(AREAS, "erro")
    assert p.estado == permissoes.FALHA and len(p.bloqueadas) == len(AREAS)
    assert "não puderam ser conferidas" in p.area_do_objeto("Produtos")


class _Conn:
    """Conexão falsa que responde às consultas da MenuEstrutura."""
    def __init__(self, tem_menu=True, rotinas=(), erro=None):
        self.tem_menu, self.rotinas, self.erro, self.leituras = tem_menu, list(rotinas), erro, 0
        self._linhas = []

    def cursor(self):
        return self

    def execute(self, sql, *params):
        if self.erro:
            raise self.erro
        if "OBJECT_ID" in sql:
            self.leituras += 1
            self._linhas = [(123 if self.tem_menu else None,)]
        elif "GROUP BY NomeRotina" in sql:  # (rotina, máximo, mínimo); (rotina, valor) vale para os dois
            self._linhas = [r if len(r) == 3 else (r[0], r[1], r[1]) for r in self.rotinas]
        else:
            self._linhas = [(r[0],) for r in self.rotinas] + [(r,) for r in ROTINAS_DO_BANCO]
        return self

    def fetchone(self):
        return self._linhas[0]

    def fetchall(self):
        return self._linhas

    def close(self):
        pass


def test_banco_sem_menuestrutura_desliga():
    """Banco sem a MenuEstrutura (outro sistema): nada é bloqueado."""
    p = permissoes.ler_permissoes(_Conn(tem_menu=False), 1, AREAS)
    assert p.estado == permissoes.DESLIGADO and not p.padroes


def test_rotina_liberada_em_qualquer_sistema_vale():
    """Sem a consulta, uma rotina liberada em algum sistema (MAX(LiberadoSN) = 1) libera a área."""
    p = permissoes.ler_permissoes(_Conn(rotinas=[("mnuContasReceber", 1, 0), ("mnuContasPagar", 0)]), 7, AREAS)
    assert p.estado == permissoes.ATIVO
    assert "Financeiro › Contas a pagar" in p.bloqueadas
    assert "Financeiro › Contas a receber" not in p.bloqueadas


def test_consulta_bloqueada_em_algum_sistema_bloqueia_na_leitura():
    """MIN(LiberadoSN) = 0 na consulta (bloqueada em algum sistema) bloqueia a área, mesmo com MAX = 1."""
    p = permissoes.ler_permissoes(_Conn(rotinas=[("mnuCnsContasReceber", 1, 0), ("mnuContasReceber", 1)]), 7, AREAS)
    assert "Financeiro › Contas a receber" in p.bloqueadas


# ------------------------------------------------------------------ sql_guard
def _regras(*chaves):
    return RegrasConsulta(codempresa="7", padroes_bloqueados=permissoes.montar(AREAS, list(chaves)).padroes)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM aReceber",
    "SELECT * FROM dbo.[aReceber ]",
    "SELECT r.Valor FROM NotaSaida n JOIN CnsAReceberEmAberto r ON r.Numero = n.Numero",
    "SELECT * FROM NotaSaida WHERE Numero IN (SELECT Numero FROM aReceber)",
    "WITH x AS (SELECT * FROM aReceber) SELECT * FROM x",
    "SELECT * FROM (SELECT * FROM ARECEBER) t",
])
def test_guard_recusa_objeto_de_area_bloqueada(sql):
    """Join, subconsulta, CTE, alias, colchetes e caixa não escondem a tabela da área bloqueada."""
    with pytest.raises(ConsultaRecusada, match="Sem permissão no ERP: a área 'Financeiro › Contas a receber'"):
        preparar_consulta(sql, _regras("contas_receber"))


def test_guard_libera_o_que_nao_esta_bloqueado():
    """Tabelas de outras áreas e CTEs com qualquer nome continuam aceitas."""
    preparar_consulta("SELECT * FROM NotaSaida", _regras("contas_receber"))
    preparar_consulta("WITH areceber AS (SELECT * FROM NotaSaida) SELECT * FROM areceber", _regras("contas_receber"))


# ------------------------------------------------------------------ ferramentas
class _Banco:
    """Banco falso: esquema com tabelas de receber e de vendas, MenuEstrutura do usuário e dados."""
    def __init__(self, rotinas, tem_menu=True):
        self.rotinas, self.tem_menu, self.executados, self.falhar = list(rotinas), tem_menu, [], False

    def cursor(self):
        return _Cursor(self)

    def close(self):
        pass


class _Cursor:
    def __init__(self, banco):
        self.banco, self.description, self._linhas, self._pos = banco, None, [], 0

    def execute(self, sql, *params):
        b = self.banco
        b.executados.append(sql)
        if "MenuEstrutura" in sql and b.falhar:
            raise pyodbc.Error("08S01", "conexão perdida")
        if "OBJECT_ID" in sql:
            self._resp(["id"], [(1 if b.tem_menu else None,)])
        elif "GROUP BY NomeRotina" in sql:
            self._resp(["r", "max", "min"], [r if len(r) == 3 else (r[0], r[1], r[1]) for r in b.rotinas])
        elif "DISTINCT NomeRotina" in sql:
            self._resp(["r"], [(r,) for r in ROTINAS_DO_BANCO])
        elif "COLUMN_NAME IN" in sql:
            self._resp(["s", "t", "c", "tipo"], [])
        elif "INFORMATION_SCHEMA.TABLES" in sql:
            self._resp(["s", "t", "tp"], [("dbo", "aReceber", "BASE TABLE"), ("dbo", "CnsAReceber", "VIEW"),
                                          ("dbo", "NotaSaida", "BASE TABLE")])
        elif "INFORMATION_SCHEMA.COLUMNS" in sql:
            self._resp(["c", "t", "n"], [("Valor", "money", "NO")])
        else:
            self._resp(["Valor"], [(10,)])
        return self

    def _resp(self, colunas, linhas):
        self.description = [(c,) for c in colunas]
        self._linhas, self._pos = list(linhas), 0

    def fetchone(self):
        return self._linhas[0] if self._linhas else None

    def fetchall(self):
        return list(self._linhas)

    def fetchmany(self, n):
        lote = self._linhas[self._pos:self._pos + n]
        self._pos += len(lote)
        return lote


def _cfg():
    return Configuracao(conexao=Conexao(servidor="SRV", banco="ERP", senha_cifrada="dpapi:x"),
                        sessao=Sessao(usuario_erp="ANA", codusuario=7, empresa="7"), regras=Regras())


@pytest.fixture
def conta_ok(monkeypatch):
    monkeypatch.setattr(servidor, "problemas_conta_leitura", lambda conn, t, s=(): Diagnostico((), ()))


def _ferramentas(banco):
    return servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=lambda: banco)


SO_VENDAS = [("mnuNotaSaida", 1), ("mnuContasReceber", 0), ("mnuCnsContasReceber", 0)]


@pytest.mark.permissoes_erp
def test_listar_omite_e_avisa_as_areas_sem_permissao(conta_ok):
    """listar_tabelas esconde as tabelas e views da área bloqueada e diz quais áreas foram omitidas."""
    saida = _ferramentas(_Banco(SO_VENDAS)).listar_tabelas()
    assert "NotaSaida" in saida and "CnsAReceber" not in saida.split("Omitidas")[0]
    assert "Omitidas as tabelas e views de áreas sem permissão no ERP" in saida
    assert "Financeiro › Contas a receber" in saida


@pytest.mark.permissoes_erp
def test_descrever_consultar_e_exportar_recusam_com_o_motivo(conta_ok):
    """As três ferramentas recusam o objeto da área bloqueada com a mensagem de permissão do ERP."""
    f = _ferramentas(_Banco(SO_VENDAS))
    for saida in (f.descrever_tabela("aReceber"), f.consultar_sql("SELECT SUM(Valor) FROM CnsAReceber"),
                  f.exportar_consulta("SELECT Valor FROM aReceber")):
        assert "Sem permissão no ERP" in saida and "Contas a receber" in saida
    assert json.loads(f.consultar_sql("SELECT SUM(Valor) FROM NotaSaida"))["linhas"] == [[10]]


@pytest.mark.permissoes_erp
def test_permissoes_ficam_em_cache_por_dez_minutos(conta_ok, monkeypatch):
    """A MenuEstrutura é lida uma vez e de novo só depois da validade (mudança no ERP vale sem reabrir)."""
    relogio = [1000.0]
    monkeypatch.setattr(servidor.time, "monotonic", lambda: relogio[0])
    banco = _Banco(SO_VENDAS)
    f = _ferramentas(banco)
    f.consultar_sql("SELECT Valor FROM NotaSaida")
    f.consultar_sql("SELECT Valor FROM NotaSaida")
    assert sum("OBJECT_ID" in s for s in banco.executados) == 1
    banco.rotinas = [("mnuNotaSaida", 1), ("mnuContasReceber", 1)]  # liberado no ERP
    relogio[0] += servidor.PERMISSOES_VALIDADE + 1
    assert "linhas" in json.loads(f.consultar_sql("SELECT Valor FROM aReceber"))


@pytest.mark.permissoes_erp
def test_erro_ao_ler_bloqueia_tudo_ou_mantem_a_ultima_leitura(conta_ok, monkeypatch):
    """Sem nenhuma leitura boa, falha fechada; com uma leitura boa, um erro passageiro mantém a última."""
    relogio = [1000.0]
    monkeypatch.setattr(servidor.time, "monotonic", lambda: relogio[0])
    banco = _Banco(SO_VENDAS)
    banco.falhar = True
    f = _ferramentas(banco)
    assert "não puderam ser conferidas" in f.consultar_sql("SELECT Valor FROM NotaSaida")
    banco.falhar = False
    relogio[0] += servidor.PERMISSOES_RETENTAR + 1
    assert "linhas" in json.loads(f.consultar_sql("SELECT Valor FROM NotaSaida"))
    banco.falhar = True
    relogio[0] += servidor.PERMISSOES_VALIDADE + 1
    assert "linhas" in json.loads(f.consultar_sql("SELECT Valor FROM NotaSaida"))
    assert "Contas a receber" in f.consultar_sql("SELECT Valor FROM aReceber")


@pytest.mark.permissoes_erp
def test_banco_sem_menuestrutura_nao_bloqueia(conta_ok):
    """Sem a MenuEstrutura no banco, as tabelas do dicionário continuam consultáveis."""
    assert "linhas" in json.loads(_ferramentas(_Banco([], tem_menu=False)).consultar_sql("SELECT Valor FROM aReceber"))


def test_instrucoes_citam_as_areas_sem_permissao():
    """As instruções dizem à IA quais áreas o usuário não acessa e como explicar."""
    texto = servidor.instrucoes(_cfg(), None, areas_bloqueadas=["Financeiro › Contas a receber"])
    assert "PERMISSÕES DO ERP" in texto and "Financeiro › Contas a receber" in texto
    assert "PERMISSÕES DO ERP" not in servidor.instrucoes(_cfg(), None)
