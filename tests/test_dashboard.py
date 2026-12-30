"""Dashboards em HTML (gerar_dashboard): validação do pedido, montagem do HTML e ferramenta do servidor."""

import datetime as dt
import decimal
import json
import logging
import re

import pytest

from mcpsql import dashboard as d
from mcpsql import exportacao, servidor
from tests.test_servidor import _Banco, _cfg, conta_ok  # noqa: F401 (fixture)
from tests.test_uso import _coletor, _controle

CPF = "52998224725"  # CPF válido: tem que sair mascarado
CAB = d.Cabecalho("Empresa 7 - TESTE", "servidor SRV, banco ERP", "ANA", dt.datetime(2026, 12, 24, 10, 0), "v1")


def _explicado(painel):
    """O painel com as contas explicadas (obrigatórias), quando o teste não trata delas."""
    if painel.get("tipo") in ("cartoes", "indicadores"):
        return {**painel, "cartoes": [{"calculo": "Conta do cartão.", **c} for c in painel["cartoes"]]}
    return {"criterio": "Conta do painel.", **painel}


def _pedido(*paineis, analise=None):
    return d.validar("Painel de teste", [_explicado(p) for p in paineis], "dezembro/2026", analise)


def _res(colunas, linhas, decimais=None):
    return d.Resultado(list(colunas), [list(x) for x in linhas], decimais or [False] * len(colunas))


CARTOES = {"tipo": "cartoes", "query": "SELECT 1", "cartoes": [{"rotulo": "Faturamento", "coluna": "fat",
                                                                 "formato": "moeda"}]}


# ------------------------------------------------------------------ validação
def test_validar_normaliza_tipos_e_larguras():
    p = _pedido({"tipo": "indicadores", "query": "SELECT 1", "largura": "metade",
                 "cartoes": [{"rotulo": "A", "coluna": "a"}]},
                {"tipo": "pizza", "titulo": "Por grupo", "query": "SELECT 2"},
                {"tipo": "Barra", "titulo": "Ranking", "query": "SELECT 3", "formato": "R$"})
    assert [x.tipo for x in p.paineis] == ["cartoes", "participacao", "barras"]
    assert p.paineis[0].largura == "inteira"  # cartões ocupam a largura toda
    assert p.paineis[2].formato == "moeda"


@pytest.mark.parametrize("paineis, trecho", [
    ([], "de 1 a 8"),
    ([{"tipo": "barras", "titulo": f"P{i}", "query": "SELECT 1"} for i in range(9)], "até 8"),
    ([{"tipo": "radar", "titulo": "X", "query": "SELECT 1"}], "tipo deve ser"),
    ([{"tipo": "barras", "titulo": "X", "query": ""}], "informe a consulta"),
    ([{"tipo": "barras", "query": "SELECT 1"}], "titulo: obrigatório"),
    ([{"tipo": "cartoes", "query": "SELECT 1"}], "lista cartoes"),
    ([{"tipo": "cartoes", "query": "SELECT 1", "cartoes": [{"rotulo": "A", "coluna": "a"}] * 7}], "até 6"),
    ([{"tipo": "cartoes", "query": "SELECT 1", "cartoes": [{"rotulo": "A", "coluna": "a",
                                                          "alerta": {"amarelo": 1}}]}], "os dois limites"),
    ([{"tipo": "cartoes", "query": "SELECT 1", "cartoes": [{"rotulo": "A", "coluna": "a", "meta": "muito"}]}],
     "informe um número"),
    ([{"tipo": "cartoes", "query": "SELECT 1", "cartoes": [{"rotulo": "A", "coluna": "a", "sentido": "x"}]}],
     "maior_melhor"),
    ([{"tipo": "barras", "titulo": "X", "query": "SELECT 1", "formato": "dólar"}], "moeda, numero"),
    ([{"tipo": "barras", "titulo": "X", "query": "SELECT 1", "largura": "dupla"}], "metade ou inteira"),
])
def test_validar_recusa_com_o_que_corrigir(paineis, trecho):
    with pytest.raises(d.DashboardInvalido, match=re.escape(trecho)):
        d.validar("Título", paineis)


def test_validar_limita_as_consultas_com_tendencias():
    cartoes = [{"rotulo": f"C{j}", "coluna": "a", "tendencia": "SELECT 1"} for j in range(6)]
    paineis = [{"tipo": "cartoes", "query": "SELECT 1", "cartoes": cartoes},
               {"tipo": "barras", "titulo": "B", "query": "SELECT 2"}] + \
              [{"tipo": "barras", "titulo": f"P{i}", "query": "SELECT 3"} for i in range(5)]
    with pytest.raises(d.DashboardInvalido, match="passa de 12 consultas"):
        d.validar("T", paineis)


def test_validar_mascara_os_textos_livres():
    p = d.validar(f"Cliente {CPF}", [{"tipo": "barras", "titulo": f"Doc {CPF}", "query": "SELECT 1",
                                      "criterio": f"Só {CPF}"},
                                     {"tipo": "cartoes", "query": "SELECT 1", "cartoes": [
                                         {"rotulo": "A", "coluna": "a", "calculo": f"Compras de {CPF}"}]}],
                  analise=[f"Ligue para {CPF}"], mascarar=lambda t: t.replace(CPF, "***"))
    assert CPF not in p.titulo + p.paineis[0].titulo + p.analise[0]
    assert CPF not in p.paineis[0].criterio + p.paineis[1].cartoes[0].calculo


