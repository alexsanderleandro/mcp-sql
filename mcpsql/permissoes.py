"""Áreas do ERP liberadas para o usuário, pelas rotinas do menu (tabela MenuEstrutura).

No ERP, cada usuário tem rotinas liberadas ou bloqueadas (MenuEstrutura.LiberadoSN, por NomeSistema). O banco não
liga rotina a tabela, então o dicionário mcpsql/areas_erp.json agrupa rotinas e objetos (tabelas e views) em áreas:

- a área segue as suas rotinas de CONSULTA (mnuCns*): uma consulta bloqueada em QUALQUER NomeSistema em que o usuário
  a tem não conta. A área fica liberada se pelo menos uma consulta dela estiver liberada em todos esses sistemas.
  As consultas de 'nao_decidem' (ex.: mnuCnsNotasFiscais, que mostra notas de vários tipos) ficam na área mas não
  decidem;
  A empresa usa um sistema só (ex.: WinConte ou o Gestão); no que ela não usa, a rotina costuma nem existir para o
  usuário, e só contam os sistemas em que ele tem a rotina;
- se o usuário não tem nenhuma consulta da área (a área não tem consulta, ou ela só existe num sistema que ele não
  tem), vale a regra geral: a área fica liberada se QUALQUER rotina dela estiver liberada em QUALQUER sistema
  (botões, painéis e relatórios que juntam duas áreas não entram nas rotinas de área nenhuma);
- se o usuário não tem NENHUMA rotina da área (ex.: pedidos de venda, que só existem no CSLogis e no CSPedido), ele não
  usa o sistema da área, e a área não se aplica a ele. Usuário sem nenhuma rotina no menu fica com tudo bloqueado;
- área cujas rotinas não existem na MenuEstrutura daquele banco não é aplicada (outra versão do ERP);
- um objeto em duas áreas fica bloqueado se qualquer uma delas estiver bloqueada;
- banco sem a tabela MenuEstrutura: o recurso fica desligado; erro ao ler: todas as áreas ficam bloqueadas.

O bloqueio é por nome de objeto: dados de uma área que apareçam em objetos fora do dicionário não são barrados.
"""
from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from .sql_guard import normalizar_nome

ARQUIVO_AREAS = Path(__file__).with_name("areas_erp.json")

SQL_ROTINAS = ("SELECT NomeRotina, MAX(CAST(LiberadoSN AS int)), MIN(CAST(LiberadoSN AS int)) "
               "FROM dbo.MenuEstrutura WITH (NOLOCK) WHERE CodUsuario = ? GROUP BY NomeRotina")
SQL_ROTINAS_EXISTENTES = "SELECT DISTINCT NomeRotina FROM dbo.MenuEstrutura WITH (NOLOCK)"
SQL_TEM_MENU = "SELECT OBJECT_ID(N'dbo.MenuEstrutura')"

ATIVO, DESLIGADO, FALHA = "ativo", "desligado", "falha"

PREFIXO_CONSULTA = "mnucns"  # rotinas de consulta do menu (mnuCnsContasReceber, mnuCnsNotaSaida...)


@dataclass(frozen=True)
class Area:
    """Uma área do dicionário areas_erp.json: fica liberada se o usuário tiver, liberada em algum sistema, ao
    menos uma rotina de consulta que decide (`rotinas`, descontadas as de `nao_decidem`)."""
    chave: str
    descricao: str
    grupo: str  # Financeiro, Comercial, Cadastros...: só para mostrar (o bloqueio é por área)
    rotinas: Tuple[str, ...]  # padrões normalizados (minúsculas), aceitam * e ?
    objetos: Tuple[str, ...]
    nao_decidem: Tuple[str, ...] = ()  # consultas que ficam na área mas não decidem a liberação


def _padroes(valores: Iterable[str]) -> Tuple[str, ...]:
    """Normaliza cada valor não vazio de `valores` (minúsculas) para comparar com fnmatch."""
    return tuple(normalizar_nome(v) for v in valores if str(v or "").strip())


