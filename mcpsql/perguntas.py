"""
Perguntas prontas da CEOSoftware
================================
Lista de perguntas que o usuário escolhe no aplicativo de IA em vez de digitar. Ela aparece:
- no menu de prompts do MCP (Claude Desktop: botão "+"; Claude Code: /mcp__<perfil>__<id>);
- na ferramenta perguntas_prontas, para os aplicativos que não mostram esse menu (Codex, Antigravity).

Arquivos:
  C:\\CEOSoftware\\mcp-ceosoftware\\perguntas.json   lista em uso, comum a todos os usuários da máquina.
                                                    O instalar.ps1 copia a do pacote; a CSAPI manda as novas.
  mcpsql\\perguntas_padrao.json                      lista do pacote: vale quando a da pasta comum falta, é
                                                    inválida ou é mais velha.
  %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\perguntas_aviso.json      última versão avisada a este usuário.
  %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\perguntas_anteriores\\    cópias das listas substituídas (5 mais novas).

Atualização: a CEOSoftware publica uma versão nova no CSLicenca (Neon). Na verificação diária da licença o MCP
manda a versão que tem (perguntas_versao) e, se a CSAPI devolver uma maior (perguntas_atualizadas), regrava o
perguntas.json. A regravação troca o conteúdo no lugar, como a dos .key: na pasta comum os usuários só alteram
o conteúdo do arquivo (não apagam nem renomeiam). Uma lista inválida é recusada inteira e a atual continua.
O número publicado é o maior entre a última versão publicada + 1 e o `versao` do arquivo: ao mudar o conteúdo,
suba o `versao` de perguntas_padrao.json, para o pacote e o Neon terem o mesmo número (o MCP só aceita versão
maior que a sua, e a instalação grava na máquina o número do pacote).

Formato (as mesmas regras valem na publicação pelo CSLicenca):
  {"versao": 3, "atualizado_em": "2026-12-22 10:30", "perguntas": [
     {"id": "vendas_mes_vendedor", "titulo": "Vendas do mês por vendedor", "categoria": "Vendas",
      "area": "vendas", "texto": "Mostre o total vendido em {periodo} por vendedor...",
      "argumentos": [{"nome": "periodo", "descricao": "Mês (ex.: 12/2026)", "obrigatorio": false,
                      "padrao": "o mês atual"}]}]}
  `area` (opcional) é a chave de mcpsql/areas_erp.json: a pergunta some para quem não tem a área no ERP.
  `atualizado_em` (opcional) é a data e a hora da última mudança na lista (AAAA-MM-DD HH:MM). Serve para conferir
  se o arquivo é o mesmo já publicado; listas antigas, só com a data, continuam válidas.
  `complemento` (opcional, até 2.000 caracteres, sem {marcadores}) continua o `texto` quando ele não cabe nos
  2.000: o MCP junta os dois ao entregar a pergunta. Versões do MCP anteriores a 26.12.30 rev. 7 ignoram o campo
  e usam só o `texto`, que por isso precisa funcionar sozinho.

Segmentos (opcional): o ramo de atividade do cliente vem na licença (CSLicenca, SEGMENTOS_CSAGENTE). A lista
pode descrever cada segmento no topo e marcar perguntas do ramo:
  {"segmentos": {"auto_pecas": {"nome": "Auto peças", "orientacao": "Clientes perguntam por aplicação..."}},
   "perguntas": [{"id": "pecas_paradas", ..., "segmentos": ["auto_pecas", "auto_center"]}]}
  Pergunta com `segmentos` só aparece para licença de um desses segmentos; sem `segmentos`, para todos. A licença
  com o segmento 'ceosoftware' (uso interno da CEOSoftware) vê as perguntas de todos os segmentos.
  A `orientacao` do segmento do cliente entra nas instruções da IA (como ler os dados daquele ramo).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from mcpsql.configuracao import pasta_padrao

_log = logging.getLogger(__name__)

PASTA_COMUM = Path(r"C:\CEOSoftware\mcp-ceosoftware")
ARQUIVO = "perguntas.json"
PADRAO = Path(__file__).with_name("perguntas_padrao.json")
ARQUIVO_AVISO = "perguntas_aviso.json"
PASTA_COPIAS = "perguntas_anteriores"
MAX_COPIAS = 5

MAX_BYTES = 256 * 1024
MAX_PERGUNTAS = 200
MAX_ARGUMENTOS = 5
MAX_TITULO = 80
MAX_CATEGORIA = 40
MAX_TEXTO = 2000
MAX_COMPLEMENTO = 2000        # continuação do texto (ignorada pelas versões antigas, que usam só o texto)
MAX_DESCRICAO_ARG = 120
MAX_PADRAO_ARG = 80
RE_ID = re.compile(r"^[a-z0-9_]{1,48}$")
RE_ARG = re.compile(r"^[a-z0-9_]{1,32}$")
RE_MARCADOR = re.compile(r"\{([^{}]*)\}")
NAO_INFORMADO = "(não informado)"
RE_SEGMENTO = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_SEGMENTOS = 20            # segmentos descritos no topo da lista
MAX_SEGMENTOS_PERGUNTA = 10   # segmentos marcados numa pergunta
MAX_NOME_SEGMENTO = 60
MAX_ORIENTACAO = 1200
# Depois de uma atualização, cada processo do MCP (um por perfil e por aplicativo) repete o aviso na sua primeira
# resposta durante este tempo: uma conversa em segundo plano (tarefa agendada) não consome o aviso de todo.
JANELA_AVISO = timedelta(hours=24)
# Segmento de uso interno (analistas e diretoria da CEOSoftware): vê as perguntas de todos os segmentos.
SEGMENTO_TODOS = "ceosoftware"


class PerguntasInvalidas(ValueError):
    """Lista de perguntas fora do formato (a mensagem diz o que corrigir)."""


@dataclass(frozen=True)
class Argumento:
    """Um campo preenchível de uma pergunta pronta (ex.: "período"), mostrado como formulário pelo aplicativo
    de IA quando `obrigatorio` ou com `padrao` quando deixado em branco."""
    nome: str
    descricao: str = ""
    obrigatorio: bool = False
    padrao: str = ""


@dataclass(frozen=True)
class Pergunta:
    """Uma pergunta pronta da lista: `texto` é o modelo com marcadores ({periodo}), preenchidos por `montar`."""
    id: str
    titulo: str
    categoria: str
    texto: str
    area: str = ""
    argumentos: Tuple[Argumento, ...] = ()
    segmentos: Tuple[str, ...] = ()  # vazio = pergunta geral, para todos os segmentos
    complemento: str = ""            # continuação do texto, sem marcadores

    @property
    def texto_inteiro(self) -> str:
        """`texto` seguido do `complemento` (se houver), com os marcadores ainda no lugar."""
        return f"{self.texto}\n\n{self.complemento}" if self.complemento else self.texto

    def montar(self, valores: Optional[Dict[str, Any]] = None) -> str:
        """Texto com os argumentos trocados; o vazio usa o `padrao` do argumento. Levanta ValueError se faltar um
        obrigatório."""
        valores = valores or {}
        finais: Dict[str, str] = {}
        for a in self.argumentos:
            v = str(valores.get(a.nome) or "").strip()
            if not v and a.obrigatorio:
                raise ValueError(f"Informe {a.nome}" + (f" ({a.descricao})" if a.descricao else "") + ".")
            finais[a.nome] = v or a.padrao or NAO_INFORMADO
        return RE_MARCADOR.sub(lambda m: finais.get(m.group(1), m.group(0)), self.texto_inteiro)

    def resumo(self) -> str:
        """Texto com os marcadores no lugar ({periodo} vira 'periodo'), para descrições curtas."""
        return RE_MARCADOR.sub(lambda m: m.group(1), self.texto)


@dataclass(frozen=True)
class Segmento:
    """Um ramo de atividade descrito na lista: `orientacao` diz à IA como ler os dados desse ramo."""
    chave: str
    nome: str
    orientacao: str = ""


@dataclass(frozen=True)
class Catalogo:
    """A lista de perguntas prontas lida (ou vazia, em VAZIO), com `ids` pronto para busca por `pergunta`."""
    versao: int
    perguntas: Tuple[Pergunta, ...] = ()
    atualizado_em: str = ""
    origem: str = ""  # caminho do arquivo lido ("" = nenhuma lista válida)
    ids: Dict[str, Pergunta] = field(default_factory=dict, compare=False, repr=False)
    segmentos: Tuple[Segmento, ...] = ()

    def pergunta(self, id_: str) -> Optional[Pergunta]:
        """A pergunta com este id, ou None se não existir na lista."""
        return self.ids.get(id_)

    def segmento(self, chave: str) -> Optional[Segmento]:
        """O segmento com esta chave, ou None se a lista não o descrever."""
        return next((s for s in self.segmentos if s.chave == chave), None)


VAZIO = Catalogo(0)


# ------------------------------------------------------------------ validação
def _texto(valor: Any, campo: str, maximo: int, obrigatorio: bool = True) -> str:
    """Confere e devolve `valor` como texto não vazio (salvo se `obrigatorio=False`) até `maximo` caracteres;
    levanta PerguntasInvalidas, citando `campo`, se o formato ou o tamanho não servirem."""
    if valor is None and not obrigatorio:
        return ""
    if not isinstance(valor, str):
        raise PerguntasInvalidas(f"{campo}: precisa ser texto.")
    valor = valor.strip()
    if obrigatorio and not valor:
        raise PerguntasInvalidas(f"{campo}: não pode ficar vazio.")
    if len(valor) > maximo:
        raise PerguntasInvalidas(f"{campo}: até {maximo} caracteres (tem {len(valor)}).")
    return valor


def _argumentos(valor: Any, onde: str) -> Tuple[Argumento, ...]:
    """Valida a lista de argumentos de uma pergunta (até MAX_ARGUMENTOS) e devolve as tuplas Argumento;
    levanta PerguntasInvalidas, citando `onde`, se o formato não servir."""
    if valor is None:
        return ()
    if not isinstance(valor, list):
        raise PerguntasInvalidas(f"{onde}.argumentos: precisa ser uma lista.")
    if len(valor) > MAX_ARGUMENTOS:
        raise PerguntasInvalidas(f"{onde}.argumentos: até {MAX_ARGUMENTOS} argumentos.")
    saida: List[Argumento] = []
    for i, a in enumerate(valor, 1):
        lugar = f"{onde}.argumentos[{i}]"
        if not isinstance(a, dict):
            raise PerguntasInvalidas(f"{lugar}: precisa ser um objeto.")
        nome = a.get("nome")
        if not isinstance(nome, str) or not RE_ARG.match(nome):
            raise PerguntasInvalidas(f"{lugar}.nome: use só letras minúsculas sem acento, números e _ (até 32).")
        if any(x.nome == nome for x in saida):
            raise PerguntasInvalidas(f"{lugar}.nome: '{nome}' repetido.")
        obrigatorio = a.get("obrigatorio", False)
        if not isinstance(obrigatorio, bool):
            raise PerguntasInvalidas(f"{lugar}.obrigatorio: use true ou false.")
        saida.append(Argumento(nome, _texto(a.get("descricao"), f"{lugar}.descricao", MAX_DESCRICAO_ARG, False),
                               obrigatorio, _texto(a.get("padrao"), f"{lugar}.padrao", MAX_PADRAO_ARG, False)))
    return tuple(saida)


def _segmentos(valor: Any, chaves_validas: Optional[Iterable[str]]) -> Tuple[Segmento, ...]:
    """Valida o objeto `segmentos` do topo da lista ({chave: {nome, orientacao}}). `chaves_validas`: as do
    CSLicenca, na publicação (chave desconhecida é recusada); no MCP, sem elas, só o formato é conferido."""
    if valor is None:
        return ()
    if not isinstance(valor, dict):
        raise PerguntasInvalidas("segmentos: precisa ser um objeto {chave: {nome, orientacao}}.")
    if len(valor) > MAX_SEGMENTOS:
        raise PerguntasInvalidas(f"segmentos: até {MAX_SEGMENTOS} (tem {len(valor)}).")
    validas = set(chaves_validas) if chaves_validas is not None else None
    saida: List[Segmento] = []
    for chave, s in valor.items():
        lugar = f"segmentos.{chave}"
        if not RE_SEGMENTO.match(chave):
            raise PerguntasInvalidas(f"{lugar}: use só letras minúsculas sem acento, números e _ (até 40).")
        if validas is not None and chave not in validas:
            raise PerguntasInvalidas(f"{lugar}: segmento que não existe no CSLicenca.")
        if not isinstance(s, dict):
            raise PerguntasInvalidas(f"{lugar}: precisa ser um objeto com nome e orientacao.")
        saida.append(Segmento(chave, _texto(s.get("nome"), f"{lugar}.nome", MAX_NOME_SEGMENTO),
                              _texto(s.get("orientacao"), f"{lugar}.orientacao", MAX_ORIENTACAO, False)))
    return tuple(saida)


def _segmentos_pergunta(valor: Any, onde: str, descritos: Iterable[str]) -> Tuple[str, ...]:
    """Valida a lista `segmentos` de uma pergunta: cada chave precisa estar descrita no topo da lista."""
    if valor is None:
        return ()
    if not isinstance(valor, list) or not all(isinstance(s, str) for s in valor):
        raise PerguntasInvalidas(f"{onde}.segmentos: precisa ser uma lista de chaves.")
    if not valor:
        raise PerguntasInvalidas(f"{onde}.segmentos: lista vazia (tire o campo para a pergunta valer para todos).")
    if len(valor) > MAX_SEGMENTOS_PERGUNTA:
        raise PerguntasInvalidas(f"{onde}.segmentos: até {MAX_SEGMENTOS_PERGUNTA}.")
    if len(set(valor)) != len(valor):
        raise PerguntasInvalidas(f"{onde}.segmentos: segmento repetido.")
    faltam = [s for s in valor if s not in set(descritos)]
    if faltam:
        raise PerguntasInvalidas(f"{onde}.segmentos: '{faltam[0]}' não está descrito em segmentos, no topo da lista.")
    return tuple(valor)


def validar(dados: Any, areas: Optional[Iterable[str]] = None, origem: str = "",
            chaves_segmento: Optional[Iterable[str]] = None) -> Catalogo:
    """Confere o formato e devolve o catálogo. `areas`: chaves válidas de areas_erp.json (na publicação a área
    desconhecida é recusada; no MCP, sem `areas`, ela só esconde a pergunta). `chaves_segmento`: as chaves de
    segmento do CSLicenca, na publicação. Levanta PerguntasInvalidas."""
    if not isinstance(dados, dict):
        raise PerguntasInvalidas("o arquivo precisa ser um objeto JSON com 'versao' e 'perguntas'.")
    versao = dados.get("versao")
    if not isinstance(versao, int) or isinstance(versao, bool) or versao < 1:
        raise PerguntasInvalidas("versao: precisa ser um número inteiro a partir de 1.")
    lista = dados.get("perguntas")
    if not isinstance(lista, list):
        raise PerguntasInvalidas("perguntas: precisa ser uma lista.")
    if len(lista) > MAX_PERGUNTAS:
        raise PerguntasInvalidas(f"perguntas: até {MAX_PERGUNTAS} (tem {len(lista)}).")
    validas = set(areas) if areas is not None else None
    segmentos = _segmentos(dados.get("segmentos"), chaves_segmento)
    descritos = [s.chave for s in segmentos]
    perguntas: List[Pergunta] = []
    ids: Dict[str, Pergunta] = {}
    for i, p in enumerate(lista, 1):
        onde = f"perguntas[{i}]"
        if not isinstance(p, dict):
            raise PerguntasInvalidas(f"{onde}: precisa ser um objeto.")
        id_ = p.get("id")
        if not isinstance(id_, str) or not RE_ID.match(id_):
            raise PerguntasInvalidas(f"{onde}.id: use só letras minúsculas sem acento, números e _ (até 48).")
        onde = f"pergunta '{id_}'"
        if id_ in ids:
            raise PerguntasInvalidas(f"{onde}: id repetido.")
        area = _texto(p.get("area"), f"{onde}.area", 60, False)
        if area and validas is not None and area not in validas:
            raise PerguntasInvalidas(f"{onde}.area: '{area}' não existe no dicionário de áreas do ERP.")
        args = _argumentos(p.get("argumentos"), onde)
        texto = _texto(p.get("texto"), f"{onde}.texto", MAX_TEXTO)
        marcadores = set(RE_MARCADOR.findall(texto))
        nomes = {a.nome for a in args}
        if marcadores - nomes:
            raise PerguntasInvalidas(f"{onde}.texto: {{{sorted(marcadores - nomes)[0]}}} não está nos argumentos.")
        if nomes - marcadores:
            raise PerguntasInvalidas(f"{onde}.argumentos: '{sorted(nomes - marcadores)[0]}' não aparece no texto.")
        complemento = _texto(p.get("complemento"), f"{onde}.complemento", MAX_COMPLEMENTO, False)
        if RE_MARCADOR.search(complemento):
            # as versões antigas validam os marcadores só no texto: no complemento eles não seriam trocados
            raise PerguntasInvalidas(f"{onde}.complemento: não use {{marcadores}}; eles ficam no texto.")
        perg = Pergunta(id_, _texto(p.get("titulo"), f"{onde}.titulo", MAX_TITULO),
                        _texto(p.get("categoria") or "Geral", f"{onde}.categoria", MAX_CATEGORIA), texto, area, args,
                        _segmentos_pergunta(p.get("segmentos"), onde, descritos), complemento)
        perguntas.append(perg)
        ids[id_] = perg
    return Catalogo(versao, tuple(perguntas), _texto(dados.get("atualizado_em"), "atualizado_em", 30, False),
                    origem, ids, segmentos)


def _ler_arquivo(caminho: Path) -> Catalogo:
    """Catálogo de um arquivo. Levanta OSError ou PerguntasInvalidas."""
    bruto = caminho.read_bytes()
    if len(bruto) > MAX_BYTES:
        raise PerguntasInvalidas(f"arquivo maior que {MAX_BYTES // 1024} KB.")
    try:
        dados = json.loads(bruto.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise PerguntasInvalidas(f"JSON inválido: {e}") from e
    return validar(dados, origem=str(caminho))


def ler(pasta: Optional[Path] = None, padrao: Optional[Path] = None) -> Catalogo:
    """Lista em uso: a da pasta comum ou a do pacote, a de versão maior; nenhuma válida = VAZIO."""
    melhor = VAZIO
    for caminho in ((pasta or PASTA_COMUM) / ARQUIVO, padrao or PADRAO):
        try:
            cat = _ler_arquivo(caminho)
        except FileNotFoundError:
            continue
        except (OSError, PerguntasInvalidas) as e:
            _log.warning("perguntas prontas ignoradas (%s): %s", caminho, e)
            continue
        if cat.versao > melhor.versao:
            melhor = cat
    return melhor


def versao_local(pasta: Optional[Path] = None) -> int:
    """Versão da lista em uso (mandada à CSAPI na verificação da licença)."""
    return ler(pasta).versao


# ------------------------------------------------------------------ atualização vinda da CSAPI
def _guardar_copia(conteudo: bytes, pasta: Path) -> None:
    """Guarda `conteudo` (a lista anterior) com data e hora no nome, em `pasta`, mantendo só as MAX_COPIAS
    mais recentes (como as cópias de licença)."""
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"perguntas_{datetime.now():%Y%m%d-%H%M%S-%f}.json").write_bytes(conteudo)
    for antiga in sorted(pasta.glob("perguntas_*.json"))[:-MAX_COPIAS]:
        try:
            antiga.unlink()
        except OSError:
            pass


def _regravar(caminho: Path, conteudo: bytes) -> None:
    """Troca o conteúdo no lugar, sem temporário nem renomear (veja o início do módulo)."""
    with open(caminho, "r+b") as f:
        f.seek(0)
        f.write(conteudo)
        f.truncate()


def aplicar_atualizacao(novo: Any, pasta: Optional[Path] = None, pasta_copias: Optional[Path] = None,
                        padrao: Optional[Path] = None) -> str:
    """Grava a lista devolvida pela CSAPI ({"versao": N, "conteudo": {...}}) se ela for válida e mais nova.

    Devolve "" quando não havia nada a fazer, ou o texto para a auditoria ("versão 3 gravada (25 perguntas)" ou o
    motivo da recusa). Nunca levanta exceção: as perguntas não podem atrapalhar a verificação da licença."""
    if not novo:
        return ""
    try:
        if not isinstance(novo, dict):
            raise PerguntasInvalidas("resposta da CSAPI fora do formato.")
        conteudo = novo.get("conteudo")
        if isinstance(conteudo, str):
            conteudo = json.loads(conteudo)
        cat = validar(conteudo)
        if novo.get("versao") is not None and novo.get("versao") != cat.versao:
            raise PerguntasInvalidas("a versão da resposta não confere com a do conteúdo.")
        pasta = pasta or PASTA_COMUM
        atual = ler(pasta, padrao)
        if cat.versao <= atual.versao:
            return ""
        bruto = (json.dumps(conteudo, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if len(bruto) > MAX_BYTES:
            raise PerguntasInvalidas(f"lista maior que {MAX_BYTES // 1024} KB.")
        destino = pasta / ARQUIVO
        anterior: Optional[bytes] = None
        if destino.exists():
            anterior = destino.read_bytes()
            _guardar_copia(anterior, pasta_copias or (pasta_padrao() / PASTA_COPIAS))
            _regravar(destino, bruto)
        else:
            destino.write_bytes(bruto)
        try:
            if _ler_arquivo(destino).versao != cat.versao:
                raise PerguntasInvalidas("o arquivo gravado não confere")
        except (OSError, PerguntasInvalidas):
            if anterior is not None:
                _regravar(destino, anterior)
            raise
        return f"versão {cat.versao} gravada ({len(cat.perguntas)} perguntas)"
    except PermissionError:
        return ("sem permissão para regravar " + str((pasta or PASTA_COMUM) / ARQUIVO)
                + " (rode o instalar.ps1 de novo para liberar)")
    except (OSError, ValueError) as e:  # PerguntasInvalidas é ValueError
        return f"lista recusada: {getattr(e, 'strerror', None) or e}"


# ------------------------------------------------------------------ filtro e aviso
def liberadas(cat: Catalogo, areas_conhecidas: Iterable[str], areas_bloqueadas: Iterable[str],
              segmentos: Iterable[str] = ()) -> List[Pergunta]:
    """Perguntas que o usuário pode ver: sem área, ou com área conhecida e não bloqueada no ERP; e gerais (sem
    segmento) ou de um dos `segmentos` da licença (com SEGMENTO_TODOS, de todos). As do segmento vêm primeiro, por
    serem as do ramo dele. As permissões do ERP valem também para SEGMENTO_TODOS."""
    conhecidas, bloqueadas, dele = set(areas_conhecidas), set(areas_bloqueadas), set(segmentos)
    todos = SEGMENTO_TODOS in dele
    vistas = [p for p in cat.perguntas
              if (not p.area or (p.area in conhecidas and p.area not in bloqueadas))
              and (not p.segmentos or todos or dele.intersection(p.segmentos))]
    return sorted(vistas, key=lambda p: not p.segmentos)


def segmentos_do_cliente(cat: Catalogo, segmentos: Iterable[str]) -> List[Segmento]:
    """Segmentos da licença descritos na lista, na ordem da licença (os não descritos ficam de fora)."""
    return [s for s in (cat.segmento(c) for c in segmentos) if s is not None]


def caminho_aviso() -> Path:
    """Caminho do arquivo que guarda, por usuário do Windows, a última versão de perguntas já avisada."""
    return pasta_padrao() / ARQUIVO_AVISO


def _ler_aviso(caminho: Path) -> Tuple[Optional[int], Optional[datetime]]:
    """(última versão avisada a este usuário, quando o aviso começou); (None, None) se o arquivo faltar ou vier
    corrompido. Sem a data (lista da instalação, ou arquivo de versão anterior do MCP), o aviso não se repete."""
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        v = dados.get("versao_avisada")
        quando = dados.get("avisado_em")
        try:
            data = datetime.fromisoformat(quando) if isinstance(quando, str) else None
        except ValueError:
            data = None
        return (v if isinstance(v, int) else None), data
    except (OSError, ValueError, AttributeError):
        return None, None


def _versao_avisada(caminho: Path) -> Optional[int]:
    """Última versão já avisada a este usuário (None se o arquivo faltar ou vier corrompido)."""
    return _ler_aviso(caminho)[0]


def marcar_avisado(versao: int, caminho: Optional[Path] = None, quando: Optional[datetime] = None) -> None:
    """Grava `versao` como a última avisada a este usuário. `quando`: início do aviso, que os outros processos
    repetem durante JANELA_AVISO; sem ele (lista da instalação), ninguém repete."""
    caminho = caminho or caminho_aviso()
    dados: Dict[str, Any] = {"versao_avisada": versao}
    if quando is not None:
        dados["avisado_em"] = quando.replace(microsecond=0).isoformat()
    try:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps(dados), encoding="utf-8")
    except OSError:
        pass


def iniciar_aviso(versao: int, caminho: Optional[Path] = None) -> None:
    """Na primeira vez do usuário, a lista que veio na instalação não gera aviso."""
    caminho = caminho or caminho_aviso()
    if versao and _versao_avisada(caminho) is None:
        marcar_avisado(versao, caminho)


def aviso_pendente(versao: int, caminho: Optional[Path] = None) -> bool:
    """True quando a lista em uso é mais nova que a última avisada a este usuário do Windows."""
    avisada = _versao_avisada(caminho or caminho_aviso())
    return bool(versao) and avisada is not None and versao > avisada


class Acompanhamento:
    """Lista em uso por este processo do MCP. O arquivo é comum aos perfis e aos usuários: outro processo pode
    atualizá-lo, então `atualizar` relê quando a data ou o tamanho do arquivo mudam (nunca volta para uma versão
    menor, por exemplo ao ler o arquivo no meio de uma gravação)."""

    def __init__(self, pasta: Optional[Path] = None, aviso: Optional[Path] = None, padrao: Optional[Path] = None):
        """Lê a lista de `pasta` (ou a pasta comum padrão) e marca a versão lida como já avisada, se for a
        primeira vez deste usuário."""
        self._pasta = pasta or PASTA_COMUM
        self._aviso = aviso
        self._padrao = padrao
        self._avisou: Optional[int] = None  # versão já avisada por este processo
        self._marca = self._marca_arquivo()
        self.catalogo = ler(self._pasta, padrao)
        iniciar_aviso(self.catalogo.versao, aviso)

    def _marca_arquivo(self) -> Optional[Tuple[int, int]]:
        """Data de modificação e tamanho do arquivo de perguntas, para saber se mudou desde a última leitura."""
        try:
            st = (self._pasta / ARQUIVO).stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def atualizar(self) -> bool:
        """Relê o arquivo se ele mudou. True quando a versão em uso subiu."""
        marca = self._marca_arquivo()
        if marca == self._marca:
            return False
        self._marca = marca
        novo = ler(self._pasta, self._padrao)
        if novo.versao > self.catalogo.versao:
            self.catalogo = novo
            return True
        return False

    def aviso(self, agora: Optional[datetime] = None) -> str:
        """Texto do aviso ("" = nada a avisar). A primeira resposta depois da atualização marca a versão como
        avisada a este usuário do Windows; durante JANELA_AVISO, a primeira resposta de cada outro processo (outro
        perfil ou aplicativo) repete o aviso, porque a primeira pode ter ido para uma conversa que o usuário não viu
        (tarefa agendada). Cada processo avisa no máximo uma vez por versão."""
        cat = self.catalogo
        if not cat.versao or self._avisou == cat.versao:
            return ""
        agora = agora or datetime.now()
        caminho = self._aviso or caminho_aviso()
        avisada, quando = _ler_aviso(caminho)
        if avisada is not None and cat.versao > avisada:
            marcar_avisado(cat.versao, caminho, agora)
        elif not (avisada == cat.versao and quando is not None and timedelta(0) <= agora - quando < JANELA_AVISO):
            return ""
        self._avisou = cat.versao
        return (f"AVISO AO USUÁRIO (repasse no início da resposta): as perguntas prontas da CEOSoftware foram "
                f"atualizadas para a versão {cat.versao} ({len(cat.perguntas)} perguntas). Elas ficam no menu de "
                "perguntas do aplicativo (no Claude Desktop, botão +) ou pedindo 'quais perguntas prontas existem?'. "
                "Se as novas não aparecerem no menu, feche e abra o aplicativo.")
