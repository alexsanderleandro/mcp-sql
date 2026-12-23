"""
Limite de uso das consultas (linhas por dia e consultas por minuto)
===================================================================
Cada consulta devolve no máximo `max_linhas`, mas sem um teto de volume uma IA em loop, ou enganada por um
texto vindo dos próprios dados, poderia paginar uma tabela inteira e mandar tudo ao provedor da IA.

  linhas por dia        soma das linhas devolvidas pelo consultar_sql desde a meia-noite (zera na virada)
  consultas por minuto  consultas executadas nos últimos 60 segundos

Os tetos ficam nas regras seladas da configuração (`limite_linhas_dia`, `limite_consultas_minuto`; 0 desliga).
A contagem fica em %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\uso.json (uso_<perfil>.json com perfis), uma por
usuário do Windows e perfil, compartilhada pelos aplicativos (cada um abre o seu processo do MCP): por isso
o arquivo é lido e gravado com uma trava.

Liberar mais uso (na máquina do cliente, com o usuário do Windows dele):
  configurar.py --zerar-limite [--perfil P]       zera a contagem de hoje
  configurar.py --limites 50000 [--perfil P]      muda o teto de linhas por dia (e --limite-minuto N)

Limite honesto: quem apagar o arquivo zera a contagem. O teto é contra a IA descontrolada, não contra o
usuário, que já vê esses dados pelo próprio ERP.
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

from mcpsql.configuracao import pasta_padrao, sufixo_perfil

JANELA_MINUTO = 60.0


def caminho_uso(perfil: Optional[str] = None) -> Path:
    """Contagem de uso deste usuário do Windows: uso.json (perfil padrão) ou uso_<perfil>.json."""
    return pasta_padrao() / f"uso{sufixo_perfil(perfil)}.json"


def _milhar(n: int) -> str:
    """20000 → '20.000'."""
    return f"{n:,}".replace(",", ".")


@contextmanager
def _trava(caminho: Path) -> Iterator[None]:
    """Trava entre processos (arquivo .lock ao lado): os aplicativos de IA rodam processos separados do MCP."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":  # o mcp-sql só roda em Windows; aqui só para os testes em outro sistema
        yield
        return
    import msvcrt
    with open(caminho.with_suffix(".lock"), "a+b") as f:
        for _ in range(100):  # até ~5 s; o trecho travado só lê e grava um arquivo pequeno
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise OSError(f"não foi possível travar {caminho.with_suffix('.lock')}")
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