def carregar_areas(caminho: Optional[Path] = None) -> Dict[str, Area]:
    """Áreas do dicionário (areas_erp.json). Levanta ValueError se o arquivo estiver malformado."""
    dados = json.loads(Path(caminho or ARQUIVO_AREAS).read_text(encoding="utf-8"))
    areas = dados.get("areas") if isinstance(dados, dict) else None
    if not isinstance(areas, dict) or not areas:
        raise ValueError("areas_erp.json sem a chave 'areas'.")
    saida = {}
    for chave, a in areas.items():
        if not isinstance(a, dict) or not a.get("rotinas") or not a.get("objetos"):
            raise ValueError(f"areas_erp.json: a área {chave!r} precisa de 'rotinas' e 'objetos'.")
        saida[chave] = Area(chave, str(a.get("descricao") or chave), str(a.get("grupo") or ""),
                            _padroes(a["rotinas"]), _padroes(a["objetos"]), _padroes(a.get("nao_decidem") or ()))
    return saida


@dataclass(frozen=True)
class RotinasUsuario:
    """Rotinas do menu de um usuário. Os três primeiros conjuntos têm os nomes normalizados (minúsculas).

    liberadas: liberadas em pelo menos um NomeSistema; sem_bloqueio: liberadas em todos os NomeSistema em que o usuário
    tem a rotina; do_usuario: as que ele tem em algum NomeSistema; existentes: todas as do banco (qualquer usuário).
    """
    liberadas: FrozenSet[str]
    sem_bloqueio: FrozenSet[str]
    do_usuario: FrozenSet[str]
    existentes: FrozenSet[str]

    @classmethod
    def de_linhas(cls, linhas: Iterable[Sequence], existentes: Iterable[str]) -> "RotinasUsuario":
        """linhas: (NomeRotina, LiberadoSN máximo, LiberadoSN mínimo) do usuário. Uma linha por NomeSistema também
        serve: (rotina, valor, valor)."""
        maximo: Dict[str, int] = {}
        minimo: Dict[str, int] = {}
        for rotina, liberado_max, liberado_min in linhas:
            n = normalizar_nome(rotina)
            maximo[n] = max(maximo.get(n, 0), 1 if liberado_max else 0)
            minimo[n] = min(minimo.get(n, 1), 1 if liberado_min else 0)
        return cls(frozenset(n for n, v in maximo.items() if v), frozenset(n for n, v in minimo.items() if v),
                   frozenset(maximo), frozenset(str(r) for r in existentes))


def eh_consulta(rotina: str) -> bool:
    """A rotina do menu é de consulta (prefixo PREFIXO_CONSULTA), e não de cadastro ou lançamento."""
    return normalizar_nome(rotina).startswith(PREFIXO_CONSULTA)


def casa(nome: str, padroes: Sequence[str]) -> bool:
    """`nome` (normalizado) casa com algum dos `padroes` (fnmatch, aceitando * e ?)."""
    n = normalizar_nome(nome)
    return any(fnmatch.fnmatchcase(n, p) for p in padroes)


def rotinas_da_area(area: Area, rotinas: Iterable[str]) -> List[str]:
    """As `rotinas` (nomes normalizados) que casam com os padrões de rotina da `area`, em ordem alfabética."""
    return sorted(r for r in rotinas if casa(r, area.rotinas))


def decide(area: Area, rotina: str) -> bool:
    """A rotina é uma consulta que decide a área (as de 'nao_decidem' ficam de fora)."""
    return eh_consulta(rotina) and not casa(rotina, area.nao_decidem)


def area_liberada(area: Area, rotinas: RotinasUsuario) -> Optional[bool]:
    """True/False para a área, ou None se ela não se aplica: as rotinas dela não existem neste banco, ou o usuário não
    tem nenhuma delas (não usa o sistema da área). Usuário sem nenhuma rotina no menu fica com tudo bloqueado."""
    da_area = [normalizar_nome(r) for r in rotinas_da_area(area, rotinas.existentes)]
    if not da_area:
        return None
    if not rotinas.do_usuario:
        return False
    if not any(r in rotinas.do_usuario for r in da_area):
        return None
    consultas = [r for r in da_area if decide(area, r) and r in rotinas.do_usuario]
    if consultas:  # segue a consulta: bloqueada em qualquer sistema não conta
        return any(r in rotinas.sem_bloqueio for r in consultas)
    return any(r in rotinas.liberadas for r in da_area)


def areas_bloqueadas(areas: Dict[str, Area], rotinas: RotinasUsuario) -> List[str]:
    """Chaves das áreas bloqueadas para o usuário (veja as regras no início do módulo)."""
    return [chave for chave, area in areas.items() if area_liberada(area, rotinas) is False]