def test_consultas_lista_painéis_e_tendencias_com_limites_de_leitura():
    p = _pedido({"tipo": "cartoes", "query": "Q1", "cartoes": [{"rotulo": "A", "coluna": "a", "tendencia": "QT"}]},
                {"tipo": "tabela", "titulo": "T", "query": "Q2"}, {"tipo": "barras", "titulo": "B", "query": "Q3"})
    chaves = [(c, q, n) for c, q, n, _ in d.consultas(p)]
    assert chaves == [("p1", "Q1", 2), ("p1c1", "QT", d.MAX_TENDENCIA + 1), ("p2", "Q2", d.MAX_LINHAS_TABELA + 1),
                      ("p3", "Q3", d.LEITURA_MAXIMA + 1)]


# ------------------------------------------------------------------ formatação
@pytest.mark.parametrize("valor, formato, compacto, esperado", [
    (1234.5, "moeda", False, "R$ 1.234,50"),
    (-10, "moeda", False, "-R$ 10,00"),
    (152340.5, "moeda", True, "R$ 152 mil"),
    (1250000, "moeda", True, "R$ 1,25 mi"),
    (12.5, "percentual", False, "12,5%"),
    (1234.6, "inteiro", False, "1.235"),
    (1234.567, "", False, "1.234,57"),
    (500, "moeda", True, "R$ 500"),
    (None, "moeda", False, "—"),
    (decimal.Decimal("2500"), "", True, "2,5 mil"),
])
def test_formatar(valor, formato, compacto, esperado):
    assert d.formatar(valor, formato, compacto) == esperado


def test_rotulos():
    assert d.rotulo(dt.date(2026, 12, 1)) == "01/12/2026"
    assert d.rotulo(dt.datetime(2026, 12, 1, 14, 5)) == "01/12/2026 14:05"
    assert d.rotulo(2026) == "2026" and d.rotulo(None) == "(vazio)"
    assert d._rotulos_eixo(["01/12/2026", "02/12/2026"]) == ["01/12", "02/12"]
    assert d._rotulos_eixo(["01/12/2025", "02/01/2026"]) == ["01/12/2025", "02/01/2026"]


def test_escala_redonda_inclui_o_zero():
    assert d._escala(3, 97) == (0, 100, [0, 20, 40, 60, 80, 100])
    ini, fim, ticks = d._escala(-30, 50)
    assert ini <= -30 and fim >= 50 and 0 in ticks


# ------------------------------------------------------------------ montagem do HTML
def test_html_sem_script_nem_endereco_externo_e_com_texto_escapado():
    p = _pedido(CARTOES, {"tipo": "barras", "titulo": "Ranking <b>", "query": "Q"},
                analise=["<script>alert(1)</script>"])
    res = {"p1": _res(["fat"], [[10.0]], [True]),
           "p2": _res(["Produto", "Valor"], [['<img src=x onerror="a()">', 5.0], ["B", 3.0]], [False, True])}
    m = d.montar(p, res, CAB)
    assert "<script" not in m.html and "onerror=\"" not in m.html and "<img" not in m.html
    assert not re.search(r"(src|href)=\"?https?:", m.html) and "url(" not in m.html
    assert "default-src 'none'" in m.html
    assert "&lt;script&gt;" in m.html and "Ranking &lt;b&gt;" in m.html
    assert "Texto gerado por IA" in m.html


def test_cartoes_comparacao_meta_alerta_destaque_e_tendencia():
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [
        {"rotulo": "Faturamento", "coluna": "fat", "formato": "moeda", "comparar_com": "fat_ant",
         "rotulo_comparacao": "nov/2026", "tendencia": "QT"},
        {"rotulo": "Vencidos", "coluna": "venc", "comparar_com": "venc_ant", "sentido": "menor_melhor",
         "alerta": {"amarelo": 1, "vermelho": 10}},
        {"rotulo": "Vendas", "coluna": "qtd", "meta": 100},
        {"rotulo": "Mais vendido", "coluna": "top", "texto": "nome", "formato": "moeda"},
        {"rotulo": "Margem", "coluna": "mg", "formato": "percentual", "comparar_com": "mg_ant"},
        {"rotulo": "Novos", "coluna": "novos", "comparar_com": "novos_ant"}]})
    linha = [[1100.0, 1000.0, 12, 8, 120, 50.0, "PALHETA", 31.5, 30.0, 3, 0]]
    res = {"p1": _res(["fat", "fat_ant", "venc", "venc_ant", "qtd", "top", "nome", "mg", "mg_ant", "novos",
                       "novos_ant"], linha),
           "p1c1": _res(["dia", "v"], [[dt.date(2026, 12, i), float(i)] for i in range(1, 6)])}
    m = d.montar(p, res, CAB)
    v = m.resumo[0]["valores"]
    assert v["Faturamento"] == "R$ 1.100,00 (▲ 10% vs nov/2026)"
    assert "▲ 50% vs período anterior" in v["Vencidos"] and "[Crítico]" in v["Vencidos"]
    assert "120% da meta" in v["Vendas"] and "(superada)" in m.html
    assert 'c-delta ruim' in m.html  # vencidos subindo com menor_melhor = vermelho
    assert 'c-delta bom' in m.html
    assert "1,5 p.p." in v["Margem"]  # percentual compara em pontos percentuais
    assert "sem base de comparação" in m.html  # anterior zero
    assert "PALHETA" in m.html and 'class="spark"' in m.html
    assert m.destaques[0] == "Vencidos: 12 (Crítico)."
    assert any(x.startswith("Faturamento: ▲ 10%") for x in m.destaques)


@pytest.mark.parametrize("v, amarelo, vermelho, esperado", [
    (0, 1, 10, "normal"), (3, 1, 10, "atencao"), (10, 1, 10, "critico"),
    (95, 90, 80, "normal"), (85, 90, 80, "atencao"), (70, 90, 80, "critico"), (None, 1, 2, None),
])
def test_estado_do_alerta_nos_dois_sentidos(v, amarelo, vermelho, esperado):
    assert d._estado_alerta(v, amarelo, vermelho) == esperado


