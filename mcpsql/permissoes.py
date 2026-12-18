"""Áreas do ERP liberadas para o usuário, pelas rotinas do menu (tabela MenuEstrutura).

No ERP, cada usuário tem rotinas liberadas ou bloqueadas (MenuEstrutura.LiberadoSN, por NomeSistema). O banco não
liga rotina a tabela, então o dicionário mcpsql/areas_erp.json agrupa rotinas e objetos (tabelas e views) em áreas:

- uma rotina vale como liberada se estiver liberada em QUALQUER NomeSistema;
- uma área fica bloqueada quando NENHUMA das suas rotinas está liberada para o usuário (botões, painéis e relatórios
  que juntam duas áreas não entram nas rotinas de área nenhuma);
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
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .sql_guard import normalizar_nome

ARQUIVO_AREAS = Path(__file__).with_name("areas_erp.json")

SQL_ROTINAS = ("SELECT NomeRotina, MAX(CAST(LiberadoSN AS int)) FROM dbo.MenuEstrutura WITH (NOLOCK) "
               "WHERE CodUsuario = ? GROUP BY NomeRotina")
SQL_ROTINAS_EXISTENTES = "SELECT DISTINCT NomeRotina FROM dbo.MenuEstrutura WITH (NOLOCK)"
SQL_TEM_MENU = "SELECT OBJECT_ID(N'dbo.MenuEstrutura')"

ATIVO, DESLIGADO, FALHA = "ativo", "desligado", "falha"


@dataclass(frozen=True)
class Area:
    chave: str
    descricao: str
    grupo: str  # Financeiro, Comercial, Cadastros...: só para mostrar (o bloqueio é por área)
    rotinas: Tuple[str, ...]  # padrões normalizados (minúsculas), aceitam * e ?
    objetos: Tuple[str, ...]


def _padroes(valores: Iterable[str]) -> Tuple[str, ...]:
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
                            _padroes(a["rotinas"]), _padroes(a["objetos"]))
    return saida


def casa(nome: str, padroes: Sequence[str]) -> bool:
    n = normalizar_nome(nome)
    return any(fnmatch.fnmatchcase(n, p) for p in padroes)


def rotinas_da_area(area: Area, rotinas: Iterable[str]) -> List[str]:
    return sorted(r for r in rotinas if casa(r, area.rotinas))


def areas_bloqueadas(areas: Dict[str, Area], liberadas: Set[str], existentes: Set[str]) -> List[str]:
    """Chaves das áreas sem nenhuma rotina liberada. `liberadas`/`existentes`: nomes de rotina (qualquer caixa)."""
    lib = {normalizar_nome(r) for r in liberadas}
    bloqueadas = []
    for chave, area in areas.items():
        da_area = rotinas_da_area(area, existentes)
        if not da_area:
            continue  # rotinas desta área não existem neste banco: não se aplica
        if not any(normalizar_nome(r) in lib for r in da_area):
            bloqueadas.append(chave)
    return bloqueadas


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
    liberadas, existentes = ler_rotinas(conn, codusuario)
    detalhe = "" if liberadas else f"nenhuma rotina liberada para o usuário {codusuario} na MenuEstrutura"
    return montar(areas, areas_bloqueadas(areas, liberadas, existentes), ATIVO, detalhe)


def ler_rotinas(conn, codusuario: int) -> Tuple[Set[str], Set[str]]:
    """(rotinas liberadas para o usuário, todas as rotinas que existem no banco)."""
    cur = conn.cursor()
    liberadas = {str(r[0]) for r in cur.execute(SQL_ROTINAS, int(codusuario)).fetchall() if r[1]}
    existentes = {str(r[0]) for r in cur.execute(SQL_ROTINAS_EXISTENTES).fetchall()}
    return liberadas, existentes
