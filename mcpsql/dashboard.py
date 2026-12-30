"""
Dashboards em HTML (ferramenta gerar_dashboard)
================================================
A IA descreve os painéis (cartões, gráficos e tabelas), cada um com uma consulta SELECT/WITH; o servidor roda as
consultas com as mesmas barreiras do consultar_sql e este módulo monta um arquivo HTML único, que abre no
navegador sem internet:

  - sem JavaScript e sem nada externo (Content-Security-Policy fecha tudo menos o CSS embutido);
  - gráficos em SVG gerado aqui, com dica (<title>) em cada marca e a tabela dos dados ao lado ("Ver dados");
  - todo texto que vem do banco ou da IA passa por html.escape (os dados do banco não são confiáveis);
  - destaques calculados a partir dos dados (concentração, maior e menor, média, variações, alertas);
  - visual da orientação de visualização de dados: paleta categórica validada para daltonismo (ordem fixa),
    cores de situação só nos alertas e sempre com ícone e texto, marcas finas, grade discreta, um eixo só,
    participação em barra segmentada (em vez de pizza), modo escuro do sistema e impressão em A4 paisagem.

Fluxo: validar() confere o pedido e devolve um Pedido; consultas() diz o que rodar e quantas linhas ler de
cada consulta; montar() recebe os resultados e devolve o HTML, o resumo para a IA, os destaques e os avisos.
"""

from __future__ import annotations

import datetime as dt
import decimal
import html
import math
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from mcpsql import exportacao

TIPOS = ("cartoes", "colunas", "barras", "linha", "participacao", "tabela")
_SINONIMOS_TIPO = {
    "cartao": "cartoes", "cartão": "cartoes", "cartões": "cartoes", "cards": "cartoes", "card": "cartoes",
    "indicador": "cartoes", "indicadores": "cartoes", "kpi": "cartoes", "kpis": "cartoes",
    "coluna": "colunas", "barra": "barras", "linhas": "linha", "evolucao": "linha", "evolução": "linha",
    "pizza": "participacao", "rosca": "participacao", "participação": "participacao", "tabelas": "tabela",
}
LARGURAS = ("metade", "inteira")
FORMATOS = ("moeda", "numero", "inteiro", "percentual")
_SINONIMOS_FORMATO = {"r$": "moeda", "real": "moeda", "reais": "moeda", "valor": "moeda", "número": "numero",
                      "quantidade": "inteiro", "%": "percentual", "porcentagem": "percentual"}
SENTIDOS = ("maior_melhor", "menor_melhor", "neutro")

MAX_PAINEIS = 8
MAX_CONSULTAS = 12            # painéis + mini-tendências dos cartões
MAX_CARTOES = 6
MAX_TITULO = 100
MAX_DESCRICAO = 300
MAX_ROTULO = 60
MAX_CRITERIO = 300
MAX_CALCULO = 300
MAX_ANALISE = 5
MAX_EXEMPLO = 300           # exemplo fictício da conta (popup e impressão)
MAX_LEGENDA = 8             # termos da legenda "Como ler este painel"
MAX_TERMO = 40
MAX_FRASE = 300
MAX_DESTAQUES = 6
MAX_ITENS = {"colunas": 24, "barras": 25, "linha": 400}
MAX_BARRAS_METADE = 10        # ranking em meia largura: mais barras deixariam um vazio no painel ao lado
MAX_PARTES = 6                # participação: até 6 blocos (5 maiores + "Outros" quando passar)
MAX_LINHAS_TABELA = 50
MAX_COLUNAS_TABELA = 8
MAX_TENDENCIA = 31
LEITURA_MAXIMA = 5000         # linhas lidas de rankings e participação (para totais, "Outros" e concentração)
ROTULOS_VALOR = 12            # colunas e barras com até tantos itens levam o valor na ponta
AMOSTRA_IA = 5                # linhas de cada painel que voltam para a IA
TEMPO_MAXIMO = 180            # segundos para rodar todas as consultas de um dashboard
SEM_DADOS = "Sem movimento no período."

# Cores (orientação de visualização: paleta de referência validada; modo escuro com os próprios passos)
_SERIES_CLARO = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17")
_SERIES_ESCURO = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23")
_TEXTO_ESCURO_NO_BLOCO = {3}  # índice da série (amarelo) que pede texto escuro por cima

_SEM_TOTAL = ("preco", "preço", "media", "média", "perc", "%", "margem", "taxa", "indice", "índice", "prazo",
                 "dias", "medio", "médio", "unit", "aliq", "alíq", "ticket", "saldo", "minimo", "mínimo", "maximo",
                 "máximo")
_RE_LIMITADA = re.compile(r"\b(TOP|FETCH)\b", re.IGNORECASE)


class DashboardInvalido(ValueError):
    """Pedido de dashboard fora do formato (mensagem em português, para a IA corrigir)."""


@dataclass(frozen=True)
class Cartao:
    """Um cartão: o valor de `coluna` da linha da consulta do painel e os enfeites opcionais."""
    rotulo: str
    coluna: str
    formato: str = ""
    comparar_com: str = ""
    rotulo_comparacao: str = ""
    sentido: str = "maior_melhor"
    meta: Optional[float] = None
    alerta_amarelo: Optional[float] = None
    alerta_vermelho: Optional[float] = None
    texto: str = ""
    tendencia: str = ""       # consulta (rótulo, valor) da mini-tendência
    calculo: str = ""         # a conta em português: popup do cartão e "Como os números são calculados"
    exemplo: str = ""         # a mesma conta com números inventados (popup e impressão)


@dataclass(frozen=True)
class Painel:
    """Um painel do dashboard: tipo, título, consulta e opções."""
    tipo: str
    titulo: str
    query: str
    largura: str = "metade"
    formato: str = ""
    criterio: str = ""
    cartoes: Tuple[Cartao, ...] = ()
    exemplo: str = ""         # a conta do criterio com números inventados


@dataclass(frozen=True)
class Pedido:
    """Dashboard pedido pela IA, já conferido."""
    titulo: str
    descricao: str
    paineis: Tuple[Painel, ...]
    analise: Tuple[str, ...] = ()
    legenda: Tuple[Tuple[str, str], ...] = ()   # (termo, o que significa), em "Como ler este painel"


@dataclass
class Resultado:
    """Resultado de uma consulta: colunas, linhas (valores já mascarados), quais colunas são decimais e se a
    leitura parou antes do fim."""
    colunas: List[str]
    linhas: List[List[Any]]
    decimais: List[bool] = field(default_factory=list)
    cortado: bool = False


@dataclass(frozen=True)
class Cabecalho:
    """Dados do cabeçalho e do rodapé: empresa, origem, usuário, momento e versão."""
    empresa: str
    origem: str
    usuario: str = ""
    gerado_em: Optional[dt.datetime] = None
    versao: str = ""
    mascarado: bool = True


@dataclass
class Montado:
    """Saída de montar(): o HTML e o que volta para a IA."""
    html: str
    resumo: List[dict]
    destaques: List[str]
    avisos: List[str]
    linhas_ia: int


# ------------------------------------------------------------------ validação do pedido
def _texto(valor: Any, campo: str, maximo: int, obrigatorio: bool = False) -> str:
    """Texto de uma linha, sem espaços repetidos, até `maximo` caracteres."""
    if valor is None:
        valor = ""
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
        raise DashboardInvalido(f"{campo}: informe um texto.")
    t = " ".join(str(valor).split())
    if obrigatorio and not t:
        raise DashboardInvalido(f"{campo}: obrigatório.")
    if len(t) > maximo:
        raise DashboardInvalido(f"{campo}: até {maximo} caracteres.")
    return t