def test_cartao_com_coluna_inexistente_explica_as_colunas():
    p = _pedido(CARTOES)
    with pytest.raises(d.DashboardInvalido, match=r"não trouxe a coluna 'fat'.*Total, Qtd"):
        d.montar(p, {"p1": _res(["Total", "Qtd"], [[1, 2]])}, CAB)


def test_cartoes_com_varias_linhas_avisam_e_nulo_vira_traco():
    m = d.montar(_pedido(CARTOES), {"p1": _res(["fat"], [[None], [5.0]])}, CAB)
    assert m.avisos and "mais de uma linha" in m.avisos[0]
    assert m.resumo[0]["valores"]["Faturamento"] == "—"


def test_painel_sem_dados_mostra_aviso_em_vez_de_grafico_vazio():
    p = _pedido(CARTOES, {"tipo": "linha", "titulo": "Evolução", "query": "Q"})
    m = d.montar(p, {"p1": _res(["fat"], []), "p2": _res(["Mes", "Valor"], [])}, CAB)
    assert m.html.count(d.SEM_DADOS) == 2 and m.resumo[1]["sem_dados"] is True


def test_grafico_sem_coluna_de_valor_recusa():
    p = _pedido({"tipo": "colunas", "titulo": "Por vendedor", "query": "Q"})
    with pytest.raises(d.DashboardInvalido, match="coluna de valor"):
        d.montar(p, {"p1": _res(["Vendedor", "CodVendedor"], [["ANA", 1], ["BIA", 2]])}, CAB)


def test_barras_mostram_os_primeiros_e_calculam_a_concentracao():
    linhas = [[f"P{i}", float(100 - i)] for i in range(40)]
    p = _pedido({"tipo": "barras", "titulo": "Produtos", "query": "Q", "formato": "moeda"})
    m = d.montar(p, {"p1": _res(["Produto", "Valor"], linhas, [False, True])}, CAB)
    assert "Mostrando os 25 primeiros de 40 itens" in m.html  # sozinho na linha: largura toda
    assert m.html.count('class="rot"') == 25
    assert any("os 3 maiores somam" in x and "(40 itens)" in x for x in m.destaques)
    assert len(m.resumo[0]["primeiras"]) == d.AMOSTRA_IA


def test_ranking_em_meia_largura_mostra_menos_barras():
    linhas = [[f"P{i}", float(100 - i)] for i in range(40)]
    b = {"tipo": "barras", "titulo": "Produtos", "query": "Q"}
    res = _res(["Produto", "Valor"], linhas, [False, True])
    m = d.montar(_pedido(b, b), {"p1": res, "p2": res}, CAB)
    assert m.html.count("Mostrando os 10 primeiros de 40 itens") == 2


def test_painel_sozinho_na_linha_ocupa_a_largura_toda():
    def larguras(*ls):
        return [p.largura for p in d._larguras([d.Painel("barras", "x", "q", largura=x) for x in ls])]
    assert larguras("metade", "metade", "metade") == ["metade", "metade", "inteira"]
    assert larguras("metade", "inteira", "metade", "metade") == ["inteira", "inteira", "metade", "metade"]


def test_contagem_no_cartao_nao_e_abreviada():
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [{"rotulo": "Itens", "coluna": "n"}]})
    assert ">7.690<" in d.montar(p, {"p1": _res(["n"], [[7690]])}, CAB).html


def test_barras_cortadas_na_leitura_nao_calculam_concentracao():
    res = _res(["Produto", "Valor"], [[f"P{i}", 1.0] for i in range(30)], [False, True])
    res.cortado = True
    m = d.montar(_pedido({"tipo": "barras", "titulo": "B", "query": "Q"}), {"p1": res}, CAB)
    assert "de mais de 29 itens" in m.html and not m.destaques


def test_linha_com_media_maior_e_menor():
    linhas = [[dt.date(2026, 12, i), float(v)] for i, v in enumerate([10, 30, 20, 40], 1)]
    m = d.montar(_pedido({"tipo": "linha", "titulo": "Vendas", "query": "Q", "formato": "moeda"}),
                 {"p1": _res(["Dia", "Total"], linhas, [False, True])}, CAB)
    assert 'class="ref"' in m.html and "Média" in m.html
    assert m.destaques == ["Vendas: maior R$ 40 em 04/12/2026; menor R$ 10 em 01/12/2026; média R$ 25."]


def test_participacao_junta_o_resto_em_outros():
    linhas = [[f"G{i}", float(10 - i)] for i in range(9)]
    m = d.montar(_pedido({"tipo": "participacao", "titulo": "Grupos", "query": "Q"}),
                 {"p1": _res(["Grupo", "Valor"], linhas, [False, True])}, CAB)
    assert m.html.count('<rect class="f') == 6 and 'class="foutros"' in m.html and ">Outros<" in m.html
    assert any(x.startswith("Grupos: G0 responde por") for x in m.destaques)


def test_series_de_escala_diferente_avisam():
    linhas = [["A", 1000.0, 1], ["B", 2000.0, 2]]
    p = _pedido({"tipo": "colunas", "titulo": "C", "query": "Q", "formato": "moeda"})
    m = d.montar(p, {"p1": _res(["Rot", "Valor", "Qtd"], linhas, [False, True, False])}, CAB)
    assert any("escalas muito diferentes" in a for a in m.avisos)
    assert 'class="legenda"' in m.html
    # duas séries em R$ (a receber x a pagar) são a comparação pedida, mesmo com valores distantes
    m = d.montar(p, {"p1": _res(["Rot", "Receber", "Pagar"], [["A", 1.0, 900.0]], [False, True, True])}, CAB)
    assert not m.avisos