class ControleUso:
    """Confere e registra o uso das consultas de UM perfil."""

    def __init__(self, caminho: Path, limite_linhas_dia: int, limite_consultas_minuto: int,
                 agora: Optional[Callable[[], float]] = None):
        """`caminho` é o arquivo de contagem do perfil; os limites em 0 desligam o respectivo teto. `agora`
        (substituível nos testes) dá a hora atual em segundos desde a época."""
        self.caminho = Path(caminho)
        self.limite_linhas_dia = limite_linhas_dia
        self.limite_consultas_minuto = limite_consultas_minuto
        self._agora = agora or time.time

    # ------------------------------------------------------------ arquivo
    def _hoje(self, agora: float) -> str:
        """Data (AAAA-MM-DD) do instante `agora`, para saber se o dia virou desde a última contagem."""
        return datetime.fromtimestamp(agora).date().isoformat()

    def _ler(self, agora: float) -> Dict[str, Any]:
        """Estado de hoje; arquivo ausente, ilegível ou de outro dia começa do zero."""
        hoje = self._hoje(agora)
        try:
            d = json.loads(self.caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict) or d.get("dia") != hoje:
            d = {"dia": hoje, "linhas": 0, "consultas": [], "zerado_em": ""}
        linhas = d.get("linhas")
        d["linhas"] = linhas if isinstance(linhas, int) and linhas >= 0 else 0
        recentes = d.get("consultas")
        d["consultas"] = [t for t in (recentes if isinstance(recentes, list) else [])
                          if isinstance(t, (int, float)) and 0 <= agora - t < JANELA_MINUTO]
        return d

    def _gravar(self, d: Dict[str, Any]) -> None:
        """Grava o estado `d` atomicamente (arquivo temporário + os.replace), para não corromper o arquivo se
        outro processo gravar ao mesmo tempo."""
        temporario = self.caminho.with_suffix(".tmp")
        temporario.write_text(json.dumps(d), encoding="utf-8")
        os.replace(temporario, self.caminho)

    # ------------------------------------------------------------ uso pelo servidor
    def verificar(self, contar_dia: bool = True) -> Optional[str]:
        """Antes de executar uma consulta: None se pode seguir (e já conta a consulta no minuto), ou o motivo
        da recusa para a IA repassar ao usuário. `contar_dia` False (exportação para planilha, cujas linhas
        ficam no computador e não vão para a IA): só o teto por minuto vale."""
        agora = self._agora()
        with _trava(self.caminho):
            d = self._ler(agora)
            if contar_dia and self.limite_linhas_dia and d["linhas"] >= self.limite_linhas_dia:
                return (f"Limite diário de consultas atingido: {_milhar(d['linhas'])} linhas hoje, de "
                        f"{_milhar(self.limite_linhas_dia)} permitidas. Não tente de novo hoje: informe o usuário. "
                        "O limite volta à meia-noite; para liberar antes, o responsável pela instalação roda "
                        "'configurar.py --zerar-limite' nesta máquina.")
            if self.limite_consultas_minuto and len(d["consultas"]) >= self.limite_consultas_minuto:
                return (f"Muitas consultas em pouco tempo (limite de {self.limite_consultas_minuto} por minuto). "
                        "Aguarde um minuto antes de consultar de novo e prefira consultas agregadas "
                        "(totais, agrupamentos) a listas linha a linha.")
            d["consultas"].append(agora)
            self._gravar(d)
        return None

    def registrar(self, linhas: int) -> None:
        """Depois da consulta: soma as linhas devolvidas à IA."""
        agora = self._agora()
        with _trava(self.caminho):
            d = self._ler(agora)
            d["linhas"] += max(0, int(linhas))
            self._gravar(d)

    # ------------------------------------------------------------ configurar.py / situação
    def zerar(self) -> None:
        """Zera a contagem de hoje (configurar.py --zerar-limite)."""
        agora = self._agora()
        with _trava(self.caminho):
            self._gravar({"dia": self._hoje(agora), "linhas": 0, "consultas": [],
                          "zerado_em": datetime.fromtimestamp(agora).isoformat(timespec="seconds")})

    def situacao(self) -> Dict[str, Any]:
        """Uso de hoje e os tetos, para o --mostrar e a ferramenta situacao_licenca."""
        agora = self._agora()
        try:
            d = self._ler(agora)
        except OSError:
            d = {"linhas": 0, "consultas": [], "zerado_em": ""}
        return {
            "linhas_hoje": d["linhas"],
            "limite_linhas_dia": self.limite_linhas_dia or "sem limite",
            "consultas_ultimo_minuto": len(d["consultas"]),
            "limite_consultas_minuto": self.limite_consultas_minuto or "sem limite",
            **({"zerado_em": d["zerado_em"]} if d.get("zerado_em") else {}),
        }


def descrever(limite_linhas_dia: int, limite_consultas_minuto: int) -> str:
    """'20.000 linhas por dia, 30 consultas por minuto' (0 = sem limite)."""
    dia = f"{_milhar(limite_linhas_dia)} linhas por dia" if limite_linhas_dia else "linhas por dia sem limite"
    minuto = (f"{limite_consultas_minuto} consultas por minuto" if limite_consultas_minuto
              else "consultas por minuto sem limite")
    return f"{dia}, {minuto}"