def _numero_pedido(valor: Any, campo: str) -> Optional[float]:
    """Número informado pela IA (meta, limites de alerta); vazio → None."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool):
        raise DashboardInvalido(f"{campo}: informe um número.")
    if isinstance(valor, (int, float, decimal.Decimal)):
        n = float(valor)
    else:
        try:
            n = float(str(valor).strip().replace(" ", ""))
        except ValueError:
            raise DashboardInvalido(f"{campo}: informe um número (ex.: 100000 ou 12.5).") from None
    if math.isnan(n) or math.isinf(n):
        raise DashboardInvalido(f"{campo}: informe um número.")
    return n


def tipo_painel(valor: Any) -> str:
    """Tipo normalizado (cartoes, colunas, barras, linha, participacao, tabela); ValueError se não for nenhum."""
    t = str(valor or "").strip().lower()
    t = _SINONIMOS_TIPO.get(t, t)
    if t not in TIPOS:
        raise ValueError(f"tipo deve ser {', '.join(TIPOS)}.")
    return t


def _formato(valor: Any, campo: str) -> str:
    """Formato normalizado ('' = automático)."""
    t = str(valor or "").strip().lower()
    t = _SINONIMOS_FORMATO.get(t, t)
    if t and t not in FORMATOS:
        raise DashboardInvalido(f"{campo}: use {', '.join(FORMATOS)} ou deixe vazio.")
    return t


def _consulta(valor: Any, campo: str) -> str:
    """Consulta informada (o validador de SQL do servidor confere o conteúdo)."""
    if not isinstance(valor, str) or not valor.strip():
        raise DashboardInvalido(f"{campo}: informe a consulta SELECT.")
    return valor.strip()


def _cartao(d: Any, onde: str, mascarar: Callable[[str], str]) -> Cartao:
    """Um cartão a partir do dicionário da IA."""
    if not isinstance(d, dict):
        raise DashboardInvalido(f"{onde}: cada cartão é um objeto com rotulo e coluna.")
    sentido = str(d.get("sentido") or "maior_melhor").strip().lower()
    if sentido not in SENTIDOS:
        raise DashboardInvalido(f"{onde}.sentido: use maior_melhor, menor_melhor ou neutro.")
    alerta = d.get("alerta") or {}
    if not isinstance(alerta, dict):
        raise DashboardInvalido(f"{onde}.alerta: informe {{\"amarelo\": n, \"vermelho\": n}}.")
    amarelo = _numero_pedido(alerta.get("amarelo"), f"{onde}.alerta.amarelo")
    vermelho = _numero_pedido(alerta.get("vermelho"), f"{onde}.alerta.vermelho")
    if (amarelo is None) != (vermelho is None):
        raise DashboardInvalido(f"{onde}.alerta: informe os dois limites, amarelo e vermelho.")
    tendencia = d.get("tendencia") or ""
    return Cartao(
        rotulo=mascarar(_texto(d.get("rotulo"), f"{onde}.rotulo", MAX_ROTULO, True)),
        coluna=_texto(d.get("coluna"), f"{onde}.coluna", 128, True),
        formato=_formato(d.get("formato"), f"{onde}.formato"),
        comparar_com=_texto(d.get("comparar_com"), f"{onde}.comparar_com", 128),
        rotulo_comparacao=mascarar(_texto(d.get("rotulo_comparacao"), f"{onde}.rotulo_comparacao", 40)),
        sentido=sentido,
        meta=_numero_pedido(d.get("meta"), f"{onde}.meta"),
        alerta_amarelo=amarelo, alerta_vermelho=vermelho,
        texto=_texto(d.get("texto"), f"{onde}.texto", 128),
        tendencia=_consulta(tendencia, f"{onde}.tendencia") if tendencia else "",
        calculo=mascarar(_texto(d.get("calculo"), f"{onde}.calculo", MAX_CALCULO)),
        exemplo=mascarar(_exemplo(d.get("exemplo"), f"{onde}.exemplo")),
    )


_RE_PREFIXO_EXEMPLO = re.compile(r"^\s*(?:exemplo(?:\s+fict[ií]cio)?|ex\.)\s*[:\-–]?\s*", re.I)


def _exemplo(valor: Any, campo: str) -> str:
    """Exemplo fictício da conta, sem o "Exemplo:" que a IA às vezes põe no começo (o programa já põe)."""
    return _RE_PREFIXO_EXEMPLO.sub("", _texto(valor, campo, MAX_EXEMPLO))


def _legenda_pedido(valor: Any, mascarar: Callable[[str], str]) -> Tuple[Tuple[str, str], ...]:
    """Legenda da IA: lista de {termo, texto} com os termos do painel explicados (ex.: cada estágio)."""
    if not valor:
        return ()
    if not isinstance(valor, (list, tuple)):
        raise DashboardInvalido("legenda: informe uma lista de objetos com termo e texto.")
    if len(valor) > MAX_LEGENDA:
        raise DashboardInvalido(f"legenda: até {MAX_LEGENDA} termos.")
    saida = []
    for i, d in enumerate(valor, 1):
        if not isinstance(d, dict):
            raise DashboardInvalido(f"legenda {i}: cada item é um objeto com termo e texto.")
        saida.append((mascarar(_texto(d.get("termo"), f"legenda {i}.termo", MAX_TERMO, True)),
                      mascarar(_texto(d.get("texto"), f"legenda {i}.texto", MAX_FRASE, True))))
    return tuple(saida)


def _sem_explicacao(paineis: Sequence[Painel]) -> List[str]:
    """O que ficou sem a conta explicada: cartões sem `calculo`, gráficos e tabelas sem `criterio`."""
    faltam = []
    for i, p in enumerate(paineis, 1):
        if p.tipo == "cartoes":
            cartoes = [c.rotulo for c in p.cartoes if not c.calculo]
            if cartoes:
                faltam.append(f"calculo nos cartões {', '.join(cartoes)} (painel {i})")
        elif not p.criterio:
            faltam.append(f"criterio no painel {i} ({p.titulo})")
    return faltam


def validar(titulo: Any, paineis: Any, descricao: Any = "", analise: Any = None,
            mascarar: Callable[[str], str] = lambda t: t, legenda: Any = None) -> Pedido:
    """Confere o pedido da IA e devolve o Pedido normalizado; DashboardInvalido com o que corrigir.
    `mascarar` é aplicado aos textos livres (títulos, rótulos, critérios, exemplos, análise e legenda)."""
    titulo_ok = mascarar(_texto(titulo, "titulo", MAX_TITULO, True))
    descricao_ok = mascarar(_texto(descricao, "descricao", MAX_DESCRICAO))
    if not isinstance(paineis, (list, tuple)) or not paineis:
        raise DashboardInvalido("paineis: informe a lista de painéis (de 1 a 8).")
    if len(paineis) > MAX_PAINEIS:
        raise DashboardInvalido(f"paineis: até {MAX_PAINEIS} por dashboard; divida em dois dashboards.")
    saida: List[Painel] = []
    for i, d in enumerate(paineis, 1):
        onde = f"painel {i}"
        if not isinstance(d, dict):
            raise DashboardInvalido(f"{onde}: cada painel é um objeto com tipo, titulo e query.")
        try:
            tipo = tipo_painel(d.get("tipo"))
        except ValueError as e:
            raise DashboardInvalido(f"{onde}: {e}") from None
        largura = str(d.get("largura") or ("inteira" if tipo == "cartoes" else "metade")).strip().lower()
        if largura not in LARGURAS:
            raise DashboardInvalido(f"{onde}.largura: use metade ou inteira.")
        cartoes: Tuple[Cartao, ...] = ()
        if tipo == "cartoes":
            lista = d.get("cartoes")
            if not isinstance(lista, (list, tuple)) or not lista:
                raise DashboardInvalido(f"{onde}: um painel de cartões precisa da lista cartoes (rotulo e coluna).")
            if len(lista) > MAX_CARTOES:
                raise DashboardInvalido(f"{onde}: até {MAX_CARTOES} cartões por painel.")
            cartoes = tuple(_cartao(c, f"{onde}.cartao {j}", mascarar) for j, c in enumerate(lista, 1))
        saida.append(Painel(
            tipo=tipo,
            titulo=mascarar(_texto(d.get("titulo"), f"{onde}.titulo", MAX_TITULO, tipo != "cartoes")),
            query=_consulta(d.get("query"), f"{onde}.query"),
            largura="inteira" if tipo == "cartoes" else largura,
            formato=_formato(d.get("formato"), f"{onde}.formato"),
            criterio=mascarar(_texto(d.get("criterio"), f"{onde}.criterio", MAX_CRITERIO)),
            cartoes=cartoes,
            exemplo=mascarar(_exemplo(d.get("exemplo"), f"{onde}.exemplo")),
        ))
    frases: List[str] = []
    if analise:
        if isinstance(analise, str):
            analise = [analise]
        if not isinstance(analise, (list, tuple)):
            raise DashboardInvalido("analise: informe uma lista de frases.")
        if len(analise) > MAX_ANALISE:
            raise DashboardInvalido(f"analise: até {MAX_ANALISE} frases.")
        frases = [mascarar(t) for t in (_texto(f, "analise", MAX_FRASE) for f in analise) if t]
    pedido = Pedido(titulo_ok, descricao_ok, tuple(saida), tuple(frases), _legenda_pedido(legenda, mascarar))
    if len(consultas(pedido)) > MAX_CONSULTAS:
        raise DashboardInvalido(f"O dashboard passa de {MAX_CONSULTAS} consultas (painéis + tendências dos "
                                "cartões): tire algumas tendências ou painéis.")
    if (faltam := _sem_explicacao(pedido.paineis)):
        raise DashboardInvalido("explique como os números são calculados, em português simples e sem nomes de "
                                f"colunas. Falta: {'; '.join(faltam)}.")
    return pedido


def consultas(pedido: Pedido) -> List[Tuple[str, str, int, str]]:
    """O que rodar: (chave, consulta, linhas a ler, onde) — chave 'p1' para o painel 1 e 'p1c2' para a tendência
    do cartão 2 do painel 1; `onde` identifica o painel nas mensagens de erro."""
    saida = []
    for i, p in enumerate(pedido.paineis, 1):
        nome = f"painel {i}" + (f" ({p.titulo})" if p.titulo else "")
        if p.tipo == "cartoes":
            ler = 2
        elif p.tipo == "tabela":
            ler = MAX_LINHAS_TABELA + 1
        elif p.tipo == "linha":
            ler = MAX_ITENS["linha"] + 1
        else:
            ler = LEITURA_MAXIMA + 1
        saida.append((f"p{i}", p.query, ler, nome))
        for j, c in enumerate(p.cartoes, 1):
            if c.tendencia:
                saida.append((f"p{i}c{j}", c.tendencia, MAX_TENDENCIA + 1, f"{nome}, tendência do cartão {c.rotulo}"))
    return saida


# ------------------------------------------------------------------ formatação (pt-BR)
def _numero(v: Any) -> Optional[float]:
    """Valor numérico como float (None para texto, data, nulo e booleano)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float, decimal.Decimal)):
        n = float(v)
        return None if math.isnan(n) or math.isinf(n) else n
    return None


def _br(n: float, casas: int) -> str:
    """1234.5 → '1.234,50' (com `casas` decimais)."""
    s = f"{n:,.{casas}f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def _sem_zeros(s: str) -> str:
    """'1,20' → '1,2'; '3,00' → '3'."""
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return s


def formatar(v: Any, formato: str = "", compacto: bool = False, moeda_no_eixo: bool = True) -> str:
    """Valor para exibir: moeda 'R$ 1.234,56', percentual '12,5%', inteiro '1.234', número '1.234,57';
    `compacto` abrevia a partir de mil ('R$ 152,3 mil', '1,25 mi'); nulo → '—'."""
    if v is None:
        return "—"
    n = _numero(v)
    if n is None:
        return rotulo(v)
    sinal = "-" if n < 0 else ""
    prefixo = "R$ " if formato == "moeda" and moeda_no_eixo else ""
    if compacto and formato != "percentual" and abs(n) >= 1000:
        for limite, sufixo in ((1e9, " bi"), (1e6, " mi"), (1e3, " mil")):
            if abs(n) >= limite:
                x = abs(n) / limite
                casas = 2 if x < 10 else 1 if x < 100 else 0
                return f"{sinal}{prefixo}{_sem_zeros(_br(x, casas))}{sufixo}"
    if formato == "moeda":
        casas = 0 if compacto and float(n).is_integer() else 2
        return f"{sinal}{prefixo}{_br(abs(n), casas)}"
    if formato == "percentual":
        return f"{_sem_zeros(_br(n, 1))}%"
    if formato == "inteiro":
        return _br(round(n), 0)
    if compacto:
        return _sem_zeros(_br(n, 2))
    return _br(n, 0 if float(n).is_integer() else 2)