@pytest.mark.parametrize("tipo", ["barras", "participacao", "tabela"])
def test_consulta_com_top_nao_calcula_percentual_do_total(tipo):
    """Com TOP o total é só o do que veio: '3 maiores somam X%' e '% do total' enganariam."""
    linhas = [[f"P{i}", 10.0 - i] for i in range(6)]
    p = _pedido({"tipo": tipo, "titulo": "X", "query": "SELECT TOP 6 Nome, Valor FROM t", "formato": "moeda"})
    m = d.montar(p, {"p1": _res(["Nome", "Valor"], linhas, [False, True])}, CAB)
    assert not m.destaques and "% do total" not in m.html
    if tipo == "tabela":
        assert "Total exibido" in m.html


def test_colunas_por_mes_nao_falam_em_concentracao():
    linhas = [[f"{i:02}/2026", 100.0 * i] for i in range(1, 8)]
    m = d.montar(_pedido({"tipo": "colunas", "titulo": "Por mês", "query": "Q"}),
                 {"p1": _res(["Mes", "Valor"], linhas, [False, True])}, CAB)
    assert not m.destaques


def test_cartao_neutro_nao_usa_verde_nem_vermelho_e_resumo_traz_o_nome():
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [
        {"rotulo": "Compras", "coluna": "c", "comparar_com": "a", "sentido": "neutro"},
        {"rotulo": "Maior fornecedor", "coluna": "v", "texto": "f"}]})
    m = d.montar(p, {"p1": _res(["c", "a", "v", "f"], [[20.0, 10.0, 5.0, "ACME"]])}, CAB)
    assert 'c-delta neutro' in m.html and 'c-delta bom' not in m.html and 'c-delta ruim' not in m.html
    assert m.resumo[0]["valores"]["Maior fornecedor"].startswith("ACME: ")


def test_tabela_com_total_percentual_e_colunas_sem_total():
    linhas = [["CLIENTE A", 3, 300.0, 100.0], ["CLIENTE B", 1, 100.0, 100.0]]
    m = d.montar(_pedido({"tipo": "tabela", "titulo": "Clientes", "query": "Q", "formato": "moeda"}),
                 {"p1": _res(["Cliente", "Vendas", "Valor", "Ticket medio"], linhas, [False, False, True, True])},
                 CAB)
    assert "<th class=\"num\">% do total</th>" in m.html
    assert ">Total<" in m.html and ">4<" in m.html and "R$ 400,00" in m.html  # contagem continua inteira
    assert "R$ 200,00" not in m.html  # ticket médio não tem total
    assert m.resumo[0]["primeiras"][0] == ["CLIENTE A", "3", "R$ 300,00", "75%", "R$ 100,00"]


def test_tabela_cortada_avisa_e_mostra_total_exibido():
    linhas = [[f"L{i}", 1.0] for i in range(d.MAX_LINHAS_TABELA + 1)]
    m = d.montar(_pedido({"tipo": "tabela", "titulo": "T", "query": "Q"}),
                 {"p1": _res(["Nome", "Valor"], linhas, [False, True])}, CAB)
    assert "Total exibido" in m.html and "% do total" not in m.html
    assert any("exportar_consulta" in a for a in m.avisos)


def test_rodape_traz_criterio_origem_e_consultas():
    p = _pedido({"tipo": "barras", "titulo": "B", "query": "SELECT x", "criterio": "Vendas líquidas."})
    m = d.montar(p, {"p1": _res(["N", "V"], [["a", 1.0]], [False, True])}, CAB, {"p1": "SELECT x WHERE CodEmpresa=7"})
    assert "Vendas líquidas." in m.html and "servidor SRV, banco ERP" in m.html
    assert "CodEmpresa=7" in m.html and "mascarados" in m.html


# ------------------------------------------------------------------ como os números são calculados
def _calculos(m):
    """A seção "Como os números são calculados": ({nome: texto}, regras gerais)."""
    secao = re.search(r'<section class="painel calculos">.*?</section>', m.html, re.S).group(0)
    return (dict(re.findall(r'<th scope="row">(.*?)</th><td>(.*?)</td>', secao)), re.findall(r"<li>(.*?)</li>", secao))


def test_dashboard_sem_a_conta_explicada_e_recusado_dizendo_tudo_o_que_falta():
    paineis = [{"tipo": "cartoes", "query": "Q", "cartoes": [{"rotulo": "Faturamento", "coluna": "a"},
                                                             {"rotulo": "Vendas", "coluna": "b", "calculo": "Ok."},
                                                             {"rotulo": "Ticket", "coluna": "c", "calculo": " "}]},
               {"tipo": "barras", "titulo": "Ranking", "query": "Q"}]
    with pytest.raises(d.DashboardInvalido) as e:
        d.validar("T", paineis)
    assert "Faturamento, Ticket (painel 1)" in str(e.value) and "criterio no painel 2 (Ranking)" in str(e.value)
    assert "Vendas" not in str(e.value)


def test_calculos_juntam_a_conta_da_ia_e_o_que_o_programa_calculou():
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [
        {"rotulo": "Faturamento", "coluna": "fat", "formato": "moeda", "comparar_com": "ant",
         "rotulo_comparacao": "nov/2026", "meta": 1000, "calculo": "Vendas menos <devoluções>"},
        {"rotulo": "Margem", "coluna": "mg", "formato": "percentual", "comparar_com": "mg_ant", "calculo": "Margem."},
        {"rotulo": "Vencidos", "coluna": "n", "alerta": {"amarelo": 1, "vermelho": 10}, "calculo": "Títulos."}]})
    m = d.montar(p, {"p1": _res(["fat", "ant", "mg", "mg_ant", "n"], [[500.0, 400.0, 42.0, 40.0, 3]])}, CAB)
    contas, regras = _calculos(m)
    assert contas["Faturamento"] == ("Vendas menos &lt;devoluções&gt;. Comparado com nov/2026: R$ 400,00. O % da meta é "
                                     "o valor dividido por R$ 1.000,00, a meta informada no pedido.")
    assert contas["Vencidos"] == "Títulos. Atenção a partir de 1; Crítico a partir de 10."
    assert any("dividida pelo anterior" in r for r in regras) and any("pontos percentuais" in r for r in regras)