def nome_completo(area: Area) -> str:
    """'Cadastros › Produtos (cadastro de mercadorias)': grupo e área, para mensagens e telas."""
    return f"{area.grupo} › {area.descricao}" if area.grupo and area.grupo != area.descricao else area.descricao


def padroes_bloqueados(areas: Dict[str, Area], bloqueadas: Iterable[str]) -> Dict[str, str]:
    """Padrão de objeto → nome da área bloqueada (o primeiro que aparecer, para a mensagem)."""
    saida: Dict[str, str] = {}
    for chave in bloqueadas:
        for p in areas[chave].objetos:
            saida.setdefault(p, nome_completo(areas[chave]))
    return saida


def area_do_objeto(nome: str, padroes: Dict[str, str]) -> Optional[str]:
    """Descrição da área bloqueada que contém o objeto `nome` (sem schema), ou None se ele está liberado."""
    n = normalizar_nome(nome)
    for p, descricao in padroes.items():
        if fnmatch.fnmatchcase(n, p):
            return descricao
    return None


@dataclass(frozen=True)
class Permissoes:
    """Resultado da leitura das permissões de um usuário do ERP.

    estado: ATIVO (lidas da MenuEstrutura), DESLIGADO (o banco não tem a MenuEstrutura: nada é bloqueado) ou
    FALHA (não foi possível ler: todas as áreas do dicionário ficam bloqueadas).
    """
    estado: str
    bloqueadas: Tuple[str, ...] = ()  # nomes das áreas bloqueadas ('Financeiro › Contas a receber'...)
    padroes: Tuple[Tuple[str, str], ...] = ()  # (padrão de objeto, nome da área), para o sql_guard
    detalhe: str = ""

    @cached_property
    def _todos(self) -> Optional["re.Pattern[str]"]:
        """Uma expressão com todos os padrões: descarta rápido os objetos liberados (a listagem passa milhares)."""
        if not self.padroes:
            return None
        return re.compile("|".join(f"(?:{fnmatch.translate(p)})" for p, _ in self.padroes))

    def area_do_objeto(self, nome: str) -> Optional[str]:
        """Nome da área bloqueada que contém o objeto (sem schema), ou None se ele está liberado."""
        if self._todos is None:
            return None
        n = normalizar_nome(nome)
        if not self._todos.match(n):
            return None
        return next((area for p, area in self.padroes if fnmatch.fnmatchcase(n, p)), None)


def montar(areas: Dict[str, Area], chaves: Sequence[str], estado: str = ATIVO, detalhe: str = "") -> Permissoes:
    """Monta as Permissoes bloqueando as áreas em `chaves` (chaves de `areas`), no `estado` informado."""
    return Permissoes(estado, tuple(nome_completo(areas[k]) for k in chaves),
                      tuple(padroes_bloqueados(areas, chaves).items()), detalhe)


def falha_fechada(areas: Dict[str, Area], detalhe: str) -> Permissoes:
    """Sem conseguir ler as permissões, nenhuma área do dicionário é liberada."""
    base = montar(areas, list(areas), FALHA, detalhe)
    sufixo = " (as permissões do ERP não puderam ser conferidas agora)"
    return Permissoes(FALHA, base.bloqueadas, tuple((p, a + sufixo) for p, a in base.padroes), detalhe)


def ler_permissoes(conn, codusuario: int, areas: Dict[str, Area]) -> Permissoes:
    """Permissões do usuário no banco da conexão (levanta o erro do pyodbc se não conseguir ler)."""
    if conn.cursor().execute(SQL_TEM_MENU).fetchone()[0] is None:
        return Permissoes(DESLIGADO, detalhe="o banco não tem a tabela MenuEstrutura")
    rotinas = ler_rotinas(conn, codusuario)
    detalhe = "" if rotinas.liberadas else f"nenhuma rotina liberada para o usuário {codusuario} na MenuEstrutura"
    return montar(areas, areas_bloqueadas(areas, rotinas), ATIVO, detalhe)


def ler_rotinas(conn, codusuario: int) -> RotinasUsuario:
    """Rotinas do usuário (liberada em algum / em todos os sistemas) e todas as rotinas que existem no banco."""
    cur = conn.cursor()
    linhas = [(str(r[0]), r[1], r[2]) for r in cur.execute(SQL_ROTINAS, int(codusuario)).fetchall()]
    existentes = {str(r[0]) for r in cur.execute(SQL_ROTINAS_EXISTENTES).fetchall()}
    return RotinasUsuario.de_linhas(linhas, existentes)
