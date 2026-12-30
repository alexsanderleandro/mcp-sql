"""
Exportação do resultado completo de uma consulta para uma planilha do Excel (.xlsx)
===================================================================================

O consultar_sql devolve à IA no máximo `max_linhas` (500): uma lista de produtos com 32 mil linhas não cabe
na conversa, e trazê-la em partes gastaria o plano de IA do usuário e o limite diário. Quando o resultado
passa do limite, a IA explica isso ao usuário e oferece a exportação; com a confirmação dele, chama o
exportar_consulta, que grava TODAS as linhas numa planilha no computador do usuário.

  - As linhas não passam pela IA: não gastam tokens nem vão para o provedor (só uma amostra de 3 linhas).
  - Mesmas proteções do consultar_sql: validação, filtro de empresa, colunas sensíveis e CPF/CNPJ/e-mail
    mascarados (o mascaramento fica no servidor, que entrega aqui os valores já tratados).
  - Só o nome do arquivo vem da IA, e ele é limpo (sem pasta, sem caracteres especiais): a pasta é sempre
    Documentos\\CEOSoftware\\Exportacoes do usuário do Windows.
  - Texto é gravado sempre como texto: um valor do banco começando com '=' nunca vira fórmula.
  - Teto por arquivo: `max_linhas_exportacao` das regras seladas (padrão 100.000; 0 desliga a exportação).
  - Colunas de valor (decimal ou float no banco) saem com separador de milhar e casas decimais; códigos e outros
    inteiros ficam sem formatação, para um código 12345 não virar "12.345".
  - Aba "Sobre": o que a planilha contém, quando foi gerada, de onde vieram os dados e a consulta usada, para quem
    receber o arquivo saber o que está vendo.
  - Aviso da LGPD (RODAPE_LGPD) no rodapé de impressão de todas as abas (imagem, pelo limite de 255 caracteres do
    rodapé do Excel) e escrito em fonte 7 itálica abaixo dos dados e no fim da aba Sobre.
  - Gráfico opcional (colunas, barras, linha ou pizza), numa aba "Gráfico" que abre primeiro: a primeira coluna da
    consulta é o rótulo (produto, mês, vendedor) e as colunas de valor seguintes viram as séries. Códigos (Cod*,
    Num*, Id*) não viram série. O gráfico usa as primeiras linhas (MAX_PONTOS por tipo): a consulta deve vir
    ordenada pelo que precisa aparecer.
"""

from __future__ import annotations

import datetime as dt
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

LIMITE_EXCEL = 1_048_575          # linhas de dados numa planilha (fora o cabeçalho)
MAX_TEXTO_CELULA = 32_000         # o Excel aceita até 32.767 caracteres numa célula
MAX_NOME = 60
NUMERO_EXATO = 10 ** 15           # inteiros maiores perdem dígitos no Excel: vão como texto
FORMATO_VALOR = "#,##0.00##"      # 2 a 4 casas; o Excel mostra no padrão do Windows (1.234,56 no Brasil)
DECIMAL = "decimal"               # tipo de coluna que recebe FORMATO_VALOR
SUBPASTA = Path("CEOSoftware") / "Exportacoes"
_DOCUMENTOS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"  # FOLDERID_Documents

# Gráfico: nome aceito na ferramenta → tipo do xlsxwriter, e quantas linhas cabem legíveis em cada tipo.
GRAFICOS = {"colunas": "column", "barras": "bar", "linha": "line", "pizza": "pie"}
MAX_PONTOS = {"colunas": 20, "barras": 25, "linha": 400, "pizza": 10}
FATIA_SEM_ROTULO = 0.03           # na pizza, fatia com menos de 3% fica sem rótulo (continua na legenda)
MAX_SERIES = 4                    # colunas de valor num gráfico (pizza: só a primeira)
ESCALA_DIFERENTE = 10             # série 10x maior ou menor que a primeira vai para o eixo da direita
PREFIXOS_CODIGO = ("cod", "num", "id", "seq", "ordem", "item")  # números que são códigos, não valores
# Aviso da LGPD: vai no rodapé de todo arquivo que o usuário pode baixar (planilha, dashboard HTML e PDF), em
# fonte 7, itálico e centralizado. O Excel limita o rodapé a 255 caracteres e o texto tem 287: na planilha o
# rodapé é a imagem RODAPE_LGPD_IMAGEM (gerada por ferramentas/gerar_rodape_lgpd.py) e o texto também aparece
# escrito, abaixo dos dados e na aba Sobre.
RODAPE_LGPD = ("Este relatório contém dados pessoais protegidos pela Lei n.º 13.709/18, cuja captação se deu de modo "
               "expressamente consentido, portanto, o acesso de qualquer pessoa sem autorização a este documento "
               "configurará violação legal, sujeitando o autor do fato à responsabilização civil e penal.")