@pytest.mark.parametrize("amarelo, vermelho, esperado", [
    (0.01, 0.01, "Crítico a partir de R$ 0,01."),
    (5, 2, "Atenção com R$ 5,00 ou menos; Crítico com R$ 2,00 ou menos."),
])
def test_calculos_dizem_os_limites_do_alerta(amarelo, vermelho, esperado):
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [
        {"rotulo": "A", "coluna": "a", "formato": "moeda", "alerta": {"amarelo": amarelo, "vermelho": vermelho}}]})
    contas, _ = _calculos(d.montar(p, {"p1": _res(["a"], [[1.0]])}, CAB))
    assert contas["A"].endswith(esperado)


def test_calculos_sem_comparacao_na_pagina_nao_explicam_a_variacao():
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [
        {"rotulo": "Hoje", "coluna": "a", "formato": "moeda", "comparar_com": "b"}]})
    contas, regras = _calculos(d.montar(p, {"p1": _res(["a", "b"], [[5.0, 0.0]])}, CAB))
    assert contas["Hoje"] == "Conta do cartão." and not any("▲" in r for r in regras)


def test_calculos_explicam_media_participacao_e_totais():
    p = _pedido({"tipo": "linha", "titulo": "Por dia", "query": "Q"},
                {"tipo": "participacao", "titulo": "Por grupo", "query": "Q", "formato": "moeda"},
                {"tipo": "tabela", "titulo": "Inteira", "query": "Q", "formato": "moeda"},
                {"tipo": "tabela", "titulo": "Dez maiores", "query": "SELECT TOP 10 x"})
    grupos = [[f"G{i}", 10.0] for i in range(8)] + [["Negativo", -5.0]]
    valores = _res(["Cliente", "Valor"], [["a", 30.0], ["b", 10.0]], [False, True])
    m = d.montar(p, {"p1": _res(["Dia", "Valor"], [[f"0{i}/12", float(i)] for i in range(1, 5)], [False, True]),
                     "p2": _res(["Grupo", "Valor"], grupos, [False, True]), "p3": valores, "p4": valores}, CAB)
    contas, _ = _calculos(m)
    assert "média dos 4 pontos" in contas["Por dia"]
    assert "no total de R$ 80,00" in contas["Por grupo"] and "junta os 3 itens menores" in contas["Por grupo"]
    assert "negativo não entram" in contas["Por grupo"]
    assert "“% do total” é Valor da linha" in contas["Inteira"] and "Total exibido" not in contas["Inteira"]
    assert "“Total exibido” soma só as linhas mostradas" in contas["Dez maiores"]


def test_calculos_aparecem_na_impressao():
    """A seção não pode ser escondida no papel: é o que explica os números para quem recebe o PDF."""
    impressao = d._CSS[d._CSS.index("@media print"):]
    escondidos = re.findall(r"([^{}]*)\{[^{}]*display:none[^{}]*\}", impressao)
    assert escondidos and not any("calculos" in x for x in escondidos)


# ------------------------------------------------------------------ ferramenta do servidor
class _BancoDash(_Banco):
    """Banco falso que responde conforme a tabela citada no SQL."""

    def __init__(self, respostas):
        super().__init__()
        self.respostas = respostas

    def responder(self, sql):
        if "INFORMATION_SCHEMA" in sql:
            return super().responder(sql)
        for trecho, resposta in self.respostas.items():
            if trecho in sql:
                return resposta
        return ["x"], []


PAINEIS = [
    {"tipo": "cartoes", "query": "SELECT SUM(Valor) AS fat FROM Clientes",
     "cartoes": [{"rotulo": "Faturamento", "coluna": "fat", "formato": "moeda", "calculo": "Soma das vendas."}]},
    {"tipo": "barras", "titulo": "Por produto", "query": "SELECT Nome, Valor FROM Produtos", "formato": "moeda",
     "criterio": "Vendas por produto."},
]


def _ferramentas(banco, tmp_path, monkeypatch, abriu=True, log=None, controle=None, **regras):
    monkeypatch.setattr(exportacao, "pasta_exportacoes", lambda: tmp_path / "Exportacoes")
    abertos = []
    monkeypatch.setattr(d, "abrir", lambda caminho: abertos.append(caminho) or abriu)
    f = servidor.Ferramentas(_cfg(**regras), log=log or logging.getLogger("teste"), conectar_fn=lambda: banco,
                             uso=controle)
    return f, abertos


def _banco_ok():
    return _BancoDash({
        "Clientes": (["fat"], [(decimal.Decimal("1500.50"),)]),
        "Produtos": (["Nome", "Valor"], [(f"Produto {CPF}", decimal.Decimal("10")), ("B", decimal.Decimal("5"))]),
    })


