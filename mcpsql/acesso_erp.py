"""
Acesso do usuário do ERP ao MCP, conferido no app na primeira pergunta do dia
=============================================================================
Na instalação, o configurar.py só aceita o usuário do ERP ativo e gerente (PDVGerenteSN = 1) ou usuário do MCP
(variável UsrMCPCEOSoftware com Conteudo '1' na dbo.UsuariosConfiguracaoVariavel). Aqui a mesma regra é conferida de novo pelo servidor MCP, na primeira ferramenta chamada
em cada dia: se o supervisor tirar a permissão ou inativar o usuário no ERP, o MCP para de responder a partir do
dia seguinte (ou na hora, se o aplicativo for aberto de novo).

A conta de leitura (csagente_leitura) não lê a tabela Usuarios. A conferência usa a procedure
dbo.mcpUsuarioAcesso, criada pelo criar_logins_csagente.sql ou pelo instalador (mcpsql/procedure_acesso.py): ela roda como dono e devolve só Inativo, Gerente e
UsuarioMCP do código pedido (UsuarioMCP NULL se a base não tiver a UsuariosConfiguracaoVariavel: aí só o gerente
passa).

Quando a conferência não pode ser feita, o MCP continua liberado:
  - base sem a procedure (script antigo): libera e avisa (log, situacao_licenca e um aviso por dia ao usuário);
  - banco fora do ar: libera e tenta de novo depois de RETENTAR_FALHA segundos (as consultas falham sozinhas).
Usuário negado é conferido de novo depois de RETENTAR_NEGADO segundos: a liberação no ERP vale sem reabrir.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import logging
import threading
import time
from typing import Callable, Optional

import pyodbc

PROCEDURE = "dbo.mcpUsuarioAcesso"
RETENTAR_NEGADO = 300  # segundos até conferir de novo um usuário negado
RETENTAR_FALHA = 60    # segundos até tentar de novo quando o banco não respondeu
# 2812 = procedure não encontrada; 229 = sem permissão de EXECUTE (script antigo nos dois casos)
_ERROS_SEM_PROCEDURE = ("(2812)", "(229)")

# Motivos (gravados na auditoria)
GERENTE, USUARIO_MCP, AMBOS = "gerente", "usuario_mcp", "gerente_e_usuario_mcp"
NAO_EXIGIDO, SEM_PROCEDURE, FALHA = "nao_exigido", "sem_procedure", "falha"
INATIVO, SEM_PERMISSAO, NAO_ENCONTRADO = "inativo", "sem_permissao", "nao_encontrado"


@dataclass(frozen=True)
class Resultado:
    """Resultado de uma conferência. `mensagem` explica a recusa (liberado False) ou o que não pôde ser conferido;
    `aviso` é o texto para o usuário quando ele precisa saber (só no caso da procedure ausente)."""
    liberado: bool
    motivo: str
    mensagem: str = ""
    aviso: str = ""

    def para_dict(self) -> dict:
        """Forma mostrada na situacao_licenca."""
        textos = {GERENTE: "liberado: gerente", USUARIO_MCP: "liberado: usuário do MCP",
                  AMBOS: "liberado: gerente e usuário do MCP", NAO_EXIGIDO: "não conferido (instalado sem a exigência)"}
        return {"liberado": self.liberado, "situacao": textos.get(self.motivo, self.mensagem)}


def consultar(conn: pyodbc.Connection, codusuario: int, usuario_erp: str) -> Resultado:
    """Executa a dbo.mcpUsuarioAcesso para o código do usuário e aplica a regra (ativo e gerente ou usuário do MCP).

    Procedure ausente ou sem permissão: liberado, com aviso. Outros erros do banco sobem.
    """
    try:
        row = conn.cursor().execute(f"EXEC {PROCEDURE} ?", (codusuario,)).fetchone()
    except pyodbc.Error as e:
        if not any(codigo in str(e) for codigo in _ERROS_SEM_PROCEDURE):
            raise
        texto = (f"a conferência diária do usuário do ERP está desligada nesta base: falta a procedure {PROCEDURE}. "
                 "Peça à TI para rodar o instalador do MCP SQL de novo: ele cria a procedure.")
        return Resultado(True, SEM_PROCEDURE, texto, aviso=f"Aviso do MCP SQL: {texto}")
    quem = f"o usuário do ERP {usuario_erp}"
    if row is None:
        return Resultado(False, NAO_ENCONTRADO,
                         f"{quem} não foi encontrado no cadastro de usuários do ERP. Fale com o seu supervisor.")
    inativo, gerente, usuario_mcp = (None if v is None else int(v) for v in row[:3])
    if inativo != 0:
        return Resultado(False, INATIVO, f"{quem} está inativo no ERP. Se precisar, peça ao seu supervisor para "
                                         "reativá-lo.")
    if gerente == 1 and usuario_mcp == 1:
        return Resultado(True, AMBOS)
    if gerente == 1:
        return Resultado(True, GERENTE)
    if usuario_mcp == 1:
        return Resultado(True, USUARIO_MCP)
    return Resultado(False, SEM_PERMISSAO,
                     f"{quem} não está liberado para o MCP no ERP (não é gerente nem usuário do MCP). Se precisar "
                     "usar, peça a liberação ao seu supervisor.")


class ControleAcesso:
    """Conferência do dia, feita na primeira ferramenta chamada e refeita quando o dia vira.

    `conferir` é síncrono (chame numa thread): abre a conexão pela função recebida, executa a procedure e guarda o
    resultado. Liberado vale até o fim do dia; negado e falha são conferidos de novo depois de RETENTAR_NEGADO e
    RETENTAR_FALHA segundos. `registrar` recebe cada resultado novo (auditoria).
    """

    def __init__(self, conectar: Callable[[], pyodbc.Connection], codusuario: int, usuario_erp: str,
                 exigir: bool = True, registrar: Optional[Callable[[Resultado], None]] = None,
                 hoje: Callable[[], date] = date.today, relogio: Callable[[], float] = time.monotonic):
        """Recebe como conectar, quem conferir, se a regra vale (False = instalado com --nao-exigir-gerente), onde
        registrar e, para os testes, a data e o relógio."""
        self._conectar = conectar
        self._codusuario = codusuario
        self._usuario_erp = usuario_erp
        self._exigir = exigir
        self._registrar = registrar or (lambda r: None)
        self._hoje = hoje
        self._relogio = relogio
        self._lock = threading.Lock()
        self._resultado: Optional[Resultado] = None
        self._dia: Optional[date] = None
        self._quando = 0.0
        self._avisado: Optional[date] = None

    def _vale(self) -> bool:
        """O resultado guardado ainda serve (mesmo dia, e dentro do prazo quando é negado ou falha)."""
        r = self._resultado
        if r is None or self._dia != self._hoje():
            return False
        espera = {FALHA: RETENTAR_FALHA}.get(r.motivo, 0 if r.liberado else RETENTAR_NEGADO)
        return not espera or self._relogio() - self._quando < espera

    def conferir(self) -> Resultado:
        """Resultado de hoje, conferindo no banco quando preciso."""
        if not self._exigir:
            return Resultado(True, NAO_EXIGIDO)
        with self._lock:
            if self._vale():
                return self._resultado
            try:
                conn = self._conectar()
                try:
                    r = consultar(conn, self._codusuario, self._usuario_erp)
                finally:
                    conn.close()
            except Exception as e:  # noqa: BLE001 - banco fora do ar não bloqueia: as consultas falham sozinhas
                r = Resultado(True, FALHA, f"não foi possível conferir o usuário do ERP agora: {e}")
            anterior = self._resultado
            self._resultado, self._dia, self._quando = r, self._hoje(), self._relogio()
        if anterior is None or anterior.motivo != r.motivo or anterior.liberado != r.liberado or r.motivo == FALHA:
            try:
                self._registrar(r)
            except Exception:  # noqa: BLE001 - a auditoria nunca atrapalha a conferência
                logging.getLogger(__name__).exception("falha ao registrar a conferência do usuário do ERP")
        return r

    def ultimo(self) -> Optional[Resultado]:
        """Último resultado, sem conferir."""
        if not self._exigir:
            return Resultado(True, NAO_EXIGIDO)
        return self._resultado

    def aviso(self) -> str:
        """Aviso ao usuário (procedure ausente), uma vez por dia neste processo."""
        r, hoje = self._resultado, self._hoje()
        if r is None or not r.aviso or self._avisado == hoje:
            return ""
        self._avisado = hoje
        return r.aviso
