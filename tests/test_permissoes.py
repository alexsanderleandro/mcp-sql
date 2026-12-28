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
    os sistemas; `linhas`: (rotina, LiberadoSN) a mais, dos ERPs principais, ou (rotina, NomeSistema, LiberadoSN)."""
    todas = [(r, "WinConte", 1, 1) for r in liberadas]
    todas += [(x[0], x[1] if len(x) == 3 else "WinConte", x[-1], x[-1]) for x in linhas]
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
    assert "contas_receber" in _bloqueadas({"mnuNotaSaida"}, linhas=[("mnuCnsContasReceber", 0), ("mnuContasReceber", 0)])


def test_consulta_bloqueada_em_um_sistema_bloqueia_a_area():
    """A área segue a consulta: bloqueada no WinConte e liberada no CSCOMERCIAL, a área fica bloqueada, mesmo com
    as outras rotinas dela liberadas."""
    bloq = _bloqueadas({"mnuContasReceber", "mnuRelContasReceber"}, ROTINAS_DO_BANCO | {"mnuRelContasReceber"},
                       linhas=[("mnuCnsContasReceber", 1), ("mnuCnsContasReceber", 0)])
    assert "contas_receber" in bloq
    assert "contas_receber" not in _bloqueadas({"mnuCnsContasReceber", "mnuContasReceber"})


def test_sistema_antigo_nao_bloqueia_o_que_o_erp_em_uso_libera():
    """Caso do cliente: a consulta liberada no WinConte e bloqueada na CSFinanc, que ele não usa. Quem decide é o
    WinConte (ou o Gestão); o bloqueio neles continua valendo, mesmo com a CSFinanc liberada."""
    for principal in ("WinConte", "CSCOMERCIAL", "CSComercial"):
        assert "contas_receber" not in _bloqueadas(set(), linhas=[("mnuCnsContasReceber", principal, 1),
                                                                  ("mnuCnsContasReceber", "CSFinanc", 0)])
        assert "contas_receber" in _bloqueadas(set(), linhas=[("mnuCnsContasReceber", principal, 0),
                                                              ("mnuCnsContasReceber", "CSFinanc", 1)])


def test_bloqueio_em_um_dos_dois_erps_principais_bloqueia():
    """WinConte liberado e Gestão bloqueado (ou o contrário): continua bloqueada."""
    for a, b in ((1, 0), (0, 1)):
        assert "contas_receber" in _bloqueadas(set(), linhas=[("mnuCnsContasReceber", "WinConte", a),
                                                              ("mnuCnsContasReceber", "CSCOMERCIAL", b)])


def test_rotina_que_so_existe_em_outro_sistema_segue_esse_sistema():
    """Sem a rotina no WinConte nem no Gestão, os outros sistemas decidem, e qualquer um deles bloqueia."""
    assert "contas_receber" in _bloqueadas({"mnuNotaSaida"}, linhas=[("mnuCnsContasReceber", "CSFinanc", 0)])
    assert "contas_receber" not in _bloqueadas({"mnuNotaSaida"}, linhas=[("mnuCnsContasReceber", "CSFinanc", 1)])
    assert "contas_receber" in _bloqueadas(set(), linhas=[("mnuCnsContasReceber", "CSFinanc", 1),
                                                          ("mnuCnsContasReceber", "CSPedido", 0)])


def _motivos(linhas, existentes=ROTINAS_DO_BANCO):
    """Nome da área bloqueada → motivo, com linhas (rotina, NomeSistema, LiberadoSN)."""
    rotinas = permissoes.RotinasUsuario.de_linhas([(r, s, v, v) for r, s, v in linhas], existentes)
    return dict(permissoes.montar(AREAS, permissoes.areas_bloqueadas(AREAS, rotinas), rotinas=rotinas).motivos)


def test_motivo_diz_a_rotina_e_o_sistema():
    """O motivo cita a consulta que decide e só os sistemas que contam."""
    m = _motivos([("mnuCnsContasReceber", "WinConte", 0), ("mnuCnsContasReceber", "CSCOMERCIAL", 0),
                  ("mnuCnsContasReceber", "CSFinanc", 0), ("mnuContasReceber", "WinConte", 0),
                  ("mnuCnsCaixaBanco", "CSCOMERCIAL", 0), ("mnuCnsCaixaBanco", "WinConte", 1)])
    assert m["Financeiro › Contas a receber"] == "mnuCnsContasReceber bloqueada em CSCOMERCIAL e WinConte"
    assert m["Financeiro › Caixa e bancos"] == "mnuCnsCaixaBanco bloqueada em CSCOMERCIAL"


def test_motivo_com_varias_rotinas_diz_que_uma_basta():
    """Área sem consulta ou com várias: lista até MAX_ROTINAS_MOTIVO rotinas."""
    nomes = [f"mnuCReceber{i}" for i in range(6)]
    m = _motivos([(n, "WinConte", 0) for n in nomes], ROTINAS_DO_BANCO | set(nomes))["Financeiro › Contas a receber"]
    assert m.startswith("liberar uma destas basta: mnuCReceber0 bloqueada em WinConte; ") and m.endswith("; e mais 2")


def test_motivo_de_usuario_sem_menu():
    assert set(_motivos([]).values()) == {"o usuário não tem nenhuma rotina no menu do ERP"}


def test_sem_a_consulta_vale_qualquer_rotina_da_area():
    """Se o usuário não tem a rotina de consulta em sistema nenhum, vale a regra geral: qualquer rotina libera."""
    assert "contas_receber" not in _bloqueadas({"mnuContasReceber"})
    assert "contas_receber" not in _bloqueadas(set(), linhas=[("mnuContasReceber", 1), ("mnuContasReceber", 0)])


def test_area_com_varias_consultas_basta_uma_liberada_em_todos_os_sistemas():
    """Orçamentos tem duas consultas: basta uma liberada em todos os sistemas do usuário; as duas bloqueadas em
    algum sistema, bloqueia."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsOrcamentos", "mnuCnsOrcamentosEncomenda"}
    assert "orcamentos" not in _bloqueadas({"mnuCnsOrcamentosEncomenda"}, banco, linhas=[("mnuCnsOrcamentos", 0)])
    assert "orcamentos" in _bloqueadas(set(), banco,
                                       linhas=[("mnuCnsOrcamentos", 1), ("mnuCnsOrcamentos", 0),
                                               ("mnuCnsOrcamentosEncomenda", 1), ("mnuCnsOrcamentosEncomenda", 0)])


