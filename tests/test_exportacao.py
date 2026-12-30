"""Resultado maior que o limite (aviso com o total) e exportação para planilha do Excel (exportar_consulta)."""

import datetime as dt
import decimal
import json
import logging
import zipfile

import pytest

import configurar
from mcpsql import configuracao, exportacao, servidor, uso
from mcpsql.configuracao import ConfiguracaoInvalida
from tests.test_servidor import _Banco, _cfg, conta_ok  # noqa: F401 (fixture)
from tests.test_uso import _args, _coletor, _controle, _gravar_cfg

CPF = "52998224725"  # CPF válido: tem que sair mascarado
SQL = "SELECT Nome, Documento FROM Clientes"


def _linhas(n):
    return [(f"Cliente {i}", "x") for i in range(n)]


def _ferramentas(banco, tmp_path=None, monkeypatch=None, log=None, controle=None, **regras):
    if monkeypatch is not None:
        monkeypatch.setattr(exportacao, "pasta_exportacoes", lambda: tmp_path / "Exportacoes")
    return servidor.Ferramentas(_cfg(**regras), log=log or logging.getLogger("teste"),
                                conectar_fn=lambda: banco, uso=controle)


def _conteudo_planilha(caminho):
    with zipfile.ZipFile(caminho) as z:
        folha = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        textos = z.read("xl/sharedStrings.xml").decode("utf-8") if "xl/sharedStrings.xml" in z.namelist() else ""
    return folha, textos


# ------------------------------------------------------------------ aviso quando passa do limite
def test_resultado_grande_traz_o_total_e_oferece_a_planilha(conta_ok):  # noqa: F811
    saida = json.loads(_ferramentas(_Banco(linhas=_linhas(1234))).consultar_sql(SQL))
    assert saida["truncado"] is True and len(saida["linhas"]) == 500
    assert saida["total_linhas"] == 1234
    assert "500 de 1.234" in saida["aviso"] and "exportar_consulta" in saida["aviso"]
    assert "Só se ele confirmar" in saida["aviso"]


def test_resultado_acima_do_teto_da_planilha_sugere_filtrar(conta_ok):  # noqa: F811
    saida = json.loads(_ferramentas(_Banco(linhas=_linhas(1500)), max_linhas_exportacao=1000).consultar_sql(SQL))
    assert saida["total_linhas"] == "mais de 1000"
    assert "limite da exportação" in saida["aviso"] and "filtrar" in saida["aviso"]
    assert "chame exportar_consulta" not in saida["aviso"]


def test_sem_exportacao_o_aviso_nao_oferece_planilha(conta_ok):  # noqa: F811
    saida = json.loads(_ferramentas(_Banco(linhas=_linhas(600)), max_linhas_exportacao=0).consultar_sql(SQL))
    assert saida["total_linhas"] == 600 and "não exporta planilhas" in saida["aviso"]


def test_resultado_pequeno_nao_traz_aviso(conta_ok):  # noqa: F811
    saida = json.loads(_ferramentas(_Banco(linhas=_linhas(10))).consultar_sql(SQL))
    assert saida["truncado"] is False and "aviso" not in saida and "total_linhas" not in saida


def test_contagem_do_total_nao_entra_no_limite_diario(tmp_path, conta_ok):  # noqa: F811
    c = _controle(tmp_path, dia=100000)
    _ferramentas(_Banco(linhas=_linhas(3000)), controle=c).consultar_sql(SQL)
    assert c.situacao()["linhas_hoje"] == 500  # só as linhas que foram para a IA