def rotulo(v: Any) -> str:
    """Rótulo de categoria: datas em DD/MM/AAAA, números sem casas desnecessárias, nulo → '(vazio)'."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return "(vazio)"
    if isinstance(v, dt.datetime):
        return v.strftime("%d/%m/%Y") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%d/%m/%Y %H:%M")
    if isinstance(v, dt.date):
        return v.strftime("%d/%m/%Y")
    n = _numero(v)
    if n is not None:  # números como rótulo são códigos, anos ou meses: sem separador de milhar
        return str(int(n)) if float(n).is_integer() else _br(n, 2)
    return " ".join(str(v).split())


def _curto(texto: str, maximo: int) -> str:
    """Texto cortado em `maximo` caracteres, com reticências."""
    return texto if len(texto) <= maximo else texto[:max(1, maximo - 1)].rstrip() + "…"


def _e(texto: Any) -> str:
    """Texto escapado para HTML e SVG."""
    return html.escape(str(texto), quote=True)


def _pct(parte: float, total: float) -> str:
    """Participação em % ('41,3%')."""
    return f"{_sem_zeros(_br(parte / total * 100, 1))}%" if total else "—"


# ------------------------------------------------------------------ leitura dos resultados
def _parcial(p: Painel, res: Resultado) -> bool:
    """O resultado pode não ser o conjunto todo (TOP/FETCH na consulta ou leitura cortada): sem o total de verdade,
    concentração e "% do total" enganariam."""
    return res.cortado or bool(_RE_LIMITADA.search(p.query))


def _indice(res: Resultado, coluna: str, onde: str) -> int:
    """Índice da coluna pelo nome (sem diferenciar maiúsculas); DashboardInvalido listando as que existem."""
    alvo = coluna.strip().lower()
    for i, c in enumerate(res.colunas):
        if str(c).lower() == alvo:
            return i
    raise DashboardInvalido(f"{onde}: a consulta não trouxe a coluna '{coluna}'. Colunas da consulta: "
                            f"{', '.join(map(str, res.colunas)) or '(nenhuma)'}.")


def _series(res: Resultado, onde: str) -> List[int]:
    """Colunas de valor (depois do rótulo, numéricas, sem códigos); DashboardInvalido se não houver."""
    tipos = [exportacao.DECIMAL if d else None for d in res.decimais] if res.decimais else None
    idx = exportacao.colunas_de_valor(res.colunas, tipos, res.linhas[:200])
    if not idx:
        raise DashboardInvalido(f"{onde}: a consulta precisa trazer o rótulo na 1ª coluna e ao menos uma coluna de "
                                f"valor numérica (colunas trazidas: {', '.join(map(str, res.colunas))}).")
    return idx


def _eh_decimal(res: Resultado, i: int) -> bool:
    """A coluna é de valores (decimal/money/float) e não de contagem: pelo tipo do banco ou, sem ele, por trazer
    números com casas (o servidor converte decimal em float e deixa os inteiros como int)."""
    if res.decimais and i < len(res.decimais) and res.decimais[i]:
        return True
    return any(isinstance(lin[i], float) for lin in res.linhas if i < len(lin))


def _formato_coluna(nome: str, decimal_: bool, formato_painel: str) -> str:
    """Formato de uma coluna de valor: o do painel nas colunas decimais; as inteiras (contagens, quantidades)
    ficam como inteiro, a não ser que o painel peça percentual."""
    if decimal_:
        return formato_painel
    return "percentual" if formato_painel == "percentual" else "inteiro"


def _rotulos_eixo(rotulos: List[str]) -> List[str]:
    """Rótulos curtos para o eixo: datas do mesmo ano sem o ano ('01/12')."""
    anos = {r[6:] for r in rotulos if len(r) == 10 and r[2] == "/" and r[5] == "/"}
    if len(anos) == 1 and all(len(r) == 10 and r[2] == "/" and r[5] == "/" for r in rotulos):
        return [r[:5] for r in rotulos]
    return rotulos


# ------------------------------------------------------------------ escala e SVG
def _escala(minimo: float, maximo: float, alvo: int = 5) -> Tuple[float, float, List[float]]:
    """Escala 'redonda' incluindo o zero: (início, fim, marcas)."""
    lo, hi = min(0.0, minimo), max(0.0, maximo)
    if hi == lo:
        hi = lo + 1
    bruto = (hi - lo) / alvo
    mag = 10 ** math.floor(math.log10(bruto))
    passo = mag * 10
    for m in (1, 2, 2.5, 5, 10):
        if m * mag >= bruto:
            passo = m * mag
            break
    ini = math.floor(lo / passo + 1e-9) * passo
    fim = math.ceil(hi / passo - 1e-9) * passo
    n = int(round((fim - ini) / passo))
    return ini, fim, [ini + k * passo for k in range(n + 1)]


def _barra_path(x: float, y_valor: float, y_base: float, w: float, vertical: bool = True) -> str:
    """Caminho de uma barra com a ponta de dados arredondada (4px) e a base reta."""
    if vertical:
        h = abs(y_base - y_valor)
        r = min(4.0, h, w / 2)
        if h <= 0:
            return ""
        if y_valor <= y_base:  # positiva: ponta em cima
            y = y_valor
            return (f"M{x:.1f},{y_base:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}"
                    f"H{x + w - r:.1f}Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f}V{y_base:.1f}Z")
        y = y_valor
        return (f"M{x:.1f},{y_base:.1f}V{y - r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}"
                f"H{x + w - r:.1f}Q{x + w:.1f},{y:.1f} {x + w:.1f},{y - r:.1f}V{y_base:.1f}Z")
    # horizontal: x = topo, y_valor/y_base são coordenadas x; w é a espessura
    x_valor, x_base, topo, esp = y_valor, y_base, x, w
    comp = abs(x_valor - x_base)
    if comp <= 0:
        return ""
    r = min(4.0, comp, esp / 2)
    if x_valor >= x_base:
        return (f"M{x_base:.1f},{topo:.1f}H{x_valor - r:.1f}Q{x_valor:.1f},{topo:.1f} {x_valor:.1f},{topo + r:.1f}"
                f"V{topo + esp - r:.1f}Q{x_valor:.1f},{topo + esp:.1f} {x_valor - r:.1f},{topo + esp:.1f}"
                f"H{x_base:.1f}Z")
    return (f"M{x_base:.1f},{topo:.1f}H{x_valor + r:.1f}Q{x_valor:.1f},{topo:.1f} {x_valor:.1f},{topo + r:.1f}"
            f"V{topo + esp - r:.1f}Q{x_valor:.1f},{topo + esp:.1f} {x_valor + r:.1f},{topo + esp:.1f}"
            f"H{x_base:.1f}Z")


def _svg(w: int, h: int, corpo: str, titulo: str) -> str:
    """Envelope SVG responsivo com título acessível."""
    return (f'<svg class="graf" viewBox="0 0 {w} {h}" role="img" aria-label="{_e(titulo)}" '
            f'preserveAspectRatio="xMidYMid meet">{corpo}</svg>')


def _legenda(nomes: Sequence[str], linha: bool = False) -> str:
    """Legenda em HTML (só com 2 ou mais séries), com a amostra de cor ao lado do nome."""
    if len(nomes) < 2:
        return ""
    itens = "".join(f'<li><span class="chave {"chave-linha" if linha else ""} s{i + 1}"></span>{_e(n)}</li>'
                    for i, n in enumerate(nomes))
    return f'<ul class="legenda">{itens}</ul>'


def _eixo_y(ticks: Sequence[float], y_de: Callable[[float], float], x0: float, x1: float, formato: str) -> str:
    """Grade horizontal discreta e os valores do eixo à esquerda."""
    partes = []
    for t in ticks:
        y = y_de(t)
        classe = "base" if t == 0 else "gl"
        partes.append(f'<line class="{classe}" x1="{x0:.1f}" x2="{x1:.1f}" y1="{y:.1f}" y2="{y:.1f}"/>')
        partes.append(f'<text class="eixo" x="{x0 - 8:.1f}" y="{y + 4:.1f}" text-anchor="end">'
                      f'{_e(formatar(t, formato, compacto=True, moeda_no_eixo=False))}</text>')
    return "".join(partes)


def _svg_colunas(rotulos: List[str], series: List[Tuple[str, List[Optional[float]]]], formato: str,
                 inteira: bool, titulo: str) -> str:
    """Colunas verticais (agrupadas quando há mais de uma série)."""
    n, k = len(rotulos), len(series)
    W = 960 if inteira else 600
    todos = [v for _, vs in series for v in vs if v is not None] or [0.0]
    ini, fim, ticks = _escala(min(todos), max(todos))
    l, r, t = 64, 16, 26
    banda_prev = (W - l - r) / max(n, 1)
    girar = banda_prev < 46
    b = 84 if girar else 44
    H = 300 + (40 if girar else 0)
    pw, ph = W - l - r, H - t - b
    banda = pw / max(n, 1)
    y_de = lambda v: t + ph - (v - ini) / (fim - ini) * ph  # noqa: E731
    y0 = y_de(0.0)
    esp = max(3.0, min(24.0, (banda * 0.72 - 2 * (k - 1)) / k))
    grupo = esp * k + 2 * (k - 1)
    corpo = [_eixo_y(ticks, y_de, l, W - r, formato)]
    mostrar_valor = k == 1 and n <= ROTULOS_VALOR
    eixo = _rotulos_eixo(rotulos)
    for i, rot in enumerate(rotulos):
        x_g = l + i * banda + (banda - grupo) / 2
        dica = rot + " — " + "; ".join(f"{nome}: {formatar(vs[i], formato)}" for nome, vs in series)
        corpo.append(f'<g><title>{_e(dica)}</title>'
                     f'<rect class="alvo" x="{l + i * banda:.1f}" y="{t}" width="{banda:.1f}" height="{ph}"/>')
        for s, (_, vs) in enumerate(series):
            v = vs[i]
            if v is None:
                continue
            d = _barra_path(x_g + s * (esp + 2), y_de(v), y0, esp)
            if d:
                corpo.append(f'<path class="f{s + 1}" d="{d}"/>')
            if mostrar_valor:
                y_txt = y_de(v) - 6 if v >= 0 else y_de(v) + 14
                corpo.append(f'<text class="valor" x="{x_g + esp / 2:.1f}" y="{y_txt:.1f}" text-anchor="middle">'
                             f'{_e(formatar(v, formato, compacto=True))}</text>')
        x_c = l + i * banda + banda / 2
        if girar:
            corpo.append(f'<text class="eixo" transform="translate({x_c:.1f},{t + ph + 14:.1f}) rotate(-40)" '
                         f'text-anchor="end">{_e(_curto(eixo[i], 18))}</text>')
        else:
            corpo.append(f'<text class="eixo" x="{x_c:.1f}" y="{t + ph + 18:.1f}" text-anchor="middle">'
                         f'{_e(_curto(eixo[i], max(4, int(banda / 7))))}</text>')
        corpo.append("</g>")
    return _svg(W, H, "".join(corpo), titulo)


def _svg_barras(rotulos: List[str], series: List[Tuple[str, List[Optional[float]]]], formato: str,
                inteira: bool, titulo: str) -> str:
    """Barras horizontais (ranking), na ordem da consulta, com o valor na ponta."""
    n, k = len(rotulos), len(series)
    W = 960 if inteira else 600
    esp = 16.0 if k == 1 else 11.0
    linha_h = 12 + k * esp + 2 * (k - 1)
    l = min(240, int(W * 0.34))
    r, t, b = 76, 8, 26
    H = int(t + n * linha_h + b)
    todos = [v for _, vs in series for v in vs if v is not None] or [0.0]
    ini, fim, ticks = _escala(min(todos), max(todos), 4)
    pw = W - l - r
    x_de = lambda v: l + (v - ini) / (fim - ini) * pw  # noqa: E731
    x0 = x_de(0.0)
    corpo = []
    for tk in ticks:
        x = x_de(tk)
        corpo.append(f'<line class="{"base" if tk == 0 else "gl"}" x1="{x:.1f}" x2="{x:.1f}" y1="{t}" '
                     f'y2="{H - b:.1f}"/>')
        corpo.append(f'<text class="eixo" x="{x:.1f}" y="{H - 8:.1f}" text-anchor="middle">'
                     f'{_e(formatar(tk, formato, compacto=True, moeda_no_eixo=False))}</text>')
    mostrar_valor = n <= ROTULOS_VALOR or k == 1
    for i, rot in enumerate(rotulos):
        topo = t + i * linha_h
        dica = rot + " — " + "; ".join(f"{nome}: {formatar(vs[i], formato)}" for nome, vs in series)
        corpo.append(f'<g><title>{_e(dica)}</title><rect class="alvo" x="0" y="{topo:.1f}" width="{W}" '
                     f'height="{linha_h:.1f}"/>')
        corpo.append(f'<text class="rot" x="{l - 10}" y="{topo + linha_h / 2 + 4:.1f}" text-anchor="end">'
                     f'{_e(_curto(rot, int((l - 14) / 6.6)))}</text>')
        for s, (_, vs) in enumerate(series):
            v = vs[i]
            if v is None:
                continue
            y_b = topo + 6 + s * (esp + 2)
            d = _barra_path(y_b, x_de(v), x0, esp, vertical=False)
            if d:
                corpo.append(f'<path class="f{s + 1}" d="{d}"/>')
            if mostrar_valor:
                x_txt = x_de(v) + 6 if v >= 0 else x_de(v) - 6
                corpo.append(f'<text class="valor" x="{x_txt:.1f}" y="{y_b + esp / 2 + 4:.1f}" '
                             f'text-anchor="{"start" if v >= 0 else "end"}">'
                             f'{_e(formatar(v, formato, compacto=True))}</text>')
        corpo.append("</g>")
    return _svg(W, H, "".join(corpo), titulo)


def _svg_linha(rotulos: List[str], series: List[Tuple[str, List[Optional[float]]]], formato: str,
               inteira: bool, titulo: str) -> str:
    """Linhas (evolução no tempo); com uma série: área suave, linha tracejada da média e valor no fim."""
    n, k = len(rotulos), len(series)
    W = 960 if inteira else 600
    H = 290
    todos = [v for _, vs in series for v in vs if v is not None] or [0.0]
    ini, fim, ticks = _escala(min(todos), max(todos))
    l, r, t, b = 64, 84, 18, 40
    pw, ph = W - l - r, H - t - b
    x_de = lambda i: l + (pw / 2 if n == 1 else i * pw / (n - 1))  # noqa: E731
    y_de = lambda v: t + ph - (v - ini) / (fim - ini) * ph  # noqa: E731
    corpo = [_eixo_y(ticks, y_de, l, l + pw, formato)]
    if k == 1:
        vs = series[0][1]
        pontos = [(x_de(i), y_de(v)) for i, v in enumerate(vs) if v is not None]
        if len(pontos) >= 2:
            area = (f"M{pontos[0][0]:.1f},{y_de(max(ini, 0.0)):.1f}"
                    + "".join(f"L{x:.1f},{y:.1f}" for x, y in pontos)
                    + f"L{pontos[-1][0]:.1f},{y_de(max(ini, 0.0)):.1f}Z")
            corpo.append(f'<path class="area1" d="{area}"/>')
        validos = [v for v in vs if v is not None]
        if len(validos) >= 3:
            media = sum(validos) / len(validos)
            ym = y_de(media)
            corpo.append(f'<line class="ref" x1="{l}" x2="{l + pw:.1f}" y1="{ym:.1f}" y2="{ym:.1f}"/>')
            ult = max(i for i, v in enumerate(vs) if v is not None)
            yu = y_de(vs[ult])
            y_txt = ym + 4 if abs(yu - ym) >= 30 else (ym + 22 if yu <= ym else ym - 14)
            corpo.append(f'<text class="eixo" x="{l + pw + 9:.1f}" y="{y_txt:.1f}">Média</text>'
                         f'<text class="eixo" x="{l + pw + 9:.1f}" y="{y_txt + 13:.1f}">'
                         f'{_e(formatar(media, formato, compacto=True))}</text>')
    for s, (nome, vs) in enumerate(series):
        segmentos, atual = [], []
        for i, v in enumerate(vs):
            if v is None:
                if atual:
                    segmentos.append(atual)
                atual = []
            else:
                atual.append((x_de(i), y_de(v)))
        if atual:
            segmentos.append(atual)
        for seg in segmentos:
            if len(seg) == 1:
                continue
            d = "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in seg)
            corpo.append(f'<path class="l{s + 1}" d="{d}"/>')
        ult = max((i for i, v in enumerate(vs) if v is not None), default=None)
        if ult is not None:
            xu, yu = x_de(ult), y_de(vs[ult])
            corpo.append(f'<circle class="ponto f{s + 1}" cx="{xu:.1f}" cy="{yu:.1f}" r="4.5"/>')
            if k <= 2:
                corpo.append(f'<text class="valor" x="{xu + 9:.1f}" y="{yu + 4 + (s * 14 if k == 2 else 0):.1f}">'
                             f'{_e(formatar(vs[ult], formato, compacto=True))}</text>')
    eixo = _rotulos_eixo(rotulos)
    largura_rot = max((len(_curto(x, 14)) for x in eixo), default=1) * 6.8 + 14
    qtd = max(2, min(8, int(pw / largura_rot) + 1, n))
    salto = max(1, math.ceil((n - 1) / (qtd - 1)))
    marcas = list(range(0, n, salto))  # intervalos iguais; o último ponto entra se não encostar no anterior
    if marcas[-1] != n - 1:
        if (n - 1 - marcas[-1]) * pw / max(n - 1, 1) < largura_rot:
            marcas.pop()
        marcas.append(n - 1)
    for i in marcas:
        if 0 <= i < n:
            ancora = "start" if i == 0 and n > 1 else "end" if i == n - 1 and n > 1 else "middle"
            corpo.append(f'<text class="eixo" x="{x_de(i):.1f}" y="{t + ph + 20:.1f}" text-anchor="{ancora}">'
                         f'{_e(_curto(eixo[i], 14))}</text>')
    passo = pw / max(n - 1, 1)
    for i, rot in enumerate(rotulos):
        dica = rot + " — " + "; ".join(f"{nome}: {formatar(vs[i], formato)}" for nome, vs in series)
        largura = passo if n > 1 else pw
        corpo.append(f'<g><title>{_e(dica)}</title><rect class="alvo" x="{x_de(i) - largura / 2:.1f}" y="{t}" '
                     f'width="{largura:.1f}" height="{ph}"/></g>')
    return _svg(W, H, "".join(corpo), titulo)


def _participacao(rotulos: List[str], valores: List[Optional[float]], formato: str, titulo: str,
                  inteira: bool = False) -> str:
    """Participação de cada parte no todo: barra segmentada (até 6 blocos, com 'Outros') e a legenda."""
    pares = [(r, v) for r, v in zip(rotulos, valores) if v is not None and v > 0]
    pares.sort(key=lambda p: p[1], reverse=True)
    if len(pares) > MAX_PARTES:
        resto = sum(v for _, v in pares[MAX_PARTES - 1:])
        pares = pares[:MAX_PARTES - 1] + [("Outros", resto)]
    total = sum(v for _, v in pares)
    if not total:
        return f'<p class="vazio">{SEM_DADOS}</p>'
    W, H = (1200 if inteira else 600), 28
    x, corpo, impressos = 0.0, [], set()
    for i, (rot, v) in enumerate(pares):
        w = v / total * W
        outros = rot == "Outros" and i == len(pares) - 1
        classe = "foutros" if outros else f"f{i + 1}"
        larg = max(0.0, w - (2 if i < len(pares) - 1 else 0))
        corpo.append(f'<g><title>{_e(rot)}: {_e(formatar(v, formato))} ({_pct(v, total)})</title>'
                     f'<rect class="{classe}" x="{x:.1f}" y="0" width="{larg:.1f}" height="{H}" rx="4"/>')
        texto = _pct(v, total)
        if larg >= len(texto) * 7.5 + 12:
            cor = "txt-escuro" if (not outros and i in _TEXTO_ESCURO_NO_BLOCO) else "txt-claro"
            corpo.append(f'<text class="{cor}" x="{x + 8:.1f}" y="{H / 2 + 4.5:.1f}">{texto}</text>')
            impressos.add(i)
        corpo.append("</g>")
        x += w
    itens = "".join(
        f'<li><span class="chave {"foutros-bg" if rot == "Outros" and i == len(pares) - 1 else f"s{i + 1}"}">'
        f'</span><span class="nome">{_e(rot)}</span><span class="num">{_e(formatar(v, formato))}'
        f'{"" if i in impressos else " · " + _pct(v, total)}</span></li>'
        for i, (rot, v) in enumerate(pares))
    return _svg(W, H, "".join(corpo), titulo) + f'<ul class="legenda-lista">{itens}</ul>'


def _sparkline(valores: List[Optional[float]], rotulos: List[str], formato: str) -> str:
    """Mini-tendência do cartão: linha discreta e o último ponto em destaque."""
    pontos = [(i, v) for i, v in enumerate(valores) if v is not None]
    if len(pontos) < 2:
        return ""
    W, H, m = 140, 34, 4
    lo, hi = min(v for _, v in pontos), max(v for _, v in pontos)
    hi = hi if hi != lo else lo + 1
    n = len(valores)
    xy = [(m + i * (W - 2 * m) / max(n - 1, 1), H - m - (v - lo) / (hi - lo) * (H - 2 * m)) for i, v in pontos]
    d = "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    dica = (f"{rotulos[pontos[0][0]]}: {formatar(pontos[0][1], formato)} → "
            f"{rotulos[pontos[-1][0]]}: {formatar(pontos[-1][1], formato)}")
    return (f'<svg class="spark" viewBox="0 0 {W} {H}" role="img" aria-label="{_e(dica)}"><title>{_e(dica)}</title>'
            f'<path class="spark-l" d="{d}"/><circle class="ponto f1" cx="{xy[-1][0]:.1f}" cy="{xy[-1][1]:.1f}" '
            f'r="3.5"/></svg>')


# ------------------------------------------------------------------ cartões
def _estado_alerta(v: Optional[float], amarelo: Optional[float], vermelho: Optional[float]) -> Optional[str]:
    """'critico', 'atencao' ou 'normal' conforme os limites (vermelho acima do amarelo = quanto maior, pior)."""
    if v is None or amarelo is None or vermelho is None:
        return None
    if vermelho >= amarelo:
        return "critico" if v >= vermelho else "atencao" if v >= amarelo else "normal"
    return "critico" if v <= vermelho else "atencao" if v <= amarelo else "normal"


_ESTADOS = {"normal": ("●", "Normal"), "atencao": ("▲", "Atenção"), "critico": ("■", "Crítico")}


_COMPARADO = "Comparado com"


def _regra_alerta(c: Cartao, formato: str) -> str:
    """Os limites do alerta por extenso ('Atenção a partir de 1; Crítico a partir de 10.')."""
    if c.alerta_amarelo is None or c.alerta_vermelho is None:
        return ""
    amarelo, vermelho = formatar(c.alerta_amarelo, formato), formatar(c.alerta_vermelho, formato)
    if c.alerta_amarelo == c.alerta_vermelho:
        return f"Crítico a partir de {vermelho}."
    if c.alerta_vermelho > c.alerta_amarelo:
        return f"Atenção a partir de {amarelo}; Crítico a partir de {vermelho}."
    return f"Atenção com {amarelo} ou menos; Crítico com {vermelho} ou menos."


def _cartoes(p: Painel, res: Resultado, tendencias: Dict[int, Resultado], onde: str, destaques: List[str],
             resumo_valores: Dict[str, str], explica: Dict[str, List[str]], num: int = 0) -> Tuple[str, List[str]]:
    """HTML dos cartões de um painel; acrescenta os destaques (variações e alertas), o resumo para a IA e, em
    `explica`, as contas que o programa fez em cada cartão (comparação, meta e alerta).

    Cada cartão tem uma explicação que aparece ao passar o mouse (ou ao tocar/focar): o que o número significa
    (`calculo`), as contas do programa, o valor exato quando o número está arredondado e o exemplo fictício.
    Só CSS (a página não roda script); na impressão a explicação some e fica na seção de cálculos."""
    avisos: List[str] = []
    if not res.linhas:
        return f'<p class="vazio">{SEM_DADOS}</p>', avisos
    if len(res.linhas) > 1:
        avisos.append(f"{onde}: a consulta dos cartões trouxe mais de uma linha; foi usada só a primeira.")
    linha = res.linhas[0]
    html_cartoes = []
    for j, c in enumerate(p.cartoes, 1):
        bruto = linha[_indice(res, c.coluna, f"{onde}, cartão {c.rotulo}")]
        v = _numero(bruto)
        fmt = c.formato or p.formato or ("" if not isinstance(bruto, int) else "inteiro")
        # contagens aparecem inteiras (7.690, não 7,69 mil) até 1 milhão
        valor_txt = formatar(bruto, fmt, compacto=fmt != "inteiro" or abs(v or 0) >= 1e6)
        exato = formatar(bruto, fmt)
        contas = explica.setdefault(c.rotulo, [])
        partes = [f'<div class="c-rotulo">{_e(c.rotulo)}<span class="c-info" aria-hidden="true">i</span></div>']
        resumo = exato
        if c.texto:
            txt = linha[_indice(res, c.texto, f"{onde}, cartão {c.rotulo}")]
            resumo = f"{rotulo(txt)}: {exato}"
            partes.append(f'<div class="c-texto" title="{_e(rotulo(txt))}">{_e(_curto(rotulo(txt), 48))}</div>')
        partes.append(f'<div class="c-valor">{_e(valor_txt)}</div>')
        if c.comparar_com:
            ant = _numero(linha[_indice(res, c.comparar_com, f"{onde}, cartão {c.rotulo}")])
            vs = f"vs {c.rotulo_comparacao}" if c.rotulo_comparacao else "vs período anterior"
            if v is not None and ant is not None and (ant != 0 or fmt == "percentual"):
                if fmt == "percentual":
                    dif = v - ant
                    txt_var = f"{_sem_zeros(_br(abs(dif), 1))} p.p."
                else:
                    dif = (v - ant) / abs(ant) * 100
                    txt_var = f"{_sem_zeros(_br(abs(dif), 1))}%"
                if abs(dif) < 0.05:
                    classe, seta = "neutro", "="
                else:
                    subiu = dif > 0
                    bom = subiu if c.sentido == "maior_melhor" else not subiu
                    classe = "neutro" if c.sentido == "neutro" else "bom" if bom else "ruim"
                    seta = "▲" if subiu else "▼"
                partes.append(f'<div class="c-delta {classe}"><span>{seta} {_e(txt_var)}</span> '
                              f'<span class="c-vs">{_e(vs)} ({_e(formatar(ant, fmt, compacto=True))})</span></div>')
                destaques.append(f"{c.rotulo}: {seta} {txt_var} {vs} ({formatar(v, fmt, compacto=True)} contra "
                                 f"{formatar(ant, fmt, compacto=True)}).")
                resumo += f" ({seta} {txt_var} {vs})"
                contas.append(f"{_COMPARADO} {c.rotulo_comparacao or 'o período anterior'}: {formatar(ant, fmt)}.")
            else:
                partes.append(f'<div class="c-delta neutro"><span class="c-vs">sem base de comparação {_e(vs)}'
                              f'</span></div>')
        if c.meta:
            atingido = (v or 0) / c.meta * 100
            partes.append(f'<div class="meter" title="{_e(formatar(v, fmt))} de {_e(formatar(c.meta, fmt))}">'
                          f'<span style="width:{max(0.0, min(atingido, 100.0)):.1f}%"></span></div>'
                          f'<div class="c-sub">{_e(_sem_zeros(_br(atingido, 1)))}% da meta de '
                          f'{_e(formatar(c.meta, fmt, compacto=True))}{" (superada)" if atingido >= 100 else ""}</div>')
            resumo += f" ({_sem_zeros(_br(atingido, 1))}% da meta)"
            contas.append(f"O % da meta é o valor dividido por {formatar(c.meta, fmt)}, a meta informada no pedido.")
        estado = _estado_alerta(v, c.alerta_amarelo, c.alerta_vermelho)
        if estado:
            icone, nome = _ESTADOS[estado]
            partes.append(f'<div class="c-status st-{estado}"><span class="st-ico">{icone}</span> {nome}</div>')
            if estado != "normal":
                destaques.insert(0, f"{c.rotulo}: {exato} ({nome}).")
            resumo += f" [{nome}]"
            contas.append(_regra_alerta(c, fmt))
        tend = tendencias.get(j)
        if tend is not None and tend.linhas:
            idx = _series(tend, f"{onde}, tendência do cartão {c.rotulo}")[0]
            partes.append(_sparkline([_numero(lin[idx]) for lin in tend.linhas[:MAX_TENDENCIA]],
                                     [rotulo(lin[0]) for lin in tend.linhas[:MAX_TENDENCIA]], fmt))
        dica = _frases(c.calculo, *contas, f"Valor exato: {exato}" if valor_txt != exato else "")
        ident = f"dica-p{num}-c{j}"
        partes.append(f'<div class="c-dica" role="tooltip" id="{ident}">{_e(dica)}'
                      + (f'<span class="c-ex"><b>Exemplo fictício:</b> {_e(c.exemplo)}</span>' if c.exemplo else "")
                      + "</div>")
        html_cartoes.append(f'<div class="cartao{" st-borda-" + estado if estado and estado != "normal" else ""}" '
                            f'tabindex="0" aria-describedby="{ident}">' + "".join(partes) + "</div>")
        resumo_valores[c.rotulo] = resumo
    return f'<div class="cartoes">{"".join(html_cartoes)}</div>', avisos


# ------------------------------------------------------------------ tabelas
def _tabela_dados(cabecalho: Sequence[str], linhas: Sequence[Sequence[str]], numericas: Sequence[bool],
                  rodape: Optional[Sequence[str]] = None, classe: str = "tab") -> str:
    """Tabela HTML com os números alinhados à direita."""
    th = "".join(f'<th class="{"num" if numericas[i] else ""}">{_e(c)}</th>' for i, c in enumerate(cabecalho))
    corpo = "".join("<tr>" + "".join(f'<td class="{"num" if numericas[i] else ""}">{_e(v)}</td>'
                                     for i, v in enumerate(lin)) + "</tr>" for lin in linhas)
    pe = ""
    if rodape:
        pe = "<tfoot><tr>" + "".join(f'<td class="{"num" if numericas[i] else ""}">{_e(v)}</td>'
                                     for i, v in enumerate(rodape)) + "</tr></tfoot>"
    return f'<table class="{classe}"><thead><tr>{th}</tr></thead><tbody>{corpo}</tbody>{pe}</table>'


def _somavel(nome: str, formato: str) -> bool:
    """A coluna pode ter total (valores e quantidades; não preços, médias, percentuais, prazos)."""
    baixo = str(nome).lower()
    return formato != "percentual" and not any(p in baixo for p in _SEM_TOTAL)


def _tabela(p: Painel, res: Resultado, onde: str, contas: List[str]) -> Tuple[str, List[str], List[List[str]]]:
    """Painel de tabela: até 50 linhas, total e % do total na primeira coluna de valor. Em `contas`, o que o
    programa calculou (% do total e total parcial)."""
    avisos: List[str] = []
    if not res.linhas:
        return f'<p class="vazio">{SEM_DADOS}</p>', avisos, []
    colunas = list(res.colunas[:MAX_COLUNAS_TABELA])
    if len(res.colunas) > MAX_COLUNAS_TABELA:
        avisos.append(f"{onde}: a tabela mostra só as {MAX_COLUNAS_TABELA} primeiras colunas.")
    linhas = [lin[:MAX_COLUNAS_TABELA] for lin in res.linhas[:MAX_LINHAS_TABELA]]
    cortada = res.cortado or len(res.linhas) > MAX_LINHAS_TABELA
    parcial = cortada or _parcial(p, res)
    numericas, formatos = [], []
    for i, nome in enumerate(colunas):
        vals = [lin[i] for lin in linhas if lin[i] is not None]
        num = bool(vals) and all(_numero(v) is not None for v in vals) and (i > 0 or len(colunas) == 1)
        codigo = exportacao._eh_codigo(str(nome))
        numericas.append(num and not codigo)
        dec = _eh_decimal(res, i)
        formatos.append(_formato_coluna(nome, dec, p.formato) if num and not codigo else "")
    somaveis = [i for i in range(len(colunas)) if numericas[i] and _somavel(colunas[i], formatos[i])]
    totais = {i: sum(_numero(lin[i]) or 0.0 for lin in linhas) for i in somaveis}
    pct_col = None
    valores = [i for i in somaveis if formatos[i] == "moeda"]  # % do total só faz sentido para valores
    if valores and not parcial:
        i0 = valores[0]
        if totais[i0] > 0 and all((_numero(lin[i0]) or 0) >= 0 for lin in linhas):
            pct_col = i0
    cab = [str(c) for c in colunas]
    corpo = []
    for lin in linhas:
        cel = [formatar(v, formatos[i]) if numericas[i] else (rotulo(v) if v is not None else "") for i, v in
               enumerate(lin)]
        if pct_col is not None:
            cel.insert(pct_col + 1, _pct(_numero(lin[pct_col]) or 0.0, totais[pct_col]))
        corpo.append(cel)
    nums = list(numericas)
    if pct_col is not None:
        cab.insert(pct_col + 1, "% do total")
        nums.insert(pct_col + 1, True)
    rodape = None
    if totais:
        rodape = [("Total exibido" if parcial else "Total") if i == 0 else
                  (formatar(totais[i], formatos[i]) if i in totais else "") for i in range(len(colunas))]
        if pct_col is not None:
            rodape.insert(pct_col + 1, "100%")
            contas.append(f"“% do total” é {colunas[pct_col]} da linha dividido pelo total da tabela.")
        if parcial:
            contas.append("“Total exibido” soma só as linhas mostradas.")
    if cortada:
        avisos.append(f"{onde}: a tabela mostra as {MAX_LINHAS_TABELA} primeiras linhas; para a lista completa, "
                      "ofereça exportar_consulta.")
    return _tabela_dados(cab, corpo, nums, rodape), avisos, corpo


# ------------------------------------------------------------------ painéis de gráfico
def _grafico(p: Painel, res: Resultado, onde: str, destaques: List[str],
             contas: List[str]) -> Tuple[str, List[str], List[List[str]], str]:
    """Painel de gráfico: (HTML, avisos, primeiras linhas formatadas para a IA, nota do rodapé). Em `contas`, o que
    o programa calculou (média da linha, participação e "Outros")."""
    avisos: List[str] = []
    if not res.linhas:
        return f'<p class="vazio">{SEM_DADOS}</p>', avisos, [], ""
    idx = _series(res, onde)
    if p.tipo == "participacao":
        idx = idx[:1]
    formatos = [_formato_coluna(res.colunas[i], _eh_decimal(res, i), p.formato) for i in idx]
    fmt = formatos[0]
    if len(set(formatos)) > 1:
        fmt = p.formato or ""
    todas_rot = [rotulo(lin[0]) for lin in res.linhas]
    todas_vals = [[_numero(lin[i]) for lin in res.linhas] for i in idx]
    nomes = [str(res.colunas[i]) for i in idx]
    limite = MAX_ITENS.get(p.tipo, len(res.linhas))
    if p.tipo == "barras" and p.largura == "metade":
        limite = MAX_BARRAS_METADE
    nota = ""
    if p.tipo == "participacao":
        corpo_html = _participacao(todas_rot, todas_vals[0], fmt, p.titulo, p.largura == "inteira")
        rot_vis, vals_vis = todas_rot, todas_vals
        positivos = [v for v in todas_vals[0] if v is not None and v > 0]
        if positivos:
            contas.append(f"O % é a parte de cada item no total de {formatar(sum(positivos), fmt)}.")
        if len(positivos) > MAX_PARTES:
            contas.append(f"“Outros” junta os {len(positivos) - MAX_PARTES + 1} itens menores.")
        if any(v is not None and v < 0 for v in todas_vals[0]):
            contas.append("Itens com valor negativo não entram.")
        if res.cortado:
            nota = f"Participação calculada sobre as primeiras {LEITURA_MAXIMA} linhas da consulta: agrupe mais."
    else:
        rot_vis = todas_rot[:limite]
        vals_vis = [vs[:limite] for vs in todas_vals]
        if len(todas_rot) > limite:
            total_txt = f"mais de {len(todas_rot) - 1}" if res.cortado else str(len(todas_rot))
            nota = f"Mostrando os {limite} primeiros de {total_txt} itens, na ordem da consulta."
        series = list(zip(nomes, vals_vis))
        desenho = {"colunas": _svg_colunas, "barras": _svg_barras, "linha": _svg_linha}[p.tipo]
        corpo_html = desenho(rot_vis, series, fmt, p.largura == "inteira", p.titulo)
        if len(set(formatos)) > 1:  # medidas diferentes (R$ e quantidade) no mesmo eixo
            maximos = [max((abs(v) for v in vs if v is not None), default=0.0) for _, vs in series]
            ref = maximos[0]
            if any(ref and m and (m / ref >= 10 or m / ref <= 0.1) for m in maximos[1:]):
                avisos.append(f"{onde}: as séries têm escalas muito diferentes e a menor fica achatada; prefira um "
                              "painel para cada medida.")
        corpo_html = _legenda(nomes, linha=p.tipo == "linha") + corpo_html
        pontos = sum(v is not None for v in vals_vis[0])
        if p.tipo == "linha" and len(series) == 1 and pontos >= 3:
            contas.append(f"A linha tracejada é a média dos {pontos} pontos do gráfico.")
    # destaques calculados dos dados
    primeira = [v for v in todas_vals[0] if v is not None]
    if p.tipo == "barras" and not _parcial(p, res) and len(primeira) >= 5 and min(primeira) >= 0:
        total = sum(primeira)
        if total > 0:
            top3 = sum(sorted(primeira, reverse=True)[:3])
            destaques.append(f"{p.titulo}: os 3 maiores somam {_pct(top3, total)} do total de "
                             f"{formatar(total, fmt, compacto=True)} ({len(primeira)} itens).")
    elif p.tipo == "linha" and len(primeira) >= 3:
        pares = [(r, v) for r, v in zip(todas_rot, todas_vals[0]) if v is not None]
        maior = max(pares, key=lambda x: x[1])
        menor = min(pares, key=lambda x: x[1])
        media = sum(v for _, v in pares) / len(pares)
        destaques.append(f"{p.titulo}: maior {formatar(maior[1], fmt, compacto=True)} em {maior[0]}; menor "
                         f"{formatar(menor[1], fmt, compacto=True)} em {menor[0]}; média "
                         f"{formatar(media, fmt, compacto=True)}.")
    elif p.tipo == "participacao" and primeira and not _parcial(p, res):
        positivos = [(r, v) for r, v in zip(todas_rot, todas_vals[0]) if v is not None and v > 0]
        total = sum(v for _, v in positivos)
        if positivos and total > 0:
            r_max, v_max = max(positivos, key=lambda x: x[1])
            destaques.append(f"{p.titulo}: {r_max} responde por {_pct(v_max, total)} do total.")
    # tabela dos dados ("Ver dados") e amostra para a IA
    cab = [str(res.colunas[0])] + nomes
    ordem = list(range(len(rot_vis)))
    if p.tipo == "participacao":  # da maior parte para a menor, como na barra
        ordem.sort(key=lambda i: -(vals_vis[0][i] or 0.0))
    linhas_fmt = [[rot_vis[i]] + [formatar(vs[i], formatos[s] if len(set(formatos)) > 1 else fmt)
                                  for s, vs in enumerate(vals_vis)] for i in ordem]
    tabela = _tabela_dados(cab, linhas_fmt, [False] + [True] * len(nomes), classe="tab tab-mini")
    corpo_html += f'<details class="dados"><summary>Ver dados</summary>{tabela}</details>'
    return corpo_html, avisos, linhas_fmt, nota


# ------------------------------------------------------------------ montagem
def montar(pedido: Pedido, resultados: Dict[str, Resultado], cab: Cabecalho,
           sql_final: Optional[Dict[str, str]] = None) -> Montado:
    """Monta o HTML com os resultados de cada consulta (chaves de consultas()); DashboardInvalido quando um
    resultado não serve para o painel (coluna inexistente, sem coluna de valor)."""
    destaques: List[str] = []
    avisos: List[str] = []
    resumo: List[dict] = []
    blocos: List[Tuple[Painel, str, str]] = []
    explicacoes: List[Tuple[str, str, str]] = []  # (número, como é calculado, exemplo), na ordem da página
    comparados: List[str] = []               # formatos dos cartões que mostram variação
    linhas_ia = 0
    paineis = _larguras(pedido.paineis)
    for i, p in enumerate(paineis, 1):
        onde = f"painel {i}" + (f" ({p.titulo})" if p.titulo else "")
        res = resultados.get(f"p{i}") or Resultado([], [])
        item: dict = {"painel": i, "tipo": p.tipo, "titulo": p.titulo, "linhas": len(res.linhas)}
        nota = ""
        contas: List[str] = []
        if p.tipo == "cartoes":
            tend = {j: resultados[f"p{i}c{j}"] for j in range(1, len(p.cartoes) + 1) if f"p{i}c{j}" in resultados}
            valores: Dict[str, str] = {}
            explica: Dict[str, List[str]] = {}
            corpo, av = _cartoes(p, res, tend, onde, destaques, valores, explica, i)
            if p.criterio:
                explicacoes.append((p.titulo or "Todos os cartões", p.criterio, p.exemplo))
            explicacoes.extend((c.rotulo, _frases(c.calculo, *explica.get(c.rotulo, [])), c.exemplo)
                               for c in p.cartoes)
            comparados.extend(c.formato or p.formato for c in p.cartoes
                              if any(t.startswith(_COMPARADO) for t in explica.get(c.rotulo, [])))
            item["valores"] = valores
            linhas_ia += 1 if valores else 0
        elif p.tipo == "tabela":
            corpo, av, linhas_fmt = _tabela(p, res, onde, contas)
            item["primeiras"] = linhas_fmt[:AMOSTRA_IA]
            linhas_ia += len(item["primeiras"])
        else:
            corpo, av, linhas_fmt, nota = _grafico(p, res, onde, destaques, contas)
            item["primeiras"] = linhas_fmt[:AMOSTRA_IA]
            linhas_ia += len(item["primeiras"])
        if not res.linhas:
            item["sem_dados"] = True
        avisos.extend(av)
        resumo.append(item)
        if p.tipo != "cartoes":
            explicacoes.append((p.titulo, _frases(p.criterio, *contas), p.exemplo))
        blocos.append((p, corpo, _frases(nota, p.criterio)))
    destaques = destaques[:MAX_DESTAQUES]
    calculos = _como_calcula(explicacoes, comparados, bool(destaques))
    return Montado(_pagina(pedido, blocos, destaques, cab, sql_final or {}, calculos), resumo, destaques, avisos,
                   linhas_ia)


def _frases(*textos: str) -> str:
    """Junta os textos não vazios, cada um terminado em ponto."""
    return " ".join(t if t[-1] in ".!?" else t + "." for t in (x.strip() for x in textos) if t)


def _como_calcula(explicacoes: Sequence[Tuple[str, str, str]], comparados: Sequence[str],
                  com_destaques: bool) -> str:
    """Seção "Como os números são calculados", no fim da página: uma linha por cartão, gráfico e tabela e as
    regras gerais do que o programa calcula (variação, destaques e arredondamento). `comparados`: formatos dos
    cartões que mostram variação.

    Com exemplo fictício, o nome da linha ganha o ícone "i" e o exemplo aparece ao passar o mouse (ou ao focar);
    na impressão e no PDF, onde não há mouse, o exemplo sai escrito embaixo da explicação."""
    linhas = []
    for n, (nome, texto, exemplo) in enumerate(explicacoes, 1):
        if not exemplo:
            linhas.append(f"<tr><th scope=\"row\">{_e(nome)}</th><td>{_e(texto)}</td></tr>")
            continue
        ident = f"ex-{n}"
        linhas.append(f'<tr><th scope="row"><span class="calc-nome" tabindex="0" aria-describedby="{ident}">'
                      f'{_e(nome)}<span class="c-info" aria-hidden="true">i</span>'
                      f'<span class="ex-dica" role="tooltip" id="{ident}"><b>Exemplo fictício:</b> {_e(exemplo)}</span>'
                      f'</span></th><td>{_e(texto)}<span class="ex-impresso"><b>Exemplo fictício:</b> '
                      f'{_e(exemplo)}</span></td></tr>')
    regras = []
    # a dica do "i" só vale na tela: no papel e no PDF o exemplo já sai escrito, e a linha some
    dica_tela = "i: passe o mouse no nome (ou toque nele) para ver um exemplo com números fictícios."
    if any(exemplo for _, _, exemplo in explicacoes):
        regras.append(dica_tela)
    if any(f != "percentual" for f in comparados):
        regras.append("▲ e ▼: diferença entre o valor atual e o anterior, dividida pelo anterior.")
    if "percentual" in comparados:
        regras.append("p.p. (pontos percentuais): diferença entre dois percentuais. De 40% para 42% são 2 p.p.")
    if com_destaques:
        regras.append("Destaques: calculados pelo programa com os números desta página.")
    regras.append("Valores com “mil”, “mi” ou “bi” estão arredondados: passe o mouse para ver o valor exato.")
    return ('<section class="painel calculos"><h2>Como os números são calculados</h2>'
            f'<table class="tab tab-calc"><tbody>{"".join(linhas)}</tbody></table>'
            '<ul>' + "".join(f'<li class="so-tela">{_e(r)}</li>' if r == dica_tela else f"<li>{_e(r)}</li>"
                             for r in regras) + '</ul></section>')


def _larguras(paineis: Sequence[Painel]) -> List[Painel]:
    """Painéis com a largura final: o de meia largura que ficaria sozinho na linha ocupa a linha toda."""
    saida: List[Painel] = []
    aberto = False  # há um painel de meia largura esperando o par na linha
    for i, p in enumerate(paineis):
        if p.largura == "inteira":
            aberto = False
        elif aberto:
            aberto = False
        else:
            prox = paineis[i + 1] if i + 1 < len(paineis) else None
            if prox is None or prox.largura == "inteira":
                p = replace(p, largura="inteira")
            else:
                aberto = True
        saida.append(p)
    return saida


def _pagina(pedido: Pedido, blocos: List[Tuple[Painel, str, str]], destaques: List[str], cab: Cabecalho,
            sql_final: Dict[str, str], calculos: str) -> str:
    """Documento HTML completo."""
    agora = (cab.gerado_em or dt.datetime.now()).strftime("%d/%m/%Y %H:%M")
    secoes: List[str] = []
    faixa = ""
    if destaques:
        faixa = ('<section class="destaques" aria-label="Destaques"><h2>Destaques</h2><ul>'
                 + "".join(f"<li>{_e(d)}</li>" for d in destaques) + "</ul></section>")
    faixa_posta = False
    # legenda da IA ("Como ler este painel"): logo depois dos cartões, antes dos destaques e dos gráficos
    glossario = ""
    if pedido.legenda:
        glossario = ('<section class="painel glossario-painel" aria-label="Como ler este painel">'
                     '<h2>Como ler este painel</h2><dl class="glossario">'
                     + "".join(f"<div><dt>{_e(t)}</dt><dd>{_e(x)}</dd></div>" for t, x in pedido.legenda)
                     + "</dl></section>")
    glossario_posto = False
    grade: List[str] = []

    def fechar_grade() -> None:
        """Fecha a grade de painéis aberta (os cartões ocupam a largura toda, fora da grade)."""
        if grade:
            secoes.append('<section class="grade">' + "".join(grade) + "</section>")
            grade.clear()

    for n, (p, corpo, rodape) in enumerate(blocos):
        titulo = f"<h2>{_e(p.titulo)}</h2>" if p.titulo else ""
        pe = f'<p class="criterio">{_e(rodape)}</p>' if rodape else ""
        if p.tipo == "cartoes":
            fechar_grade()
            secoes.append(f'<section class="painel painel-cartoes">{titulo}{corpo}{pe}</section>')
            # linhas de cartões seguidas (ex.: clientes e receita) ficam juntas: legenda e destaques depois da última
            if n + 1 < len(blocos) and blocos[n + 1][0].tipo == "cartoes":
                continue
            if glossario and not glossario_posto:
                secoes.append(glossario)
                glossario_posto = True
            if not faixa_posta and faixa:
                secoes.append(faixa)
                faixa_posta = True
        else:
            classe = "inteira" if p.largura == "inteira" else "metade"
            grade.append(f'<section class="painel {classe} tipo-{p.tipo}">{titulo}{corpo}{pe}</section>')
    fechar_grade()
    if glossario and not glossario_posto:
        secoes.insert(0, glossario)
    if faixa and not faixa_posta:
        secoes.insert(0, faixa)
    analise = ""
    if pedido.analise:
        analise = ('<section class="analise" aria-label="Análise"><h2>Análise</h2>'
                   '<p class="nota-ia">Texto gerado por IA a partir dos dados: confira antes de decidir.</p><ul>'
                   + "".join(f"<li>{_e(a)}</li>" for a in pedido.analise) + "</ul></section>")
    consultas_html = "".join(f"<li><b>{_e(p.titulo or 'Indicadores')}</b><pre>{_e(sql_final.get(f'p{i}', p.query))}"
                             f"</pre></li>" for i, p in enumerate(pedido.paineis, 1))
    obs = ("<p>Dados pessoais (CPF, CNPJ, e-mail, telefone) aparecem mascarados por política da empresa.</p>"
           if cab.mascarado else "")
    rodape = (f'<footer class="sobre"><h2>Sobre este dashboard</h2>'
              f'<p>Retrato dos dados em {_e(agora)}: para atualizar, peça o dashboard de novo. Origem: '
              f'{_e(cab.origem)}, {_e(cab.empresa)}{", usuário do ERP " + _e(cab.usuario) if cab.usuario else ""}.</p>'
              + obs
              + f'<details><summary>Consultas usadas</summary><ol>{consultas_html}</ol></details>'
              f'<p class="gerado">Gerado pelo MCP SQL CEOSoftware {_e(cab.versao)}</p></footer>'
              # aviso da LGPD no fim da página (na tela); na impressão e no PDF ele vai no rodapé de cada folha,
              # pelo @page @bottom-center do CSS, e este fica oculto para não sair duas vezes na última folha
              f'<p class="lgpd">{_e(exportacao.RODAPE_LGPD)}</p>')
    descricao = f'<p class="desc">{_e(pedido.descricao)}</p>' if pedido.descricao else ""
    topo = (f'<header class="topo"><div><div class="marca">{_e(cab.empresa)}</div><h1>{_e(pedido.titulo)}</h1>'
            f'{descricao}</div><dl class="meta"><div><dt>Gerado em</dt><dd>{_e(agora)}</dd></div>'
            f'<div><dt>Origem</dt><dd>{_e(cab.origem)}</dd></div></dl></header>')
    return ("<!DOCTYPE html>\n<html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; "
            "img-src data:\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{_e(pedido.titulo)}</title><style>{_CSS}</style></head><body><main class=\"dash\">"
            + topo + "".join(secoes) + analise + calculos + rodape + "</main></body></html>\n")


def _vars(series: Sequence[str]) -> str:
    """Variáveis CSS das cores das séries."""
    return "".join(f"--s{i + 1}:{c};" for i, c in enumerate(series))


def _texto_css(texto: str) -> str:
    """Texto entre aspas para o `content` do CSS (escapa barra invertida, aspas e quebras de linha)."""
    return '"' + texto.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


_CSS = (
    ":root{color-scheme:light;--pagina:#f5f6f8;--sup:#ffffff;--tinta:#1f2933;--sec:#616e7c;--grade:#e7e9ee;"
    "--eixo:#c2c7cf;--borda:rgba(11,11,11,.10);--acento:#1d5fd1;--acento-suave:#e8f0fd;--outros:#9aa5b1;"
    "--bom:#006c10;--ruim:#b42318;--st-bom:#0aac23;--st-atencao:#fbb315;--st-critico:#dc3c3d;"
    + _vars(_SERIES_CLARO) + "}"
    "@media (prefers-color-scheme:dark){:root{color-scheme:dark;--pagina:#0b0b0b;--sup:#191919;--tinta:#efefef;"
    "--sec:#9c9c9c;--grade:#303030;--eixo:#474747;--borda:rgba(255,255,255,.10);--acento:#5b9cf5;"
    "--acento-suave:#1c2a40;--outros:#6b7280;--bom:#53c556;--ruim:#f07c7c;" + _vars(_SERIES_ESCURO) + "}}"
    "*{box-sizing:border-box}"
    "body{margin:0;background:var(--pagina);color:var(--tinta);font:14px/1.45 system-ui,-apple-system,"
    "\"Segoe UI\",sans-serif}"
    ".dash{max-width:1280px;margin:0 auto;padding:24px}"
    ".topo{display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap;"
    "padding:4px 0 18px;border-bottom:1px solid var(--grade);margin-bottom:20px}"
    ".marca{color:var(--acento);font-weight:600;font-size:12px;letter-spacing:.04em;text-transform:uppercase}"
    "h1{margin:4px 0 4px;font-size:26px;font-weight:650;line-height:1.2}"
    ".desc{margin:0;color:var(--sec)}"
    ".meta{display:flex;gap:24px;margin:0}.meta dt{color:var(--sec);font-size:12px}.meta dd{margin:0;font-weight:500}"
    "h2{margin:0 0 12px;font-size:15px;font-weight:600}"
    ".painel{background:var(--sup);border:1px solid var(--borda);border-radius:10px;padding:16px 18px;"
    "break-inside:avoid}"
    ".painel-cartoes{background:transparent;border:0;padding:0;margin-bottom:16px}"
    ".grade{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-bottom:16px}"
    ".grade .inteira{grid-column:1/-1}"
    ".cartoes{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}"
    ".cartao{background:var(--sup);border:1px solid var(--borda);border-radius:10px;padding:14px 16px;"
    "display:flex;flex-direction:column;gap:4px;min-width:0}"
    ".st-borda-atencao{box-shadow:inset 3px 0 0 var(--st-atencao)}.st-borda-critico{box-shadow:inset 3px 0 0 "
    "var(--st-critico)}"
    ".cartao{position:relative}.cartao:focus{outline:2px solid var(--acento);outline-offset:2px}"
    ".c-rotulo{color:var(--sec);font-size:13px}"
    # ícone "i" e explicação ao passar o mouse (ou focar/tocar): só CSS, a página não roda script
    ".c-info{display:inline-flex;align-items:center;justify-content:center;width:15px;height:15px;margin-left:6px;"
    "border:1px solid var(--eixo);border-radius:50%;color:var(--sec);font:italic 700 10px/1 Georgia,serif;"
    "vertical-align:1px;cursor:help}"
    ".c-dica,.ex-dica{position:absolute;z-index:20;left:0;top:calc(100% + 6px);width:max(100%,260px);"
    "max-width:360px;padding:9px 11px;border-radius:8px;background:var(--tinta);color:var(--sup);font-size:12.5px;"
    "font-weight:400;line-height:1.45;text-align:left;box-shadow:0 8px 24px rgba(0,0,0,.18);visibility:hidden;"
    "opacity:0;transition:opacity .15s,visibility .15s;pointer-events:none}"
    ".cartao:hover .c-dica,.cartao:focus .c-dica,.calc-nome:hover .ex-dica,.calc-nome:focus .ex-dica{"
    "visibility:visible;opacity:1;transition-delay:.2s}"
    ".c-ex{display:block;margin-top:6px}"
    ".calc-nome{position:relative;display:inline-block;cursor:help}.calc-nome:focus{outline:2px solid var(--acento);"
    "outline-offset:2px;border-radius:3px}.ex-impresso{display:none}"
    ".glossario-painel{margin-bottom:16px}"
    ".glossario{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px 22px;margin:0}"
    ".glossario div{border-left:3px solid var(--acento-suave);padding-left:10px}"
    ".glossario dt{font-weight:600}.glossario dd{margin:2px 0 0;color:var(--sec);font-size:13px}"
    ".c-texto{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}"
    ".c-valor{font-size:28px;font-weight:650;line-height:1.15}"
    ".c-delta{font-size:12.5px;font-weight:600}.c-delta.bom{color:var(--bom)}.c-delta.ruim{color:var(--ruim)}"
    ".c-delta.neutro{color:var(--sec)}.c-vs{color:var(--sec);font-weight:400}"
    ".meter{height:6px;border-radius:3px;background:var(--acento-suave);overflow:hidden;margin-top:4px}"
    ".meter span{display:block;height:100%;background:var(--acento);border-radius:3px}"
    ".c-sub{color:var(--sec);font-size:12.5px}"
    ".c-status{font-size:12.5px;font-weight:600;color:var(--tinta)}"
    ".st-ico{display:inline-block;width:1em}.st-normal .st-ico{color:var(--st-bom)}"
    ".st-atencao .st-ico{color:var(--st-atencao)}.st-critico .st-ico{color:var(--st-critico)}"
    ".spark{width:140px;height:34px;margin-top:4px}.spark-l{fill:none;stroke:var(--outros);stroke-width:2;"
    "stroke-linejoin:round;stroke-linecap:round}"
    ".destaques,.analise{background:var(--sup);border:1px solid var(--borda);border-radius:10px;padding:14px 18px;"
    "margin-bottom:16px}"
    ".destaques ul,.analise ul{margin:0;padding-left:18px}.destaques li,.analise li{margin:3px 0}"
    ".nota-ia{margin:-6px 0 8px;color:var(--sec);font-size:12.5px}"
    ".graf{width:100%;height:auto;display:block;overflow:visible}"
    ".graf text{font-family:inherit}"
    ".eixo{fill:var(--sec);font-size:11.5px;font-variant-numeric:tabular-nums}"
    ".rot{fill:var(--tinta);font-size:12px}.valor{fill:var(--tinta);font-size:11.5px;font-weight:600}"
    "line.gl{stroke:var(--grade);stroke-width:1}"
    "line.base{stroke:var(--eixo);stroke-width:1}"
    "line.ref{stroke:var(--sec);stroke-width:1.5;stroke-dasharray:6 4}"
    ".alvo{fill:transparent}.alvo:hover{fill:var(--tinta);fill-opacity:.04}"
    + "".join(f".f{i}{{fill:var(--s{i})}}.l{i}{{fill:none;stroke:var(--s{i});stroke-width:2;stroke-linejoin:round;"
              f"stroke-linecap:round}}.s{i}{{background:var(--s{i})}}" for i in range(1, 7))
    + ".area1{fill:var(--s1);fill-opacity:.10}.foutros{fill:var(--outros)}.foutros-bg{background:var(--outros)}"
    ".ponto{stroke:var(--sup);stroke-width:2}"
    ".txt-claro{fill:#fff;font-size:12px;font-weight:600}.txt-escuro{fill:#0b0b0b;font-size:12px;font-weight:600}"
    ".legenda{display:flex;flex-wrap:wrap;gap:4px 16px;list-style:none;margin:0 0 8px;padding:0;color:var(--sec);"
    "font-size:12.5px}"
    ".legenda li{display:flex;align-items:center;gap:6px}"
    ".chave{display:inline-block;width:10px;height:10px;border-radius:3px;flex:none}"
    ".chave-linha{height:3px;width:14px;border-radius:2px}"
    ".legenda-lista{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:6px}"
    ".legenda-lista li{display:flex;align-items:center;gap:8px}.legenda-lista .nome{flex:1;min-width:0;"
    "overflow:hidden;text-overflow:ellipsis;white-space:nowrap}"
    ".legenda-lista .num{font-variant-numeric:tabular-nums;color:var(--sec)}"
    ".vazio{color:var(--sec);margin:24px 0;text-align:center}"
    ".criterio{color:var(--sec);font-size:12px;margin:10px 0 0}"
    ".tab{width:100%;border-collapse:collapse;font-size:13px}"
    ".tab th{color:var(--sec);font-weight:500;text-align:left;border-bottom:1px solid var(--eixo);padding:6px 8px}"
    ".tab td{padding:6px 8px;border-bottom:1px solid var(--grade)}"
    ".tab tbody tr:nth-child(even) td{background:color-mix(in srgb,var(--sup) 96%,var(--tinta))}"
    ".tab tfoot td{font-weight:600;border-top:1px solid var(--eixo);border-bottom:0}"
    ".tab .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}"
    ".tab-mini{font-size:12px;margin-top:8px}"
    ".dados{margin-top:10px}.dados summary,.sobre summary{cursor:pointer;color:var(--acento);font-size:12.5px}"
    ".sobre{color:var(--sec);font-size:12.5px;border-top:1px solid var(--grade);margin-top:8px;padding-top:14px}"
    ".sobre h2{color:var(--tinta)}"
    ".calculos{margin-top:16px}.tab-calc th[scope=row]{width:26%;min-width:150px;vertical-align:top;font-weight:600;"
    "color:var(--tinta);border-bottom:1px solid var(--grade)}.tab-calc td{color:var(--sec)}"
    ".tab-calc tbody tr:nth-child(even) td{background:none}"
    ".calculos ul{color:var(--sec);font-size:12.5px;margin:12px 0 0;padding-left:18px}"
    ".sobre pre{white-space:pre-wrap;word-break:break-word;background:var(--sup);border:1px solid var(--borda);"
    "border-radius:6px;padding:8px;font:11.5px/1.4 Consolas,monospace}"
    ".gerado{margin-top:10px}"
    ".lgpd{margin:18px 0 0;font-size:7pt;font-style:italic;text-align:center;color:var(--sec)}"
    "@media screen and (max-width:820px){.grade{grid-template-columns:minmax(0,1fr)}.dash{padding:14px}"
    ".painel{overflow-x:auto}.painel-cartoes,.calculos{overflow:visible}}"  # tela estreita: a tabela larga rola dentro do painel, sem esticar a página

    # rodapé de cada folha impressa (e do PDF): o aviso da LGPD em fonte 7 itálica, centralizado
    "@page{size:A4 landscape;margin:8mm 8mm 14mm;@bottom-center{content:" + _texto_css(exportacao.RODAPE_LGPD)
    + ";font-family:'Segoe UI',system-ui,sans-serif;font-size:7pt;font-style:italic;text-align:center;"
    "vertical-align:middle;color:#616e7c}}"
    "@media print{:root{color-scheme:light;--pagina:#fff;--sup:#fff;--tinta:#1f2933;--sec:#616e7c;--grade:#e7e9ee;"
    "--eixo:#c2c7cf;--acento:#1d5fd1;--acento-suave:#e8f0fd;--outros:#9aa5b1;--bom:#006c10;--ruim:#b42318;"
    + _vars(_SERIES_CLARO) + "}.dash{max-width:none;padding:0}.dados,.sobre details{display:none}"
    ".painel,.cartao,.destaques,.analise{break-inside:avoid}.tab tfoot{display:table-row-group}"
    ".cartoes{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}.c-valor{font-size:21px}"
    # um pouco menor que na tela: cartões e a primeira linha de gráficos cabem na mesma folha
    "body{zoom:.78}.tab tbody tr:last-child{break-after:avoid}.destaques ul{columns:2;column-gap:32px}"
    ".destaques li{break-inside:avoid}.sobre{break-inside:avoid}.lgpd{display:none}"
    ".calculos{break-inside:auto}.calculos tr,.calculos li{break-inside:avoid}.calculos h2{break-after:avoid}"
    # sem mouse no papel: some o "i" e o popup, e o exemplo vai escrito na linha da seção de cálculos
    ".c-info,.c-dica,.ex-dica,.so-tela{display:none}.ex-impresso{display:block;margin-top:4px}"
    ".glossario-painel{break-inside:avoid}"
    "*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}"
)


# ------------------------------------------------------------------ arquivo
def abrir(caminho: Path) -> bool:
    """Abre o arquivo no programa padrão (o navegador, para .html); False se não conseguir."""
    try:
        os.startfile(str(caminho))  # type: ignore[attr-defined]  (só existe no Windows)
        return True
    except (OSError, AttributeError):
        return False