def test_notas_de_saida_bloqueadas_com_pedidos_orcamentos_e_vendas_liberados():
    """Caso do banco LOCAL: a consulta de notas de saída bloqueada no WinConte fecha só as notas de saída; pedidos,
    orçamentos e vendas seguem as suas próprias consultas. A view de vendas (CnsVendasRefPeriodo) segue vendas."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsNotaSaida", "mnuCNSNotaSaidaDadosExportacao", "mnuCnsNotasFiscais",
                                "mnuCnsOrcamentos", "mnuCnsPedidosFaturados", "mnuCnsMediaVendas"}
    bloq = _bloqueadas({"mnuCnsNotasFiscais", "mnuCnsOrcamentos", "mnuCnsPedidosFaturados", "mnuCnsMediaVendas"},
                       banco, linhas=[("mnuCnsNotaSaida", 1), ("mnuCnsNotaSaida", 0),
                                      ("mnuCNSNotaSaidaDadosExportacao", 1), ("mnuCNSNotaSaidaDadosExportacao", 0)])
    assert "notas_saida" in bloq
    assert not {"pedidos_venda", "orcamentos", "vendas"} & set(bloq)
    p = permissoes.montar(AREAS, bloq)
    assert p.area_do_objeto("CnsNotaSaidaAutorizadasDesconsiderandoOfflines") == "Comercial › Notas de saída"
    assert p.area_do_objeto("CnsVendasRefPeriodo") is None
    assert p.area_do_objeto("CnsPedidos") is None


def test_consulta_que_nao_decide_nao_libera_a_area():
    """mnuCnsNotasFiscais e as consultas secundárias de notas (mnuCNSNotaSaidaDadosExportacao,
    mnuCNSNotaEntradaImportacaoPisCofins) ficam na área mas não decidem: liberadas, não salvam a consulta principal
    bloqueada."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsNotaSaida", "mnuCnsNotasFiscais", "mnuCNSNotaSaidaDadosExportacao",
                                "mnuCnsNotaEntrada", "mnuCNSNotaEntradaImportacaoPisCofins"}
    assert "notas_saida" in _bloqueadas({"mnuCnsNotasFiscais", "mnuCNSNotaSaidaDadosExportacao"}, banco,
                                        linhas=[("mnuCnsNotaSaida", 0)])
    assert "notas_entrada" in _bloqueadas({"mnuCNSNotaEntradaImportacaoPisCofins"}, banco,
                                          linhas=[("mnuCnsNotaEntrada", 1), ("mnuCnsNotaEntrada", 0)])
    # sem nenhuma consulta que decide, vale a regra geral, e a rotina conta como qualquer outra
    assert "notas_saida" not in _bloqueadas({"mnuCnsNotasFiscais"}, banco)