# ------------------------------------------------------------------ exportar_consulta
def test_exporta_todas_as_linhas_mascaradas(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    linhas = [("=SOMA(A1)", f"CPF {CPF}", dt.datetime(2026, 12, 18), decimal.Decimal("10.50"))]
    linhas += [(f"Produto {i}", "ok", dt.datetime(2026, 1, 2, 3, 4), decimal.Decimal(i)) for i in range(1, 1200)]
    banco = _Banco(linhas=linhas, colunas=("Nome", "Obs", "Data", "Valor"))
    log, registros = _coletor()
    f = _ferramentas(banco, tmp_path, monkeypatch, log=log)
    saida = json.loads(f.exportar_consulta("SELECT Nome, Obs, Data, Valor FROM Clientes", "produtos/../ncm"))
    assert saida["linhas"] == 1200 and len(saida["amostra"]) == 3
    caminho = tmp_path / "Exportacoes" / saida["arquivo"].split("\\")[-1].split("/")[-1]
    assert caminho.exists() and caminho.parent == tmp_path / "Exportacoes"
    assert caminho.name.startswith("ncm_") and caminho.suffix == ".xlsx"
    folha, textos = _conteudo_planilha(caminho)
    assert CPF not in folha + textos                  # mascarado também na planilha
    assert "=SOMA(A1)" in folha + textos and "<f>" not in folha  # texto do banco nunca vira fórmula
    assert "Produto 1199" in folha + textos           # todas as linhas
    assert CPF not in json.dumps(saida)
    assert any(r.startswith("exportacao ") and '"linhas":"1200"' in r for r in registros)
    assert not list((tmp_path / "Exportacoes").glob("*.parcial.xlsx"))


def test_exportacao_acima_do_teto_nao_deixa_arquivo(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    f = _ferramentas(_Banco(linhas=_linhas(50)), tmp_path, monkeypatch, max_linhas_exportacao=10)
    saida = json.loads(f.exportar_consulta(SQL))
    assert "passa de 10 linhas" in saida["erro"]
    assert not list((tmp_path / "Exportacoes").glob("*"))


def test_exportacao_desligada(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    f = _ferramentas(_Banco(linhas=_linhas(5)), tmp_path, monkeypatch, max_linhas_exportacao=0)
    assert "desligada" in json.loads(f.exportar_consulta(SQL))["erro"]


def test_exportacao_passa_pelo_validador(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _Banco(linhas=_linhas(5))
    f = _ferramentas(banco, tmp_path, monkeypatch)
    assert "recusada" in json.loads(f.exportar_consulta("DELETE FROM Clientes"))["erro"]
    assert "recusada" in json.loads(f.exportar_consulta("SELECT CPF FROM Clientes"))["erro"]
    f.exportar_consulta(SQL)
    assert any("CodEmpresa" in s for s in banco.executados)  # filtro de empresa aplicado


def test_exportacao_ignora_o_limite_diario_mas_conta_no_minuto(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    c = _controle(tmp_path, dia=1, minuto=2)
    c.registrar(5)  # limite diário já atingido
    f = _ferramentas(_Banco(linhas=_linhas(20)), tmp_path, monkeypatch, controle=c)
    assert "Limite diário" in json.loads(f.consultar_sql(SQL))["erro"]
    assert json.loads(f.exportar_consulta(SQL))["linhas"] == 20
    assert json.loads(f.exportar_consulta(SQL))["linhas"] == 20
    assert "por minuto" in json.loads(f.exportar_consulta(SQL))["erro"]


def test_exportacao_sem_linhas_grava_so_o_cabecalho(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    saida = json.loads(_ferramentas(_Banco(linhas=[]), tmp_path, monkeypatch).exportar_consulta(SQL))
    assert saida["linhas"] == 0


# ------------------------------------------------------------------ nomes de arquivo
@pytest.mark.parametrize("nome,esperado", [
    ("", "consulta"), (None, "consulta"), ("../../Windows/System32/x", "x"), ("C:\\Temp\\lista.xlsx", "lista"),
    ("Relatório de vendas.xlsx", "Relatório de vendas"), ("a<b>:c|d?*", "a_b_c_d"), ("...", "consulta"),
])
def test_nome_seguro(nome, esperado):
    assert exportacao.nome_seguro(nome) == esperado


def test_caminho_novo_nao_sobrescreve(tmp_path):
    agora = dt.datetime(2026, 12, 18, 10, 0, 0)
    primeiro = exportacao.caminho_novo(tmp_path, "lista", agora)
    primeiro.write_bytes(b"x")
    segundo = exportacao.caminho_novo(tmp_path, "lista", agora)
    assert primeiro.name == "lista_20261218_100000.xlsx" and segundo.name == "lista_20261218_100000_2.xlsx"


def test_pasta_de_exportacoes_fica_nos_documentos():
    assert exportacao.pasta_exportacoes().parts[-2:] == ("CEOSoftware", "Exportacoes")


# ------------------------------------------------------------------ configuração e comando
def test_configuracao_antiga_exporta_ate_100_mil_linhas():
    assert configuracao.validar_regras({}).max_linhas_exportacao == 100000


@pytest.mark.parametrize("valor", [-1, 1_048_576, "100"])
def test_teto_da_exportacao_invalido(valor):
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.validar_regras({"max_linhas_exportacao": valor})


def test_refazer_a_configuracao_mantem_o_teto_da_exportacao():
    from mcpsql.configuracao import Regras
    assert configurar._regras(_args(), Regras(max_linhas_exportacao=5000)).max_linhas_exportacao == 5000
    assert configurar._regras(_args(limite_exportacao=0), Regras()).max_linhas_exportacao == 0


def test_comando_limite_exportacao(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log, registros = _coletor()
    monkeypatch.setattr(configurar, "criar_log_auditoria", lambda destinos: log)
    caminho = _gravar_cfg(tmp_path / "config.json")
    configurar._ajustar_limites(caminho, _args(limite_exportacao=200000))
    assert configuracao.carregar(caminho).regras.max_linhas_exportacao == 200000  # o selo confere
    assert "até 200.000 linhas por planilha" in capsys.readouterr().out
    assert any(x.startswith("limite_exportacao_alterado ") for x in registros)


# ------------------------------------------------------------------ formato dos valores e aba Sobre
def _xml(caminho, nome):
    with zipfile.ZipFile(caminho) as z:
        return z.read(nome).decode("utf-8") if nome in z.namelist() else ""


def test_colunas_de_valor_com_separador_e_codigos_sem(tmp_path):
    caminho = tmp_path / "p.xlsx"
    linhas = [[12345, 1234.5], [7, 10.0]]
    exportacao.gravar_planilha(caminho, ["CodProduto", "Valor"], [linhas], 100,
                               [exportacao.tipo_coluna(int), exportacao.tipo_coluna(decimal.Decimal)])
    estilos = _xml(caminho, "xl/styles.xml")
    assert exportacao.FORMATO_VALOR in estilos.replace("&quot;", '"')
    folha = _xml(caminho, "xl/worksheets/sheet1.xml")
    # código sem estilo (s="..."): só a coluna B (valor) recebe o formato
    assert '<c r="A2" t="n"' not in folha or ' s=' not in folha.split('<c r="A2"')[1].split(">")[0]
    assert ' s=' in folha.split('<c r="B2"')[1].split(">")[0]


def test_tipo_coluna():
    assert exportacao.tipo_coluna(decimal.Decimal) == exportacao.DECIMAL
    assert exportacao.tipo_coluna(float) == exportacao.DECIMAL
    assert exportacao.tipo_coluna(int) is None and exportacao.tipo_coluna(str) is None
    assert exportacao.tipo_coluna(None) is None


def test_planilha_tem_aba_sobre_com_o_total(tmp_path):
    caminho = tmp_path / "p.xlsx"
    total = exportacao.gravar_planilha(caminho, ["Nome"], [[["a"], ["b"]]], 100,
                                       sobre=lambda n: [("Linhas", str(n)), ("Conteúdo", "=teste")])
    assert total == 2
    livro = _xml(caminho, "xl/workbook.xml")
    assert 'name="Consulta"' in livro and 'name="Sobre"' in livro
    assert livro.index('name="Consulta"') < livro.index('name="Sobre"')  # abre nos dados
    sobre = _xml(caminho, "xl/worksheets/sheet2.xml") + _xml(caminho, "xl/sharedStrings.xml")
    assert "=teste" in sobre and "<f>" not in sobre and "Linhas" in sobre


def test_planilha_tem_aviso_da_lgpd_escrito_e_no_rodape_de_todas_as_abas(tmp_path):
    caminho = tmp_path / "p.xlsx"
    exportacao.gravar_planilha(caminho, ["Produto", "Valor"], [[["a", 1], ["b", 2]]], 100, grafico="colunas",
                               sobre=lambda n: [("Linhas", str(n))])
    aviso = exportacao.RODAPE_LGPD
    folha = _xml(caminho, "xl/worksheets/sheet1.xml")
    sobre = _xml(caminho, "xl/worksheets/sheet2.xml")
    assert aviso in folha and aviso in sobre  # escrito na aba dos dados e na aba Sobre (texto na própria folha)
    assert '<mergeCell ref="A5:' in folha  # duas linhas abaixo dos dados (cabeçalho + 2 linhas), fora do filtro
    assert '<autoFilter ref="A1:B3"/>' in folha
    assert '<mergeCell ref="A3:B3"/>' in sobre  # uma linha em branco depois do "Sobre"
    for nome in ("xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/chartsheets/sheet1.xml"):
        assert "<oddFooter>&amp;C&amp;G</oddFooter>" in _xml(caminho, nome), nome  # imagem no rodapé
    with zipfile.ZipFile(caminho) as z:
        assert any(n.startswith("xl/media/") and n.endswith(".png") for n in z.namelist())
        estilos = z.read("xl/styles.xml").decode("utf-8")
    assert '<sz val="7"/>' in estilos and "<i/>" in estilos


def test_texto_da_lgpd_nao_cabe_no_rodape_do_excel_por_isso_a_imagem():
    assert len(exportacao.RODAPE_LGPD) > 255  # limite do Excel para o texto do rodapé
    assert exportacao.RODAPE_LGPD.startswith("Este relatório contém dados pessoais protegidos pela Lei n.º 13.709/18")
    png = exportacao.RODAPE_LGPD_IMAGEM.read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and b"pHYs" in png[:200]  # densidade gravada: o Excel usa o tamanho real


def test_planilha_de_uma_coluna_escreve_o_aviso_sem_mesclar(tmp_path):
    caminho = tmp_path / "p.xlsx"
    exportacao.gravar_planilha(caminho, ["Nome"], [[["a"]]], 100)
    folha = _xml(caminho, "xl/worksheets/sheet1.xml")
    assert '<mergeCell ref="A4:' in folha  # coluna estreita: o aviso ocupa mais colunas vazias ao lado


def test_exportacao_grava_sobre_e_devolve_link(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _Banco(linhas=[(f"Cliente {i}", f"CPF {CPF}") for i in range(3)])
    f = _ferramentas(banco, tmp_path, monkeypatch)
    saida = json.loads(f.exportar_consulta(SQL, "clientes", f"Clientes ativos do CPF {CPF}"))
    assert saida["link_arquivo"].startswith("file:///") and "link_arquivo" in saida["mensagem"]
    caminho = tmp_path / "Exportacoes" / saida["arquivo"].split("\\")[-1].split("/")[-1]
    textos = _xml(caminho, "xl/worksheets/sheet2.xml") + _xml(caminho, "xl/sharedStrings.xml")
    assert "Clientes ativos" in textos and "Gerada em" in textos and "SELECT Nome, Documento FROM Clientes" in textos
    assert "empresa 7" in textos and "servidor SRV, banco ERP" in textos and "mascarados" in textos
    assert CPF not in textos


# ------------------------------------------------------------------ gráfico
@pytest.mark.parametrize("valor, esperado", [
    ("", None), (None, None), ("nenhum", None), ("Colunas", "colunas"), ("barra", "barras"), ("linhas", "linha"),
    ("torta", "pizza"), ("pizza", "pizza"),
])
def test_tipo_grafico(valor, esperado):
    assert exportacao.tipo_grafico(valor) == esperado


def test_tipo_grafico_invalido():
    with pytest.raises(ValueError, match="colunas, barras, linha, pizza"):
        exportacao.tipo_grafico("radar")


def test_colunas_de_valor_pula_rotulo_codigos_e_textos():
    """A primeira coluna é o rótulo; códigos e textos não viram série; decimais viram mesmo sem amostra."""
    colunas = ["Produto", "CodGrupo", "Valor", "Quantidade", "Unidade", "Margem"]
    tipos = [None, None, exportacao.DECIMAL, None, None, exportacao.DECIMAL]
    amostra = [["A", 3, 10.5, 2, "UN", None], ["B", 4, 7.0, 5, "CX", None]]
    assert exportacao.colunas_de_valor(colunas, tipos, amostra) == [2, 3, 5]


def _grafico(caminho, tipo, colunas, linhas, tipos=None):
    detalhes = {}
    exportacao.gravar_planilha(caminho, colunas, [linhas], 1000, tipos, grafico=tipo, titulo_grafico="Teste",
                               detalhes=detalhes, sobre=lambda n: [("Gráfico", detalhes.get("grafico", ""))])
    with zipfile.ZipFile(caminho) as z:
        nomes = z.namelist()
        grafico = z.read("xl/charts/chart1.xml").decode() if "xl/charts/chart1.xml" in nomes else ""
        livro = z.read("xl/workbook.xml").decode()
    return detalhes.get("grafico", ""), grafico, livro, nomes


def test_grafico_de_colunas_abre_primeiro_e_usa_as_primeiras_linhas(tmp_path):
    linhas = [[f"Produto {i}", 100.0 - i] for i in range(50)]
    texto, grafico, livro, nomes = _grafico(tmp_path / "g.xlsx", "colunas", ["Produto", "Valor"], linhas)
    pontos = exportacao.MAX_PONTOS["colunas"]
    assert texto == f"colunas de Valor por Produto, com as primeiras {pontos} das 50 linhas"
    assert any(n.startswith("xl/chartsheets/") for n in nomes) and "<c:barChart>" in grafico
    assert f"Consulta!$B$2:$B${pontos + 1}" in grafico and "Teste" in grafico
    assert livro.index('name="Consulta"') < livro.index('name="Gráfico"') < livro.index('name="Sobre"')
    assert 'activeTab="1"' in livro  # abre na aba do gráfico


def test_serie_de_escala_diferente_vai_para_o_eixo_da_direita(tmp_path):
    """Valor em milhares e quantidade em unidades: a quantidade vira linha no segundo eixo."""
    linhas = [[f"P{i}", 50000.0 + i, 3 + i] for i in range(5)]
    texto, grafico, _, _ = _grafico(tmp_path / "g.xlsx", "colunas", ["Produto", "Valor", "Quantidade"], linhas)
    assert texto.startswith("colunas de Valor, Quantidade por Produto")
    assert "<c:barChart>" in grafico and "<c:lineChart>" in grafico and grafico.count("<c:valAx>") == 2


def test_barras_deixa_de_fora_a_serie_de_escala_diferente(tmp_path):
    linhas = [[f"P{i}", 50000.0 + i, 3 + i, 40000.0] for i in range(5)]
    texto, grafico, _, _ = _grafico(tmp_path / "g.xlsx", "barras", ["Produto", "Valor", "Quantidade", "Custo"],
                                    linhas)
    assert texto == "barras de Valor, Custo por Produto, com as 5 linhas"
    assert "<c:lineChart>" not in grafico


def test_pizza_usa_so_a_primeira_serie_e_apaga_rotulos_das_fatias_pequenas(tmp_path):
    linhas = [["A", 900.0, 1], ["B", 80.0, 2], ["C", 10.0, 3], ["D", 10.0, 4]]
    texto, grafico, _, _ = _grafico(tmp_path / "g.xlsx", "pizza", ["Vendedor", "Valor", "Pedidos"], linhas)
    assert texto == "pizza de Valor por Vendedor, com as 4 linhas"
    assert "<c:pieChart>" in grafico and grafico.count("<c:ser>") == 1
    assert grafico.count("<c:delete val=\"1\"/>") >= 2  # C e D (1% cada) sem rótulo


def test_rotulos_pizza():
    assert exportacao._rotulos_pizza([97.0, 2.0, 1.0]) == [None, {"delete": True}, {"delete": True}]
    assert exportacao._rotulos_pizza([0.0, 0.0]) == [None, None]


def test_grafico_sem_coluna_de_valor_explica(tmp_path):
    texto, grafico, livro, _ = _grafico(tmp_path / "g.xlsx", "colunas", ["Vendedor", "CodVendedor"],
                                        [["Ana", 1], ["Bia", 2]])
    assert texto.startswith("não gerado: depois da primeira coluna") and not grafico
    assert 'name="Gráfico"' not in livro


def test_grafico_sem_linhas(tmp_path):
    texto, grafico, _, _ = _grafico(tmp_path / "g.xlsx", "linha", ["Mes", "Valor"], [])
    assert texto == "não gerado: a consulta não trouxe linhas" and not grafico


def test_exportacao_com_grafico_devolve_o_resumo(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _Banco(linhas=[("Ana", decimal.Decimal("10.50")), ("Bia", decimal.Decimal("7.25"))],
                   colunas=("Nome", "Valor"))
    f = _ferramentas(banco, tmp_path, monkeypatch)
    saida = json.loads(f.exportar_consulta("SELECT Nome, Valor FROM Clientes", "vendas", "Vendas por cliente",
                                           "barras"))
    assert saida["grafico"] == "barras de Valor por Nome, com as 2 linhas"
    caminho = tmp_path / "Exportacoes" / saida["arquivo"].split("\\")[-1].split("/")[-1]
    textos = _xml(caminho, "xl/worksheets/sheet2.xml") + _xml(caminho, "xl/charts/chart1.xml")
    assert "Vendas por cliente" in textos


def test_exportacao_com_grafico_invalido_nao_consulta(tmp_path, monkeypatch, conta_ok):  # noqa: F811
    banco = _Banco()
    saida = json.loads(_ferramentas(banco, tmp_path, monkeypatch).exportar_consulta(SQL, "x", "", "radar"))
    assert saida["erro"].startswith("Gráfico inválido") and not (tmp_path / "Exportacoes").exists()
