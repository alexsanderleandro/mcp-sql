"""
Servidor MCP de consulta SOMENTE LEITURA ao SQL Server do ERP
=============================================================
Roda na máquina do usuário e é iniciado via stdio pelo aplicativo de IA que o usuário escolher:
Claude Code, Claude Desktop, OpenAI Codex ou Google Antigravity (o protocolo MCP é o mesmo).
Banco, empresa, conta de leitura e regras vêm da configuração selada gravada pelo
configurar.py (login do ERP); nada disso é recebido da IA nem de variáveis de ambiente.

    python servidor_sql.py [--config CAMINHO] [--logs ARQUIVO]

Sem configuração válida o servidor sobe mesmo assim, e as ferramentas respondem com a
orientação para rodar o configurar.py (assim o usuário vê o motivo dentro do aplicativo de IA).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import ToolAnnotations

from mcpsql import configuracao
from mcpsql.servidor import Ferramentas, criar_log_auditoria, destinos_log_padrao, instrucoes
from version import VERSION


def _argumentos() -> argparse.Namespace:
    """--config e --logs (arquivo de log, usado em testes); argumentos desconhecidos são ignorados."""
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--config", type=Path, default=None)
    p.add_argument("--logs", type=Path, default=None)
    return p.parse_known_args()[0]


ARGS = _argumentos()
CAMINHO_CONFIG = ARGS.config or configuracao.caminho_padrao()
LOG = criar_log_auditoria([ARGS.logs] if ARGS.logs else destinos_log_padrao())

try:
    CFG = configuracao.carregar(CAMINHO_CONFIG)
    ERRO_CONFIG = None
    LOG.info("inicio versao=%s banco=%s empresa=%s usuario_erp=%s", VERSION, CFG.conexao.banco,
             CFG.sessao.empresa, CFG.sessao.usuario_erp)
except configuracao.ConfiguracaoInvalida as e:
    CFG, ERRO_CONFIG = None, str(e)
    LOG.error("configuracao_invalida versao=%s %s", VERSION, ERRO_CONFIG)
    print(f"mcp-sql: {ERRO_CONFIG}", file=sys.stderr)

FERRAMENTAS = Ferramentas(CFG, ERRO_CONFIG, LOG)
SOMENTE_LEITURA = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                                  open_world_hint=False)

def _identificar_cliente(ctx: Context) -> None:
    """Anota na auditoria qual aplicativo chamou a ferramenta (nome/versão do `initialize` do MCP).

    O nome é informado pelo próprio cliente: serve para o registro, não como controle de acesso.
    """
    try:
        info = ctx.session.client_params.client_info
        FERRAMENTAS.cliente = f"{info.name} {info.version}"[:80]
    except Exception:  # cliente sem client_info ou chamada fora de uma sessão
        pass


mcp = MCPServer("mcp-sql-ceosoftware", version=VERSION, instructions=instrucoes(CFG, ERRO_CONFIG))


@mcp.tool(annotations=SOMENTE_LEITURA)
def listar_tabelas(ctx: Context, filtro: str = "") -> str:
    """Lista tabelas e views que podem ser consultadas. Use `filtro` (parte do nome, ex.: 'venda')
    para reduzir a lista — o banco do ERP tem muitas tabelas."""
    _identificar_cliente(ctx)
    return FERRAMENTAS.listar_tabelas(filtro)


@mcp.tool(annotations=SOMENTE_LEITURA)
def descrever_tabela(ctx: Context, nome_tabela: str) -> str:
    """Retorna as colunas e tipos de uma tabela ou view. Aceita 'Tabela' ou 'schema.Tabela'.
    Colunas de dados pessoais são omitidas."""
    _identificar_cliente(ctx)
    return FERRAMENTAS.descrever_tabela(nome_tabela)


@mcp.tool(annotations=SOMENTE_LEITURA)
def consultar_sql(ctx: Context, query: str) -> str:
    """Executa UMA consulta SELECT/WITH (T-SQL, somente leitura) e retorna JSON com colunas, linhas,
    truncado e sql_executado. O filtro por empresa é aplicado automaticamente. Nomeie as colunas
    (SELECT * é recusado) e prefira consultas agregadas (GROUP BY, TOP) a listagens grandes."""
    _identificar_cliente(ctx)
    return FERRAMENTAS.consultar_sql(query)


if __name__ == "__main__":
    mcp.run()