def test_areas_divididas_seguem_a_propria_consulta():
    """Compras, estoque e transportadores: cada parte segue a sua consulta."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsNotaEntrada", "mnuCnsCompras", "mnuCnsProdutosEstoque",
                                "mnuCnsProdutosMovimento", "mnuCnsProdutosLotes", "mnuCnsTransportadores",
                                "mnuCnsMotoristaAjudante"}
    bloq = set(_bloqueadas({"mnuCnsCompras", "mnuCnsProdutosEstoque", "mnuCnsTransportadores"}, banco,
                           linhas=[("mnuCnsNotaEntrada", 0), ("mnuCnsProdutosMovimento", 0),
                                   ("mnuCnsProdutosLotes", 0), ("mnuCnsMotoristaAjudante", 0)]))
    assert {"notas_entrada", "estoque_movimento", "estoque_lotes", "cad_motoristas"} <= bloq
    assert not {"compras", "estoque_saldo", "cad_transportadores"} & bloq
    p = permissoes.montar(AREAS, sorted(bloq))
    assert p.area_do_objeto("CnsMovimentoEstoque") == "Estoque › Movimento de estoque"
    assert p.area_do_objeto("CnsComprasRefPeriodo") is None
    assert p.area_do_objeto("ProdutosEstoque") is None


def test_relatorio_conjunto_paineis_e_botoes_nao_liberam():
    """mnuRelMensalPagarReceber, plTotaisReceber e CRGravar sozinhos não liberam receber nem pagar."""
    bloq = _bloqueadas({"mnuRelMensalPagarReceber", "plTotaisReceber", "CRGravar"},
                       linhas=[("mnuContasReceber", 0), ("mnuCnsContasReceber", 0), ("mnuContasPagar", 0)])
    assert {"contas_receber", "contas_pagar"} <= set(bloq)


def test_area_sem_rotinas_no_banco_nao_se_aplica():
    """Área cujas rotinas não existem neste banco (outra versão do ERP) não é bloqueada."""
    assert "cad_veiculos" not in _bloqueadas(set(), linhas=[("mnuProdutos", 0)])
    assert "cad_veiculos" in _bloqueadas(set(), ROTINAS_DO_BANCO | {"mnuVeiculos"}, linhas=[("mnuVeiculos", 0)])


def test_usuario_sem_nenhuma_rotina_da_area_nao_tem_a_area_aplicada():
    """Pedidos de venda só existem no CSLogis e no CSPedido: quem não tem nenhuma rotina da área não usa o sistema
    dela, e a área não se aplica. Quem tem a rotina bloqueada continua bloqueado."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsPedidosFaturados"}
    assert "pedidos_venda" not in _bloqueadas({"mnuNotaSaida"}, banco)
    assert "pedidos_venda" in _bloqueadas({"mnuNotaSaida"}, banco, linhas=[("mnuCnsPedidosFaturados", 0)])


def test_usuario_sem_nenhuma_rotina_no_menu_fica_com_tudo_bloqueado():
    """Sem nenhuma linha na MenuEstrutura, o usuário nunca recebeu permissões: todas as áreas aplicáveis bloqueiam."""
    bloq = set(_bloqueadas(set()))
    assert {"contas_receber", "contas_pagar", "caixa_bancos", "notas_saida", "clientes", "cad_produtos"} <= bloq


def test_fornecedores_liberam_o_cadastro_de_clientes():
    """Fornecedores ficam na tabela Clientes: sem consulta de clientes, a rotina de fornecedores libera a área."""
    assert "clientes" not in _bloqueadas({"mnuFornecedores"})


def test_consulta_de_clientes_bloqueada_nao_e_salva_pela_de_fornecedores():
    """Com a consulta de clientes bloqueada, a de fornecedores (que não decide) não libera a área."""
    banco = ROTINAS_DO_BANCO | {"mnuCnsClientes", "mnuCnsFornecedores"}
    assert "clientes" in _bloqueadas({"mnuCnsFornecedores", "mnuFornecedores"}, banco, linhas=[("mnuCnsClientes", 0)])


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
            self._linhas = [(r[0], "WinConte", r[1], r[-1]) for r in self.rotinas]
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
            self._resp(["r", "s", "max", "min"], [(r[0], "WinConte", r[1], r[-1]) for r in b.rotinas])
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
def test_atualizar_le_de_novo_na_hora(conta_ok):
    """situacao_licenca lê o menu de novo sem esperar os 10 minutos, e as ferramentas passam a usar essa leitura."""
    banco = _Banco(SO_VENDAS)
    f = _ferramentas(banco)
    assert "Sem permissão no ERP" in f.consultar_sql("SELECT Valor FROM aReceber")
    banco.rotinas = [("mnuNotaSaida", 1), ("mnuCnsContasReceber", 1)]  # liberado no ERP
    assert "Financeiro › Contas a receber" in f.permissoes_erp().bloqueadas  # ainda a leitura guardada
    assert "Financeiro › Contas a receber" not in f.permissoes_erp(atualizar=True).bloqueadas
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
    assert "chame situacao_licenca" in texto and "o_que_bloqueia" in texto  # já liberado: conferir de novo
    assert "PERMISSÕES DO ERP" not in servidor.instrucoes(_cfg(), None)
