"""Testes das perguntas prontas: formato, lista em uso, atualização vinda da CSAPI, filtro por área e aviso."""

import json
import re
from pathlib import Path

import pytest

from mcpsql import perguntas, permissoes


def _doc(versao=2, **extra):
    p = {"id": "vendas_mes", "titulo": "Vendas do mês", "categoria": "Vendas", "area": "vendas",
         "texto": "Total vendido em {periodo}.",
         "argumentos": [{"nome": "periodo", "descricao": "Mês", "padrao": "o mês atual"}]}
    p.update(extra)
    return {"versao": versao, "atualizado_em": "2026-12-21",
            "perguntas": [p, {"id": "geral", "titulo": "O que posso consultar?", "texto": "Explique."}]}


@pytest.fixture
def pastas(tmp_path):
    comum = tmp_path / "comum"
    comum.mkdir()
    padrao = tmp_path / "padrao.json"
    padrao.write_text(json.dumps(_doc(1)), encoding="utf-8")
    return comum, padrao, tmp_path / "copias", tmp_path / "aviso.json"


# ------------------------------------------------------------------ formato
def test_pacote_traz_lista_valida_com_areas_do_dicionario():
    dados = json.loads(perguntas.PADRAO.read_text(encoding="utf-8"))
    cat = perguntas.validar(dados, permissoes.carregar_areas().keys())
    assert cat.versao >= 1 and cat.perguntas


def test_analise_de_churn_nas_perguntas_prontas():
    """Resumo, painel e fila do churn: regras do ciclo, pendências, orientação de SQL e o limite de tamanho."""
    cat = perguntas.ler(perguntas.PADRAO.parent / "nao_existe", perguntas.PADRAO)
    resumo, painel, fila = (cat.ids[i] for i in ("clientes_sem_compra", "painel_churn", "fila_churn_comercial"))
    assert resumo.titulo == "Análise de churn de clientes" and not resumo.argumentos
    assert painel.categoria == "Painéis" and [a.nome for a in painel.argumentos] == ["formato"]
    assert [a.nome for a in fila.argumentos] == ["vendedor"] and "exportar_consulta" in fila.texto
    for p in (resumo, painel, fila):
        assert p.area == "vendas" and len(p.texto) <= perguntas.MAX_TEXTO
        for trecho in ("1,5×", "30/60/90", "CnsaReceberAberto", "NomeMotivoDevolucao", "CodClienteOrcamento",
                       "MAX(CASE WHEN n=1..3)", "STRING_AGG", "refaça sem ela e avise"):
            assert trecho in p.texto, (p.id, trecho)
    assert "pdf=true" in painel.texto and "Salvar como PDF" in painel.texto
    # aceitar o painel ou a planilha oferecidos no fim do resumo leva ao roteiro deles (regras próprias)
    assert "siga o texto da pergunta pronta painel_churn ou fila_churn_comercial" in resumo.texto
    # várias empresas: os três roteiros agrupam por empresa e cliente, para os números baterem entre si
    for p in (resumo, painel, fila):
        assert "por CodEmpresa e CodCliente" in p.texto, p.id
    assert "NomeVendedor LIKE): CodEmpresa, CodCliente, cliente," in fila.texto
    # a fila do painel traz também os inativos, depois de risco alto e alerta
    assert "fila de contato (até 50, na ordem risco alto, alerta, inativo;" in painel.texto
    # painel que se explica: rótulo claro, exemplo fictício em cada parte e legenda dos estágios
    for trecho in ('"Clientes que compraram em 12 meses"', "exemplo fictício", "legenda: cada estágio",
                   'ciclo normal (dias; sem histórico: "faixa fixa")',
                   # duas linhas de cartões: os clientes no ciclo entram, e a soma dos estágios fecha com a base
                   "2 painéis de cartões, mesma consulta", "no ciclo, alerta, risco alto, inativos",
                   "Receita mensal (total, em risco, perdida, churn de receita %)",
                   # bases com várias empresas: a fila começa pela empresa e pelo código do cliente
                   "com CodEmpresa, CodCliente, cliente, vendedor,"):
        assert trecho in painel.texto, trecho
    assert "{" not in painel.montar({}) and "navegador" in painel.montar({})
    # receita (complemento dos três): líquida, média mensal de 24 meses, compra única à parte, uma consulta por vez
    for p in (resumo, painel, fila):
        comp = p.complemento
        assert comp and len(comp) <= perguntas.MAX_COMPLEMENTO and comp in p.montar({"vendedor": "todos"}), p.id
        for trecho in ("valem sobre o texto acima", "vendas ('V') − devoluções ('D') dos últimos 24 meses",
                       "não a venda de um mês", "os 12 meses só escolhem quem entra", "= 18 meses = R$ 1.000 por mês",
                       "Compra única (1 dia de compra em 24 meses)", "fora da receita mensal total, em risco e perdida",
                       "soma da receita mensal dos recorrentes", "uma de cada vez, nunca em paralelo"):
            assert trecho in comp, (p.id, trecho)
    for trecho in ("5 cartões: total, em risco, perdida, churn de receita % e \"Compra única\"",
                   "Legenda e cartões com o mesmo texto e o período", "= R$ 1.800 por mês", "= R$ 3.500",
                   "'compra única' na receita mensal"):
        assert trecho in painel.complemento, trecho
    assert "a compra única vem numa linha à parte" in resumo.complemento
    assert "a régua mostra 'compra única'" in fila.complemento