RODAPE_LGPD_IMAGEM = Path(__file__).with_name("rodape_lgpd.png")
LARGURA_PADRAO = 8.43             # largura de coluna padrão do Excel
LARGURA_AVISO = 100               # o aviso escrito ocupa colunas que somem pelo menos esta largura...
MAX_COLUNAS_AVISO = 12            # ...sem passar de tantas colunas
CARACTERES_FONTE_7 = 1.5          # caracteres em fonte 7 por unidade de largura de coluna (aproximado)
_SINONIMOS_GRAFICO = {"coluna": "colunas", "barra": "barras", "linhas": "linha", "pizzas": "pizza",
                      "torta": "pizza", "setores": "pizza"}


class PlanilhaExcedeu(Exception):
    """O resultado passou do teto de linhas da exportação (o arquivo parcial é apagado)."""


def pasta_documentos() -> Path:
    """Pasta Documentos do usuário do Windows (também quando redirecionada para a rede ou o OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            class _GUID(ctypes.Structure):
                """Estrutura GUID do Windows (ctypes), usada só para chamar SHGetKnownFolderPath."""
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                            ("Data4", ctypes.c_ubyte * 8)]

            u = uuid.UUID(_DOCUMENTOS)
            guid = _GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            caminho = ctypes.c_wchar_p()
            shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
            if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(caminho)) == 0:
                try:
                    return Path(caminho.value)
                finally:
                    ole32.CoTaskMemFree(caminho)
        except (OSError, AttributeError, ValueError):
            pass
    return Path(os.path.expanduser("~")) / "Documents"


def pasta_exportacoes() -> Path:
    """Documentos\\CEOSoftware\\Exportacoes do usuário."""
    return pasta_documentos() / SUBPASTA


def nome_seguro(nome: Any) -> str:
    """Nome de arquivo sem pasta, extensão nem caracteres especiais (letras com acento, números, espaço,
    '-' e '_'); vazio vira 'consulta'."""
    texto = Path(str(nome or "")).name  # descarta qualquer pasta que a IA tenha posto no nome
    texto = re.sub(r"\.(xlsx?|html?)$", "", texto, flags=re.IGNORECASE)
    texto = re.sub(r"[^\w\- ]+", "_", texto, flags=re.UNICODE)
    texto = re.sub(r"[_ ]{2,}", "_", texto).strip(" _-.")
    return texto[:MAX_NOME].strip(" _-") or "consulta"


def caminho_novo(pasta: Path, nome: Any, agora: Optional[dt.datetime] = None, extensao: str = ".xlsx") -> Path:
    """pasta/<nome>_AAAAMMDD_HHMMSS<extensao> (.xlsx por padrão), sem sobrescrever um arquivo que já existe."""
    carimbo = (agora or dt.datetime.now()).strftime("%Y%m%d_%H%M%S")
    base = f"{nome_seguro(nome)}_{carimbo}"
    caminho = pasta / f"{base}{extensao}"
    n = 2
    while caminho.exists():
        caminho = pasta / f"{base}_{n}{extensao}"
        n += 1
    return caminho


def _largura(valor: Any) -> int:
    """Largura aproximada da coluna para o valor."""
    if isinstance(valor, dt.datetime):
        return 17
    if isinstance(valor, dt.date):
        return 11
    return min(len(str(valor)) if valor is not None else 0, 60)


def tipo_coluna(tipo_banco: Any) -> Optional[str]:
    """DECIMAL para colunas decimal/numeric/money/float (type_code do cursor.description do pyodbc); None para o
    resto (inteiros, textos, datas)."""
    import decimal
    return DECIMAL if tipo_banco in (decimal.Decimal, float) else None


def tipo_grafico(valor: Any) -> Optional[str]:
    """Nome do gráfico pedido, normalizado ('colunas', 'barras', 'linha' ou 'pizza'); vazio → None.
    Levanta ValueError com os nomes aceitos se o valor não for nenhum deles."""
    texto = str(valor or "").strip().lower()
    if not texto or texto in ("nenhum", "sem", "nao", "não"):
        return None
    texto = _SINONIMOS_GRAFICO.get(texto, texto)
    if texto not in GRAFICOS:
        raise ValueError(f"grafico deve ser {', '.join(GRAFICOS)} ou vazio.")
    return texto


def _eh_codigo(nome: str) -> bool:
    """Nome de coluna de código ou número de documento (CodProduto, NumNota, IdCliente), que não vira série."""
    return str(nome).lower().startswith(PREFIXOS_CODIGO)


def colunas_de_valor(colunas: Sequence[str], tipos: Optional[Sequence[Optional[str]]],
                     amostra: Sequence[Sequence[Any]]) -> List[int]:
    """Índices das colunas que viram séries do gráfico: depois da primeira (o rótulo), as de valor (DECIMAL) ou
    só com números na `amostra`, menos as de código; no máximo MAX_SERIES."""
    saida = []
    for i in range(1, len(colunas)):
        if _eh_codigo(colunas[i]):
            continue
        valores = [linha[i] for linha in amostra if i < len(linha) and linha[i] is not None]
        decimal_ = bool(tipos) and i < len(tipos) and tipos[i] == DECIMAL
        numerica = bool(valores) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in valores)
        if decimal_ or numerica:
            saida.append(i)
    return saida[:MAX_SERIES]


def _escala_diferente(maximo: float, referencia: float) -> bool:
    """A série com este `maximo` não cabe legível no eixo da série de `referencia` (10x maior ou menor)."""
    if not maximo or not referencia:
        return False
    razao = maximo / referencia
    return razao >= ESCALA_DIFERENTE or razao <= 1 / ESCALA_DIFERENTE


def _rotulos_pizza(fatias: Sequence[float]) -> List[Optional[Dict[str, bool]]]:
    """Rótulos por fatia da pizza: os das fatias com menos de FATIA_SEM_ROTULO do total são apagados, para não se
    amontoarem (o nome continua na legenda)."""
    soma = sum(v for v in fatias if v > 0)
    return [{"delete": True} if soma and v / soma < FATIA_SEM_ROTULO else None for v in fatias]


def _gravar_grafico(livro: Any, tipo: str, colunas: Sequence[str], series: Sequence[int], total: int,
                    titulo: str, maximos: Optional[Dict[int, float]] = None,
                    fatias: Sequence[float] = ()) -> Tuple[int, List[int]]:
    """Aba "Gráfico" (aberta primeiro) com as primeiras linhas da aba Consulta. Devolve quantas linhas entraram e as
    séries usadas.

    Escalas: com `maximos` (maior valor de cada série nas linhas do gráfico), a série 10x maior ou menor que a primeira
    vai para o eixo da direita (em colunas, como linha sobre as colunas); em barras ela fica de fora, porque barras
    horizontais não têm um segundo eixo legível. `fatias`: valores da pizza, para apagar os rótulos das pequenas."""
    maximos = maximos or {}
    pontos = min(total, MAX_PONTOS[tipo])
    if tipo == "pizza":
        series = list(series[:1])
    referencia = maximos.get(series[0], 0)
    diferentes = [i for i in series[1:] if _escala_diferente(maximos.get(i, 0), referencia)]
    if tipo == "barras":
        series, diferentes = [i for i in series if i not in diferentes], []
    grafico = livro.add_chart({"type": GRAFICOS[tipo]})
    extra = livro.add_chart({"type": "line"}) if tipo == "colunas" and diferentes else None
    for i in series:
        serie: Dict[str, Any] = {"name": ["Consulta", 0, i], "categories": ["Consulta", 1, 0, pontos, 0],
                                 "values": ["Consulta", 1, i, pontos, i]}
        if tipo == "pizza":
            serie["data_labels"] = {"percentage": True, "position": "best_fit", "leader_lines": True,
                                    "custom": _rotulos_pizza(fatias)}
        elif tipo == "linha" and pontos <= 60:
            serie["marker"] = {"type": "circle", "size": 5}
        if i in diferentes:
            serie["y2_axis"] = True
            if extra is not None:
                serie["marker"] = {"type": "circle", "size": 5}
                extra.add_series(serie)
                continue
        grafico.add_series(serie)
    if extra is not None:
        grafico.combine(extra)
    grafico.set_title({"name": titulo[:120] or str(colunas[series[0]]), "name_font": {"size": 13}})
    if tipo == "pizza":
        grafico.set_legend({"position": "right"})
    else:
        eixo_valor = {"num_format": "#,##0", "major_gridlines": {"visible": True, "line": {"color": "#D9D9D9"}}}
        if tipo == "barras":  # barras horizontais: o primeiro item em cima, como na consulta
            grafico.set_x_axis(eixo_valor)
            grafico.set_y_axis({"reverse": True})
        else:
            grafico.set_y_axis(eixo_valor)
        if diferentes:
            (extra or grafico).set_y2_axis({"num_format": "#,##0"})
        grafico.set_legend({"position": "bottom"} if len(series) > 1 else {"none": True})
    aba = livro.add_chartsheet("Gráfico")
    aba.set_chart(grafico)
    _rodape_lgpd(aba)
    aba.activate()
    return pontos, list(series)


def gravar_planilha(caminho: Path, colunas: Sequence[str], lotes: Iterable[Sequence[Sequence[Any]]],
                    limite: int, tipos: Optional[Sequence[Optional[str]]] = None,
                    sobre: Optional[Callable[[int], Sequence[Tuple[str, str]]]] = None,
                    grafico: Optional[str] = None, titulo_grafico: str = "",
                    detalhes: Optional[Dict[str, str]] = None) -> int:
    """Grava cabeçalho e linhas (já mascaradas) em `caminho` e devolve o total de linhas.

    `tipos`: um por coluna (DECIMAL recebe o formato de valor). `sobre`: recebe o total de linhas e devolve as linhas
    (rótulo, valor) da aba "Sobre", gravada depois da aba dos dados.

    `grafico` (de tipo_grafico): acrescenta a aba "Gráfico" com o título `titulo_grafico`. `detalhes`, se dado,
    recebe em "grafico" o que foi feito ("colunas com as 30 linhas" ou o motivo de não haver gráfico), antes de
    `sobre` ser chamado (a aba Sobre pode citar o gráfico).

    `lotes` traz as linhas em blocos (fetchmany), para não carregar o resultado inteiro na memória. Passou de
    `limite` linhas: apaga o arquivo e levanta PlanilhaExcedeu. Grava num nome temporário e só renomeia no fim,
    para nunca deixar uma planilha pela metade com o nome final.
    """
    import xlsxwriter

    limite = min(limite, LIMITE_EXCEL)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.stem + ".parcial.xlsx")
    livro = xlsxwriter.Workbook(str(temporario), {
        "constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
        "strings_to_numbers": False})
    total = 0
    try:
        folha = livro.add_worksheet("Consulta")
        negrito = livro.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1})
        fmt_data = livro.add_format({"num_format": "dd/mm/yyyy"})
        fmt_data_hora = livro.add_format({"num_format": "dd/mm/yyyy hh:mm:ss"})
        fmt_valor = livro.add_format({"num_format": FORMATO_VALOR})
        formatos = [fmt_valor if tipos and i < len(tipos) and tipos[i] == DECIMAL else None
                    for i in range(len(colunas))]
        larguras: List[int] = [len(str(c)) for c in colunas]
        aplicadas: List[float] = [LARGURA_PADRAO] * len(colunas)
        series: List[int] = []
        maximos: Dict[int, float] = {}
        fatias: List[float] = []
        primeiro = True
        for lote in lotes:
            if primeiro:  # larguras pelo cabeçalho e pelo primeiro bloco (antes de gravar as linhas)
                if grafico:
                    series = colunas_de_valor(colunas, tipos, lote[:200])
                for linha in lote[:200]:
                    for i, v in enumerate(linha):
                        larguras[i] = max(larguras[i], _largura(v))
                for i, w in enumerate(larguras):
                    aplicadas[i] = min(max(w, 6), 60) + 2
                    folha.set_column(i, i, aplicadas[i])
                folha.write_row(0, 0, [str(c) for c in colunas], negrito)
                folha.freeze_panes(1, 0)
                primeiro = False
            for linha in lote:
                total += 1
                if total > limite:
                    raise PlanilhaExcedeu(limite)
                for i, v in enumerate(linha):
                    _gravar_celula(folha, total, i, v, fmt_data, fmt_data_hora, formatos[i] if i < len(formatos) else None)
                if series and total <= MAX_PONTOS[grafico]:
                    for i in series:
                        v = linha[i] if i < len(linha) else None
                        numero = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
                        maximos[i] = max(maximos.get(i, 0.0), abs(numero))
                        if i == series[0]:
                            fatias.append(numero)
        if primeiro:  # nenhuma linha: só o cabeçalho
            folha.write_row(0, 0, [str(c) for c in colunas], negrito)
        if colunas:
            folha.autofilter(0, 0, max(total, 1), len(colunas) - 1)
        # aviso da LGPD: escrito uma linha em branco depois dos dados (fora do filtro) e no rodapé de impressão
        _aviso_lgpd(livro, folha, max(total, 1) + 2, aplicadas)
        _rodape_lgpd(folha)
        if grafico:
            if not total:
                texto = "não gerado: a consulta não trouxe linhas"
            elif not series:
                texto = ("não gerado: depois da primeira coluna (o rótulo) não há coluna de valor; a consulta precisa "
                         "trazer o rótulo primeiro e os valores em seguida")
            else:
                pontos, usadas = _gravar_grafico(livro, grafico, colunas, series, total, titulo_grafico, maximos,
                                                 fatias)
                nomes = ", ".join(str(colunas[i]) for i in usadas)
                texto = f"{grafico} de {nomes} por {colunas[0]}, com " + (
                    f"as {pontos} linhas" if pontos == total else f"as primeiras {pontos} das {total} linhas")
            if detalhes is not None:
                detalhes["grafico"] = texto
        if sobre is not None:
            _gravar_sobre(livro, sobre(total))
        livro.close()
    except BaseException:
        try:
            livro.close()
        except Exception:
            pass
        temporario.unlink(missing_ok=True)
        raise
    os.replace(temporario, caminho)
    return total


def _gravar_sobre(livro: Any, linhas: Sequence[Tuple[str, str]]) -> None:
    """Aba "Sobre": rótulo em negrito e valor como texto (nunca fórmula), com quebra de linha."""
    folha = livro.add_worksheet("Sobre")
    rotulo = livro.add_format({"bold": True, "valign": "top"})
    valor = livro.add_format({"text_wrap": True, "valign": "top"})
    folha.set_column(0, 0, 22)
    folha.set_column(1, 1, 100)
    for i, (r, v) in enumerate(linhas):
        folha.write_string(i, 0, str(r), rotulo)
        folha.write_string(i, 1, str(v)[:MAX_TEXTO_CELULA], valor)
    _aviso_lgpd(livro, folha, len(linhas) + 1, [22, 100])
    _rodape_lgpd(folha)


def _rodape_lgpd(aba: Any) -> None:
    """Rodapé de impressão da aba (planilha ou gráfico) com o aviso da LGPD, centralizado em todas as páginas.

    É a imagem RODAPE_LGPD_IMAGEM porque o Excel limita o texto do rodapé a 255 caracteres e o aviso tem 287. Sem a
    imagem (pacote incompleto), a planilha sai sem esse rodapé, mas com o aviso escrito na aba (_aviso_lgpd).
    """
    if RODAPE_LGPD_IMAGEM.is_file():
        aba.set_footer("&C&G", {"image_center": str(RODAPE_LGPD_IMAGEM)})


def _aviso_lgpd(livro: Any, folha: Any, linha: int, larguras: Sequence[float]) -> None:
    """Escreve o aviso da LGPD na `linha` da aba, em fonte 7 itálica, centralizado e com quebra de linha.

    Mescla as colunas da aba (e mais algumas vazias, se elas forem estreitas) para o texto caber em poucas linhas,
    e ajusta a altura da linha ao número de linhas que o texto ocupa.
    """
    fmt = livro.add_format({"italic": True, "font_size": 7, "align": "center", "valign": "top",
                            "text_wrap": True, "font_color": "#404040"})
    larguras = list(larguras) or [LARGURA_PADRAO]
    while sum(larguras) < LARGURA_AVISO and len(larguras) < MAX_COLUNAS_AVISO:
        larguras.append(LARGURA_PADRAO)
    linhas = math.ceil(len(RODAPE_LGPD) / max(sum(larguras) * CARACTERES_FONTE_7, 1))
    folha.set_row(linha, min(linhas * 9.5 + 3, 409))
    if len(larguras) > 1:
        folha.merge_range(linha, 0, linha, len(larguras) - 1, RODAPE_LGPD, fmt)
    else:
        folha.write_string(linha, 0, RODAPE_LGPD, fmt)


def _gravar_celula(folha: Any, linha: int, coluna: int, v: Any, fmt_data: Any, fmt_data_hora: Any,
                   fmt_numero: Any = None) -> None:
    """Grava pelo tipo: número como número, data como data, todo o resto como texto (nunca fórmula)."""
    if v is None:
        return
    if isinstance(v, bool):
        folha.write_boolean(linha, coluna, v)
    elif isinstance(v, int) and abs(v) < NUMERO_EXATO:
        folha.write_number(linha, coluna, v, fmt_numero)
    elif isinstance(v, float) and v == v and v not in (float("inf"), float("-inf")):
        folha.write_number(linha, coluna, v, fmt_numero)
    elif isinstance(v, dt.datetime):
        folha.write_datetime(linha, coluna, v.replace(tzinfo=None), fmt_data_hora)
    elif isinstance(v, dt.date):
        folha.write_datetime(linha, coluna, dt.datetime(v.year, v.month, v.day), fmt_data)
    else:
        folha.write_string(linha, coluna, str(v)[:MAX_TEXTO_CELULA])