def test_gerar_dashboard_grava_abre_e_resume(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _banco_ok()
    log, registros = _coletor()
    f, abertos = _ferramentas(banco, tmp_path, monkeypatch, log=log)
    saida = json.loads(f.gerar_dashboard("Vendas de dezembro", PAINEIS, "01 a 24/12/2026", nome_arquivo="vendas"))
    caminho = tmp_path / "Exportacoes" / saida["arquivo"].replace("\\", "/").split("/")[-1]
    assert caminho.suffix == ".html" and caminho.name.startswith("vendas_") and caminho.exists()
    assert abertos == [caminho] and saida["aberto_no_navegador"] is True
    assert saida["paineis"][0]["valores"] == {"Faturamento": "R$ 1.500,50"}
    assert saida["paineis"][1]["primeiras"][1] == ["B", "R$ 5,00"]
    assert "aberto no navegador" in saida["mensagem"] and saida["link_arquivo"].startswith("file:")
    assert "Clientes" in saida["empresa"]  # filtro de empresa na tabela que tem CodEmpresa
    html = caminho.read_text(encoding="utf-8")
    assert CPF not in html and CPF not in json.dumps(saida)  # dados pessoais mascarados
    assert any("CodEmpresa" in s for s in banco.executados)
    assert any('"evento":"dashboard"' in r or "dashboard" in r for r in registros)


def test_gerar_dashboard_em_pdf_grava_os_dois_e_abre_o_pdf(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    from mcpsql import pdf
    log, registros = _coletor()
    f, abertos = _ferramentas(_banco_ok(), tmp_path, monkeypatch, log=log)
    pedidos = []

    def gerar(html, destino):
        pedidos.append((html, destino))
        destino.write_bytes(b"%PDF-1.7")
        return destino

    monkeypatch.setattr(pdf, "gerar_pdf", gerar)
    saida = json.loads(f.gerar_dashboard("Vendas", PAINEIS, nome_arquivo="vendas", pdf=True))
    html, destino = pedidos[0]
    assert html.suffix == ".html" and html.exists() and destino == html.with_suffix(".pdf")
    assert abertos == [destino] and saida["arquivo_pdf"].endswith(".pdf") and saida["link_pdf"].startswith("file:")
    assert saida["arquivo"].endswith(".html") and "pdf_erro" not in saida
    assert "em HTML e em PDF" in saida["mensagem"] and "link_pdf" in saida["mensagem"]
    assert any(destino.name in r for r in registros)  # a auditoria registra o PDF


def test_gerar_dashboard_pdf_que_falha_mantem_o_html_e_explica(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    from mcpsql import pdf

    def falhar(html, destino):
        raise pdf.PdfIndisponivel("o Microsoft Edge (nem o Google Chrome) não foi encontrado neste computador")

    f, abertos = _ferramentas(_banco_ok(), tmp_path, monkeypatch)
    monkeypatch.setattr(pdf, "gerar_pdf", falhar)
    saida = json.loads(f.gerar_dashboard("Vendas", PAINEIS, pdf=True))
    assert abertos and abertos[0].suffix == ".html" and abertos[0].exists()
    assert "Edge" in saida["pdf_erro"] and "arquivo_pdf" not in saida
    assert "Salvar como PDF" in saida["mensagem"]


def test_gerar_dashboard_sem_pdf_nao_chama_o_navegador(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    from mcpsql import pdf
    monkeypatch.setattr(pdf, "gerar_pdf", lambda *a: pytest.fail("não devia gerar PDF"))
    f, abertos = _ferramentas(_banco_ok(), tmp_path, monkeypatch)
    saida = json.loads(f.gerar_dashboard("Vendas", PAINEIS))
    assert abertos[0].suffix == ".html" and "arquivo_pdf" not in saida and "pdf_erro" not in saida


def test_html_tem_o_aviso_da_lgpd_na_tela_e_no_rodape_de_cada_folha():
    m = d.montar(_pedido({"tipo": "tabela", "titulo": "T", "query": "Q", "criterio": "c"}),
                 {"p1": _res(["Cliente", "Valor"], [["A", 1.0]], [False, True])}, CAB)
    aviso = exportacao.RODAPE_LGPD
    assert f'<p class="lgpd">{aviso}</p>' in m.html  # no fim da página, na tela
    pagina = re.search(r"@page\{[^@]*@bottom-center\{([^}]*)\}", m.html)
    assert pagina and f'content:"{aviso}"' in pagina.group(1)  # em cada folha impressa e no PDF
    assert "font-size:7pt" in pagina.group(1) and "font-style:italic" in pagina.group(1)
    assert "text-align:center" in pagina.group(1)
    assert ".lgpd{display:none}" in m.html  # na impressão, só o rodapé da folha (não sai duas vezes)
    assert re.search(r"\.lgpd\{[^}]*font-size:7pt;font-style:italic;text-align:center", m.html)


def test_gerar_dashboard_que_nao_abre_orienta_pelo_link(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    f, _ = _ferramentas(_banco_ok(), tmp_path, monkeypatch, abriu=False)
    saida = json.loads(f.gerar_dashboard("Vendas", PAINEIS))
    assert saida["aberto_no_navegador"] is False and "não abriu sozinho" in saida["mensagem"]


def test_consulta_recusada_diz_o_painel_e_nao_grava(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _banco_ok()
    f, abertos = _ferramentas(banco, tmp_path, monkeypatch)
    paineis = [PAINEIS[0], {"tipo": "tabela", "titulo": "Documentos", "query": "SELECT CPF FROM Clientes",
                             "criterio": "Clientes."}]
    saida = json.loads(f.gerar_dashboard("Vendas", paineis))
    assert saida["erro"].startswith("Painel 2 (Documentos): Consulta recusada")
    assert "Nenhum arquivo foi gravado" in saida["erro"] and saida["painel"] == "painel 2 (Documentos)"
    assert not (tmp_path / "Exportacoes").exists() and not abertos
    assert not any("SUM(Valor)" in s for s in banco.executados)  # nada roda antes de todas passarem


def test_erro_do_sql_server_diz_o_painel(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    import pyodbc

    class _BancoErro(_BancoDash):
        def responder(self, sql):
            if "Produtos" in sql and "INFORMATION_SCHEMA" not in sql:
                raise pyodbc.ProgrammingError("42S22", "[42S22] Invalid column name 'Valr'. (207)")
            return super().responder(sql)

    banco = _BancoErro(_banco_ok().respostas)
    f, abertos = _ferramentas(banco, tmp_path, monkeypatch)
    saida = json.loads(f.gerar_dashboard("Vendas", PAINEIS))
    assert saida["erro"].startswith("Painel 2 (Por produto): Erro do SQL Server")
    assert not abertos and not (tmp_path / "Exportacoes").exists()


def test_resultado_que_nao_serve_para_o_painel_nao_grava(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _BancoDash({"Clientes": (["total"], [(1,)]), "Produtos": (["Nome", "Valor"], [("A", 1)])})
    f, abertos = _ferramentas(banco, tmp_path, monkeypatch)
    saida = json.loads(f.gerar_dashboard("Vendas", PAINEIS))
    assert "não trouxe a coluna 'fat'" in saida["erro"] and not abertos


def test_pedido_invalido_nao_consulta(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _banco_ok()
    f, _ = _ferramentas(banco, tmp_path, monkeypatch)
    saida = json.loads(f.gerar_dashboard("Vendas", [{"tipo": "radar", "titulo": "X", "query": "SELECT 1"}]))
    assert saida["erro"].startswith("Dashboard recusado: painel 1: tipo deve ser")
    assert all("INFORMATION_SCHEMA" in s for s in banco.executados)  # nenhuma consulta de dados


def test_consultas_demoradas_param_no_limite_de_tempo(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    monkeypatch.setattr(d, "TEMPO_MAXIMO", -1)
    f, abertos = _ferramentas(_banco_ok(), tmp_path, monkeypatch)
    assert "período menor" in json.loads(f.gerar_dashboard("Vendas", PAINEIS))["erro"] and not abertos


def test_exportacao_desligada_desliga_o_dashboard(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    f, _ = _ferramentas(_banco_ok(), tmp_path, monkeypatch, max_linhas_exportacao=0)
    assert "desligada" in json.loads(f.gerar_dashboard("Vendas", PAINEIS))["erro"]


def test_dashboard_conta_no_uso_so_o_que_volta_para_a_ia(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    c = _controle(tmp_path, dia=100000)
    f, _ = _ferramentas(_banco_ok(), tmp_path, monkeypatch, controle=c)
    f.gerar_dashboard("Vendas", PAINEIS)
    assert c.situacao()["linhas_hoje"] == 3  # 1 linha dos cartões + 2 do ranking


# ------------------------------------------------------------------ painéis prontos
def test_paineis_prontos_usam_a_ferramenta_e_areas_que_existem():
    """Os roteiros da categoria Painéis chamam gerar_dashboard, têm área do ERP e respeitam o segmento."""
    from mcpsql import perguntas, permissoes
    chaves = set(permissoes.carregar_areas())
    cat = perguntas.ler(perguntas.PADRAO.parent / "nao_existe", perguntas.PADRAO)
    paineis = [p for p in cat.perguntas if p.categoria == "Painéis"]
    assert {p.id for p in paineis} == {"painel_vendas_mes", "painel_financeiro", "painel_estoque", "painel_compras_mes",
                                       "painel_auto_pecas", "painel_resumo_dia", "painel_churn"}
    for p in paineis:
        assert "gerar_dashboard" in p.texto and p.area
        assert "calculo" in p.texto and "criterio" in p.texto  # pede a conta de cada número
        assert p.area in chaves
        assert "{" not in p.montar({})
    assert next(p for p in paineis if p.id == "painel_auto_pecas").segmentos == ("auto_pecas",)


def test_tela_estreita_nao_deixa_a_tabela_esticar_a_pagina():
    m = d.montar(_pedido({"tipo": "tabela", "titulo": "T", "query": "Q"}),
                 {"p1": _res(["Cliente", "Valor"], [["A", 1.0]], [False, True])}, CAB)
    assert ".grade{grid-template-columns:minmax(0,1fr)}" in m.html and ".painel{overflow-x:auto}" in m.html


# ------------------------------------------------------------------ explicações para o leitor
def _html_cartao_com_exemplo():
    p = _pedido({"tipo": "cartoes", "query": "Q", "cartoes": [
        {"rotulo": "Receita em risco", "coluna": "v", "formato": "moeda",
         "calculo": "Receita mensal dos clientes em alerta e em risco alto.",
         "exemplo": "Ex.: dois clientes de R$ 1.000 e R$ 2.500 por mês = R$ 3.500 <em risco>."}]})
    return d.montar(p, {"p1": _res(["v"], [[1234567.0]], [True])}, CAB).html


def test_cartao_explica_o_numero_ao_passar_o_mouse_com_exemplo_e_valor_exato():
    html = _html_cartao_com_exemplo()
    assert 'tabindex="0" aria-describedby="dica-p1-c1"' in html and 'class="c-info"' in html
    dica = html[html.index('id="dica-p1-c1"'):]
    dica = dica[:dica.index("</div>")]
    assert "Receita mensal dos clientes em alerta e em risco alto." in dica
    assert "Valor exato: R$ 1.234.567,00." in dica  # o cartão mostra "R$ 1,23 mi"
    # o "Ex.:" da IA sai (o programa já escreve "Exemplo fictício:") e o texto é escapado
    assert "<b>Exemplo fictício:</b> dois clientes de R$ 1.000 e R$ 2.500 por mês = R$ 3.500 &lt;em risco&gt;." in dica


def test_secao_de_calculos_mostra_o_exemplo_ao_passar_o_mouse_e_escrito_na_impressao():
    html = _html_cartao_com_exemplo()
    calc = html[html.index("Como os números são calculados"):]
    assert 'class="calc-nome" tabindex="0" aria-describedby="ex-1"' in calc
    assert calc.count("Exemplo fictício:</b> dois clientes") == 2  # popup (tela) e ex-impresso (papel)
    assert '<li class="so-tela">i: passe o mouse no nome' in calc  # a dica do "i" não vai para o papel
    impressao = d._CSS[d._CSS.index("@media print"):]
    assert ".c-info,.c-dica,.ex-dica,.so-tela{display:none}" in impressao and ".ex-impresso{display:block" in impressao


def test_sem_exemplo_a_linha_dos_calculos_fica_simples():
    m = d.montar(_pedido(CARTOES), {"p1": _res(["fat"], [[10.0]])}, CAB)
    calc = m.html[m.html.index("Como os números são calculados"):]
    assert "ex-dica" not in calc and "passe o mouse no nome" not in calc
    assert 'id="dica-p1-c1"' in m.html  # o cartão continua explicando o número (calculo)


def test_legenda_aparece_depois_dos_cartoes_e_antes_dos_graficos():
    legenda = [{"termo": "Risco alto", "texto": "Parado entre 2 e 3 vezes o próprio ciclo."},
               {"termo": "Inativo", "texto": f"Parado há mais de 3 vezes o ciclo <b> {CPF}"}]
    paineis = [_explicado(CARTOES), _explicado({"tipo": "barras", "titulo": "Por produto", "query": "Q2"})]
    p = d.validar("T", paineis, legenda=legenda, mascarar=lambda t: t.replace(CPF, "***"))
    m = d.montar(p, {"p1": _res(["fat"], [[10.0]]), "p2": _res(["nome", "v"], [["A", 1.0]])}, CAB)
    html = m.html
    assert html.index("painel-cartoes") < html.index("Como ler este painel") < html.index("tipo-barras")
    assert "<dt>Risco alto</dt><dd>Parado entre 2 e 3 vezes o próprio ciclo.</dd>" in html
    assert "&lt;b&gt; ***" in html and CPF not in html


def test_duas_linhas_de_cartoes_ficam_juntas_com_a_legenda_depois():
    """Clientes e receita em duas linhas de cartões: a legenda vem depois da segunda, não entre as duas."""
    receita = {"tipo": "cartoes", "titulo": "Receita mensal", "query": "Q2",
               "cartoes": [{"rotulo": "Receita mensal total", "coluna": "rec", "formato": "moeda"}]}
    paineis = [_explicado(CARTOES), _explicado(receita), _explicado({"tipo": "barras", "titulo": "Por produto",
                                                                      "query": "Q3"})]
    p = d.validar("T", paineis, legenda=[{"termo": "No ciclo", "texto": "Comprando no ritmo de sempre."}])
    m = d.montar(p, {"p1": _res(["fat"], [[10.0]]), "p2": _res(["rec"], [[5.0]]),
                     "p3": _res(["nome", "v"], [["A", 1.0]])}, CAB)
    html = m.html
    primeira = html.index("painel-cartoes")
    segunda = html.index("painel-cartoes", primeira + 1)
    assert primeira < segunda < html.index("Como ler este painel") < html.index("tipo-barras")


def test_legenda_sem_cartoes_vai_no_topo():
    p = d.validar("T", [_explicado({"tipo": "tabela", "titulo": "Lista", "query": "Q"})],
                  legenda=[{"termo": "A", "texto": "Curva A."}])
    html = d.montar(p, {"p1": _res(["nome"], [["x"]])}, CAB).html
    assert html.index("Como ler este painel") < html.index("tipo-tabela")


@pytest.mark.parametrize("legenda, trecho", [
    ("texto solto", "lista"),
    ([{"termo": "A", "texto": "x"}] * 9, "até 8"),
    ([{"termo": "A"}], "legenda 1.texto"),
    ([{"termo": "x" * 41, "texto": "y"}], "legenda 1.termo"),
    (["A"], "objeto"),
])
def test_legenda_fora_do_formato_e_recusada(legenda, trecho):
    with pytest.raises(d.DashboardInvalido, match=re.escape(trecho)):
        d.validar("T", [_explicado(CARTOES)], legenda=legenda)


def test_gerar_dashboard_leva_a_legenda_e_os_exemplos(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    f, _ = _ferramentas(_banco_ok(), tmp_path, monkeypatch)
    paineis = [{**PAINEIS[0], "cartoes": [{**PAINEIS[0]["cartoes"][0], "exemplo": "3 vendas de R$ 10 = R$ 30."}]},
               {**PAINEIS[1], "exemplo": "Produto A: R$ 10."}]
    saida = json.loads(f.gerar_dashboard("Vendas", paineis, legenda=[{"termo": "Curva A", "texto": "Os maiores."}]))
    html = (tmp_path / "Exportacoes" / saida["arquivo"].replace("\\", "/").split("/")[-1]).read_text(encoding="utf-8")
    assert "<dt>Curva A</dt>" in html and "3 vendas de R$ 10 = R$ 30." in html and "Produto A: R$ 10." in html


def test_mesma_consulta_em_dois_paineis_roda_uma_vez(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    """Duas linhas de cartões com a mesma consulta (ex.: clientes e receita do churn): o banco é lido uma vez,
    e os dois painéis mostram os valores dela."""
    banco = _BancoDash({"Clientes": (["base", "receita"], [(51, decimal.Decimal("69849.44"))])})
    f, _ = _ferramentas(banco, tmp_path, monkeypatch)
    q = "SELECT COUNT(*) AS base, SUM(Valor) AS receita FROM Clientes"
    paineis = [
        {"tipo": "cartoes", "titulo": "Clientes", "query": q,
         "cartoes": [{"rotulo": "Clientes que compraram em 12 meses", "coluna": "base", "calculo": "Contagem."}]},
        {"tipo": "cartoes", "titulo": "Receita mensal", "query": q,
         "cartoes": [{"rotulo": "Receita mensal total", "coluna": "receita", "formato": "moeda",
                      "calculo": "Soma da receita mensal."}]},
    ]
    saida = json.loads(f.gerar_dashboard("Churn", paineis, "teste"))
    assert "erro" not in saida
    assert sum("FROM Clientes" in s for s in banco.executados) == 1
    assert saida["paineis"][0]["valores"] == {"Clientes que compraram em 12 meses": "51"}
    assert saida["paineis"][1]["valores"] == {"Receita mensal total": "R$ 69.849,44"}