def test_pacote_traz_data_e_hora_da_ultima_mudanca():
    dados = json.loads(perguntas.PADRAO.read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", dados.get("atualizado_em") or "")


def test_validar_aceita_e_usa_categoria_geral():
    cat = perguntas.validar(_doc())
    assert cat.versao == 2 and cat.pergunta("geral").categoria == "Geral"


@pytest.mark.parametrize("mudar, trecho", [
    (lambda d: d.update(versao=0), "versao"),
    (lambda d: d.update(versao=True), "versao"),
    (lambda d: d.update(perguntas={}), "lista"),
    (lambda d: d["perguntas"][1].update(id="vendas_mes"), "repetido"),
    (lambda d: d["perguntas"][0].update(id="Vendas Mês"), "minúsculas"),
    (lambda d: d["perguntas"][0].update(titulo="x" * 81), "80"),
    (lambda d: d["perguntas"][0].update(texto=""), "vazio"),
    (lambda d: d["perguntas"][0].update(texto="Vendas em {mes}."), "{mes}"),
    (lambda d: d["perguntas"][0].update(texto="Vendas do mês."), "não aparece"),
    (lambda d: d["perguntas"][0].update(argumentos=[{"nome": "a"}] * 6), "até 5"),
    (lambda d: d.update(perguntas=[{"id": f"p{i}", "titulo": "t", "texto": "x"} for i in range(201)]), "200"),
])
def test_validar_recusa_fora_do_formato(mudar, trecho):
    dados = _doc()
    mudar(dados)
    with pytest.raises(perguntas.PerguntasInvalidas, match=None) as e:
        perguntas.validar(dados)
    assert trecho in str(e.value)


def test_area_desconhecida_so_e_recusada_na_publicacao():
    dados = _doc(area="nao_existe")
    perguntas.validar(dados)  # no MCP: aceita e esconde
    with pytest.raises(perguntas.PerguntasInvalidas, match="nao_existe"):
        perguntas.validar(dados, areas={"vendas"})


def test_montar_troca_argumentos_e_usa_padrao():
    p = perguntas.validar(_doc()).pergunta("vendas_mes")
    assert p.montar({"periodo": "11/2026"}) == "Total vendido em 11/2026."
    assert p.montar({}) == "Total vendido em o mês atual."
    assert p.resumo() == "Total vendido em periodo."


def test_complemento_continua_o_texto_so_nas_versoes_novas():
    dados = _doc(complemento="Explicação longa, sem marcadores.")
    p = perguntas.validar(dados).pergunta("vendas_mes")
    assert p.texto == "Total vendido em {periodo}."  # o texto continua sozinho (é o que as versões antigas usam)
    assert p.texto_inteiro == "Total vendido em {periodo}.\n\nExplicação longa, sem marcadores."
    assert p.montar({"periodo": "11/2026"}) == "Total vendido em 11/2026.\n\nExplicação longa, sem marcadores."
    assert p.resumo() == "Total vendido em periodo."
    sem = perguntas.validar(_doc()).pergunta("vendas_mes")
    assert sem.complemento == "" and sem.texto_inteiro == sem.texto


@pytest.mark.parametrize("complemento, trecho", [
    ("x" * (perguntas.MAX_COMPLEMENTO + 1), "complemento"),
    ("Use {periodo} aqui.", "não use {marcadores}"),
    (123, "complemento"),
])
def test_complemento_fora_do_formato(complemento, trecho):
    with pytest.raises(perguntas.PerguntasInvalidas) as e:
        perguntas.validar(_doc(complemento=complemento))
    assert trecho in str(e.value)


def test_montar_exige_argumento_obrigatorio():
    p = perguntas.validar(_doc(argumentos=[{"nome": "periodo", "obrigatorio": True}])).pergunta("vendas_mes")
    with pytest.raises(ValueError, match="periodo"):
        p.montar({"periodo": " "})


# ------------------------------------------------------------------ lista em uso
def test_ler_usa_a_de_versao_maior(pastas):
    comum, padrao, _, _ = pastas
    assert perguntas.ler(comum, padrao).versao == 1  # sem arquivo na pasta comum: a do pacote
    (comum / perguntas.ARQUIVO).write_text(json.dumps(_doc(5)), encoding="utf-8")
    assert perguntas.ler(comum, padrao).versao == 5
    padrao.write_text(json.dumps(_doc(9)), encoding="utf-8")  # pacote mais novo que a pasta comum
    assert perguntas.ler(comum, padrao).versao == 9


def test_ler_ignora_arquivo_invalido(pastas):
    comum, padrao, _, _ = pastas
    (comum / perguntas.ARQUIVO).write_text("{nao e json", encoding="utf-8")
    assert perguntas.ler(comum, padrao).versao == 1
    padrao.write_text("[]", encoding="utf-8")
    assert perguntas.ler(comum, padrao) == perguntas.VAZIO


# ------------------------------------------------------------------ atualização vinda da CSAPI
def test_atualizacao_grava_e_guarda_copia(pastas):
    comum, padrao, copias, _ = pastas
    destino = comum / perguntas.ARQUIVO
    destino.write_text(json.dumps(_doc(2)), encoding="utf-8")
    nota = perguntas.aplicar_atualizacao({"versao": 3, "conteudo": _doc(3)}, comum, copias, padrao)
    assert nota == "versão 3 gravada (2 perguntas)"
    assert json.loads(destino.read_text(encoding="utf-8"))["versao"] == 3
    (copia,) = copias.glob("perguntas_*.json")
    assert json.loads(copia.read_text(encoding="utf-8"))["versao"] == 2


def test_atualizacao_aceita_conteudo_em_texto_e_cria_o_arquivo(pastas):
    comum, padrao, copias, _ = pastas
    nota = perguntas.aplicar_atualizacao({"versao": 4, "conteudo": json.dumps(_doc(4))}, comum, copias, padrao)
    assert "gravada" in nota and perguntas.ler(comum, padrao).versao == 4


def test_atualizacao_ignora_versao_igual_ou_menor(pastas):
    comum, padrao, copias, _ = pastas
    (comum / perguntas.ARQUIVO).write_text(json.dumps(_doc(3)), encoding="utf-8")
    assert perguntas.aplicar_atualizacao({"versao": 3, "conteudo": _doc(3)}, comum, copias, padrao) == ""
    assert perguntas.aplicar_atualizacao({"versao": 2, "conteudo": _doc(2)}, comum, copias, padrao) == ""
    assert not copias.exists()


def test_atualizacao_invalida_e_recusada_sem_mexer_no_arquivo(pastas):
    comum, padrao, copias, _ = pastas
    destino = comum / perguntas.ARQUIVO
    destino.write_text(json.dumps(_doc(2)), encoding="utf-8")
    ruim = _doc(3)
    ruim["perguntas"][0]["texto"] = ""
    assert perguntas.aplicar_atualizacao({"versao": 3, "conteudo": ruim}, comum, copias, padrao).startswith("lista recusada")
    assert perguntas.aplicar_atualizacao({"versao": 7, "conteudo": _doc(3)}, comum, copias, padrao).startswith("lista recusada")
    assert perguntas.aplicar_atualizacao("lixo", comum, copias, padrao).startswith("lista recusada")
    assert json.loads(destino.read_text(encoding="utf-8"))["versao"] == 2


def test_atualizacao_vazia_nao_faz_nada(pastas):
    comum, padrao, copias, _ = pastas
    assert perguntas.aplicar_atualizacao(None, comum, copias, padrao) == ""


def test_copias_ficam_nas_mais_novas(pastas):
    comum, padrao, copias, _ = pastas
    (comum / perguntas.ARQUIVO).write_text(json.dumps(_doc(2)), encoding="utf-8")
    for v in range(3, 11):
        assert "gravada" in perguntas.aplicar_atualizacao({"versao": v, "conteudo": _doc(v)}, comum, copias, padrao)
    assert len(list(copias.glob("perguntas_*.json"))) == perguntas.MAX_COPIAS


# ------------------------------------------------------------------ filtro e aviso
def test_liberadas_esconde_area_bloqueada_e_desconhecida():
    cat = perguntas.validar({"versao": 1, "perguntas": [
        {"id": "a", "titulo": "A", "texto": "a", "area": "vendas"},
        {"id": "b", "titulo": "B", "texto": "b", "area": "contas_receber"},
        {"id": "c", "titulo": "C", "texto": "c", "area": "sumiu"},
        {"id": "d", "titulo": "D", "texto": "d"}]})
    ids = [p.id for p in perguntas.liberadas(cat, {"vendas", "contas_receber"}, {"contas_receber"})]
    assert ids == ["a", "d"]


def test_aviso_uma_vez_por_processo_e_nunca_na_lista_da_instalacao(pastas):
    comum, padrao, copias, aviso = pastas
    acomp = perguntas.Acompanhamento(comum, aviso, padrao)
    assert acomp.catalogo.versao == 1 and acomp.aviso() == ""  # primeira vez do usuário: sem aviso
    # a lista da instalação também não é repetida pelos outros processos
    assert perguntas.Acompanhamento(comum, aviso, padrao).aviso() == ""
    assert not acomp.atualizar()
    perguntas.aplicar_atualizacao({"versao": 2, "conteudo": _doc(2)}, comum, copias, padrao)
    assert acomp.atualizar() and acomp.catalogo.versao == 2
    texto = acomp.aviso()
    assert "versão 2" in texto and "2 perguntas" in texto
    assert acomp.aviso() == ""  # o mesmo processo não repete


def test_aviso_repetido_por_outro_processo_so_nas_24_horas(pastas):
    """A primeira resposta pode ter ido para uma conversa em segundo plano (tarefa agendada): cada outro processo
    (perfil ou aplicativo) repete o aviso uma vez, até 24 horas depois da atualização."""
    from datetime import datetime, timedelta
    comum, padrao, copias, aviso = pastas
    perguntas.Acompanhamento(comum, aviso, padrao)  # instalação: versão 1 marcada sem aviso
    perguntas.aplicar_atualizacao({"versao": 2, "conteudo": _doc(2)}, comum, copias, padrao)
    inicio = datetime(2026, 12, 23, 14, 52, 35)
    agendada = perguntas.Acompanhamento(comum, aviso, padrao)
    assert "versão 2" in agendada.aviso(inicio)  # consumido pela tarefa agendada
    conversa = perguntas.Acompanhamento(comum, aviso, padrao)
    assert "versão 2" in conversa.aviso(inicio + timedelta(minutes=5))  # o usuário ainda recebe
    assert conversa.aviso(inicio + timedelta(minutes=6)) == ""
    assert perguntas.Acompanhamento(comum, aviso, padrao).aviso(inicio + timedelta(hours=25)) == ""


def test_registro_de_aviso_antigo_sem_data_nao_repete(pastas):
    comum, padrao, copias, aviso = pastas
    aviso.write_text(json.dumps({"versao_avisada": 1}), encoding="utf-8")  # formato das versões anteriores
    assert perguntas.Acompanhamento(comum, aviso, padrao).aviso() == ""
    aviso.write_text(json.dumps({"versao_avisada": 1, "avisado_em": "não é data"}), encoding="utf-8")
    assert perguntas.Acompanhamento(comum, aviso, padrao).aviso() == ""


def test_acompanhamento_nao_volta_para_versao_menor(pastas):
    comum, padrao, copias, aviso = pastas
    (comum / perguntas.ARQUIVO).write_text(json.dumps(_doc(5)), encoding="utf-8")
    acomp = perguntas.Acompanhamento(comum, aviso, padrao)
    (comum / perguntas.ARQUIVO).write_text("{gravando", encoding="utf-8")  # leitura no meio de uma gravação
    assert not acomp.atualizar() and acomp.catalogo.versao == 5


# ------------------------------------------------------------------ segmentos
def _doc_segmentos(**extra):
    d = {"versao": 1,
         "segmentos": {"auto_pecas": {"nome": "Auto peças", "orientacao": "Aplicação e equivalentes."},
                       "comercio_varejista": {"nome": "Comércio varejista"}},
         "perguntas": [{"id": "geral", "titulo": "G", "texto": "g"},
                       {"id": "pecas", "titulo": "P", "texto": "p", "segmentos": ["auto_pecas"]},
                       {"id": "varejo", "titulo": "V", "texto": "v", "segmentos": ["comercio_varejista"]},
                       {"id": "pecas_receber", "titulo": "PR", "texto": "pr", "area": "contas_receber",
                        "segmentos": ["auto_pecas", "comercio_varejista"]}]}
    d.update(extra)
    return d


def test_segmentos_validados_e_descritos():
    cat = perguntas.validar(_doc_segmentos())
    assert cat.segmento("auto_pecas").orientacao == "Aplicação e equivalentes."
    assert cat.segmento("comercio_varejista").orientacao == "" and cat.segmento("papelaria") is None
    assert cat.pergunta("pecas").segmentos == ("auto_pecas",) and cat.pergunta("geral").segmentos == ()


@pytest.mark.parametrize("mudar, trecho", [
    (lambda d: d["perguntas"][1].update(segmentos=["papelaria"]), "não está descrito"),
    (lambda d: d["perguntas"][1].update(segmentos=[]), "lista vazia"),
    (lambda d: d["perguntas"][1].update(segmentos="auto_pecas"), "lista de chaves"),
    (lambda d: d["perguntas"][1].update(segmentos=["auto_pecas", "auto_pecas"]), "repetido"),
    (lambda d: d["segmentos"].update({"Auto Peças": {"nome": "x"}}), "letras minúsculas"),
    (lambda d: d["segmentos"].update({"papelaria": {"orientacao": "x"}}), "segmentos.papelaria.nome"),
    (lambda d: d["segmentos"].update({"papelaria": "Papelaria"}), "precisa ser um objeto"),
    (lambda d: d.update(segmentos=["auto_pecas"]), "precisa ser um objeto"),
    (lambda d: d["segmentos"]["auto_pecas"].update(orientacao="x" * 1300), "até 1200"),
])
def test_segmentos_fora_do_formato(mudar, trecho):
    d = _doc_segmentos()
    mudar(d)
    with pytest.raises(perguntas.PerguntasInvalidas, match=trecho):
        perguntas.validar(d)


def test_segmento_desconhecido_so_e_recusado_na_publicacao():
    assert perguntas.validar(_doc_segmentos())  # no MCP só o formato
    with pytest.raises(perguntas.PerguntasInvalidas, match="não existe no CSLicenca"):
        perguntas.validar(_doc_segmentos(), chaves_segmento={"auto_pecas"})


def test_liberadas_por_segmento_com_as_do_ramo_primeiro():
    cat = perguntas.validar(_doc_segmentos())
    areas = {"contas_receber"}
    assert [p.id for p in perguntas.liberadas(cat, areas, ())] == ["geral"]
    assert [p.id for p in perguntas.liberadas(cat, areas, (), ["auto_pecas"])] == ["pecas", "pecas_receber", "geral"]
    # a área bloqueada continua valendo para as perguntas do segmento
    assert [p.id for p in perguntas.liberadas(cat, areas, areas, ["comercio_varejista"])] == ["varejo", "geral"]


def test_segmento_ceosoftware_ve_todas_mas_respeita_as_areas():
    cat = perguntas.validar(_doc_segmentos())
    areas = {"contas_receber"}
    todas = [p.id for p in perguntas.liberadas(cat, areas, (), [perguntas.SEGMENTO_TODOS])]
    assert sorted(todas) == sorted(p.id for p in cat.perguntas)
    # área bloqueada no ERP continua escondida, mesmo para a CEOSoftware
    vistas = [p.id for p in perguntas.liberadas(cat, areas, areas, [perguntas.SEGMENTO_TODOS])]
    assert "pecas_receber" not in vistas and "geral" in vistas


def test_segmentos_do_cliente_na_ordem_da_licenca():
    cat = perguntas.validar(_doc_segmentos())
    nomes = [s.nome for s in perguntas.segmentos_do_cliente(cat, ["comercio_varejista", "industria", "auto_pecas"])]
    assert nomes == ["Comércio varejista", "Auto peças"]
