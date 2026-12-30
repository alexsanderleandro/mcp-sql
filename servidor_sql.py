"""
Servidor MCP de consulta SOMENTE LEITURA ao SQL Server do ERP
=============================================================
Roda na máquina do usuário e é iniciado via stdio pelo aplicativo de IA que o usuário escolher:
Claude Code, Claude Desktop, OpenAI Codex ou Google Antigravity (o protocolo MCP é o mesmo).
Banco, empresa, conta de leitura e regras vêm da configuração selada gravada pelo
configurar.py (login do ERP); nada disso é recebido da IA nem de variáveis de ambiente.

    python servidor_sql.py [--perfil NOME] [--config CAMINHO] [--logs ARQUIVO]

--perfil escolhe uma entre várias bases do mesmo usuário (config_<perfil>.json, gravada pelo
configurar.py --perfil); cada perfil é registrado nos aplicativos com um nome próprio.

Sem configuração válida o servidor sobe mesmo assim, e as ferramentas respondem com a
orientação para rodar o configurar.py (assim o usuário vê o motivo dentro do aplicativo de IA).

Licença (mcpsql/licenca.py): verificada em segundo plano ao iniciar, ou seja, cada vez que o aplicativo
de IA abre, e de novo quando o dia vira. Com a licença recusada, a lista de ferramentas mostra só a
situacao_licenca e as ferramentas de consulta respondem que o MCP está indisponível. Enquanto a
verificação ainda não terminou, as ferramentas aparecem e a primeira chamada espera o resultado.

Início sem esperar o banco: nada é lido do banco antes de o servidor atender o protocolo. As colunas das views
principais e as áreas do ERP sem permissão (que entram nas instruções) são lidas em segundo plano, e o initialize
espera por elas no máximo ESPERA_INSTRUCOES segundos; com o banco lento ou fora do ar, as instruções saem sem as
duas listas e o servidor sobe do mesmo jeito (antes, o aplicativo de IA desistia do servidor por tempo esgotado).

Perguntas prontas (mcpsql/perguntas.py): a lista da CEOSoftware aparece como prompts do MCP (menu de perguntas do
aplicativo) e na ferramenta perguntas_prontas, sem as perguntas de áreas do ERP sem permissão. A lista nova chega
na verificação da licença; o servidor relê o arquivo a cada chamada, avisa o aplicativo (prompts/list_changed) e
manda, uma vez por usuário do Windows, o aviso de atualização na resposta da próxima ferramenta.
"""

from __future__ import annotations

import argparse
import json
import sys
from functools import partial
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

import anyio
from mcp.server.lowlevel.server import NotificationOptions
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.stdio import stdio_server
from mcp.types import GetPromptResult, Prompt, PromptArgument, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from mcpsql import acesso_erp, configuracao, licenca, perguntas, permissoes, uso
from mcpsql.servidor import (
    Ferramentas, LeiturasIniciais, criar_log_auditoria, destinos_log_padrao, instrucoes, nome_servidor_mcp,
)
from version import VERSION

# Quanto esperar pela verificação da licença: ao listar as ferramentas (o aplicativo está abrindo) e ao
# chamar uma ferramenta (a CSAPI pode levar perto de 1 minuto para responder quando está parada).
ESPERA_LISTA = 5.0
ESPERA_FERRAMENTA = 90.0
# Quanto o initialize espera pelas leituras do banco que entram nas instruções (feitas em segundo plano). Com o
# banco normal elas levam 1 a 2 s; o Claude Code desiste do servidor se o initialize passar de 30 s.
ESPERA_INSTRUCOES = 3.0
FERRAMENTA_LICENCA = "situacao_licenca"


def _argumentos() -> argparse.Namespace:
    """--perfil (uma base entre várias: config_<perfil>.json), --config e --logs (arquivo de log, usado em
    testes); argumentos desconhecidos são ignorados."""
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--perfil", default="")
    p.add_argument("--config", type=Path, default=None)
    p.add_argument("--logs", type=Path, default=None)
    return p.parse_known_args()[0]


ARGS = _argumentos()
LOG = criar_log_auditoria([ARGS.logs] if ARGS.logs else destinos_log_padrao())

try:
    PERFIL = configuracao.normalizar_perfil(ARGS.perfil)
    CAMINHO_CONFIG = ARGS.config or configuracao.caminho_padrao(PERFIL)
    CFG = configuracao.carregar(CAMINHO_CONFIG)
    ERRO_CONFIG = None
    LOG.info("inicio versao=%s perfil=%s banco=%s empresa=%s usuario_erp=%s", VERSION, PERFIL or "padrao",
             CFG.conexao.banco, CFG.sessao.empresa, CFG.sessao.usuario_erp)
except (configuracao.ConfiguracaoInvalida, ValueError) as e:
    PERFIL, CFG, ERRO_CONFIG = "", None, str(e)
    LOG.error("configuracao_invalida versao=%s %s", VERSION, ERRO_CONFIG)
    print(f"mcp-sql: {ERRO_CONFIG}", file=sys.stderr)

USO = (uso.ControleUso(uso.caminho_uso(PERFIL), CFG.regras.limite_linhas_dia, CFG.regras.limite_consultas_minuto)
       if CFG is not None else None)
# Outros perfis deste usuário (outros servidores/bancos): a IA precisa saber para não misturar os dados.
try:
    OUTROS_PERFIS = [p for p in configuracao.perfis_configurados() if p != PERFIL] if ARGS.config is None else []
except OSError:
    OUTROS_PERFIS = []
FERRAMENTAS = Ferramentas(CFG, ERRO_CONFIG, LOG, uso=USO, varios_perfis=bool(OUTROS_PERFIS))
SOMENTE_LEITURA = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                                  open_world_hint=False)
CONSULTA_LICENCA = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                                   open_world_hint=True)
# Lê o banco e grava um arquivo novo no computador do usuário (nunca sobrescreve): não é "somente leitura",
# e assim os aplicativos pedem a aprovação do usuário antes de exportar.
EXPORTACAO = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                             open_world_hint=False)


def _dados_licenca() -> Tuple[List[Tuple[str, str]], str]:
    """(código, CNPJ) de cada empresa configurada (lidos do ERP) e usuário do ERP que fez o login no
    configurar.py."""
    return FERRAMENTAS.cnpjs_empresas(), CFG.sessao.usuario_erp


def _registrar_licenca(s: licenca.Situacao) -> None:
    """Auditoria de cada verificação (sem token e sem CNPJ: o _auditar mascara o texto)."""
    nivel = 20 if s.liberada else 30  # INFO / WARNING
    FERRAMENTAS._auditar(nivel, "licenca", liberada=s.liberada, motivo=s.motivo, validade=s.validade or "",
                         arquivo=s.arquivo, mensagem=s.mensagem)
    if s.perguntas:  # lista de perguntas prontas mandada pela CSAPI: gravada ou recusada
        gravada = "gravada" in s.perguntas
        FERRAMENTAS._auditar(20 if gravada else 30, "perguntas_atualizadas" if gravada else "perguntas_erro",
                             mensagem=s.perguntas)


# Sem configuração não há CNPJ nem usuário: as ferramentas já respondem com o erro de configuração.
CONTROLE: Optional[licenca.ControleLicenca] = (
    licenca.ControleLicenca(_dados_licenca, _registrar_licenca,
                            verificar_fn=partial(
                                licenca.verificar_empresas, registro=licenca.caminho_registro(PERFIL),
                                # o perfil (servidor e banco) vai à CSAPI para o painel do CSLicenca
                                consultar=partial(licenca.consultar_api, perfil=licenca.dados_perfil(
                                    PERFIL, CFG.conexao.servidor, CFG.conexao.banco))))
    if CFG is not None else None)
def _registrar_acesso(r: acesso_erp.Resultado) -> None:
    """Auditoria de cada conferência do usuário do ERP (gerente ou usuário do MCP) que mudou de resultado."""
    FERRAMENTAS._auditar(20 if r.liberado and r.motivo != acesso_erp.SEM_PROCEDURE else 30, "acesso_erp",
                         liberado=r.liberado, motivo=r.motivo, mensagem=r.mensagem)


# Usuário do ERP ainda gerente ou usuário do MCP? Conferido na primeira ferramenta de cada dia.
ACESSO: Optional[acesso_erp.ControleAcesso] = (
    acesso_erp.ControleAcesso(FERRAMENTAS._conectar, CFG.sessao.codusuario, CFG.sessao.usuario_erp,
                              exigir=CFG.sessao.exigir_gerente, registrar=_registrar_acesso)
    if CFG is not None else None)
# O que a última lista de ferramentas mostrou (True = todas): quando a situação muda, o servidor avisa o
# aplicativo (notifications/tools/list_changed) para ele pedir a lista de novo.
_LISTA_COMPLETA = True
# Perguntas prontas em uso (arquivo comum da máquina, relido quando muda)
PERGUNTAS = perguntas.Acompanhamento()


def _json(obj: Any) -> str:
    """JSON mantendo acentos."""
    return json.dumps(obj, ensure_ascii=False)


def _identificar_cliente(ctx: Context) -> None:
    """Anota na auditoria qual aplicativo chamou a ferramenta (nome/versão do `initialize` do MCP).

    O nome é informado pelo próprio cliente: serve para o registro, não como controle de acesso.
    """
    try:
        info = ctx.session.client_params.client_info
        FERRAMENTAS.cliente = f"{info.name} {info.version}"[:80]
    except Exception:  # cliente sem client_info ou chamada fora de uma sessão
        pass


async def _situacao(esperar: float, reverificar: bool = False) -> Optional[licenca.Situacao]:
    """Situação da licença sem travar o servidor (a espera roda numa thread)."""
    funcao = CONTROLE.reverificar if reverificar else CONTROLE.atual
    return await anyio.to_thread.run_sync(funcao, esperar)


async def _avisar_mudanca(ctx: Context, s: Optional[licenca.Situacao]) -> None:
    """Pede ao aplicativo para listar as ferramentas de novo quando a licença passou a valer ou deixou de valer."""
    global _LISTA_COMPLETA
    if s is None or s.liberada == _LISTA_COMPLETA:
        return
    _LISTA_COMPLETA = s.liberada
    try:
        await ctx.session.send_tool_list_changed()
    except Exception:  # aplicativo que não aceita o aviso: a recusa nas ferramentas continua valendo
        pass


async def _bloqueio_licenca(ctx: Context) -> Optional[str]:
    """Motivo para recusar a ferramenta de consulta por causa da licença (None = liberada)."""
    _identificar_cliente(ctx)
    await _acompanhar_perguntas(ctx)
    if CONTROLE is None:
        return None
    s = await _situacao(ESPERA_FERRAMENTA)
    await _avisar_mudanca(ctx, s)
    if s is None:
        return ("MCP indisponível por enquanto: a licença ainda está sendo verificada na CSAPI (ela pode levar "
                "até 1 minuto para responder). Tente de novo em instantes.")
    if not s.liberada:
        return f"MCP indisponível: {s.mensagem}"
    if ACESSO is not None:
        r = await anyio.to_thread.run_sync(ACESSO.conferir)
        if not r.liberado:
            return f"MCP indisponível: {r.mensagem}"
    return None


async def _acompanhar_perguntas(ctx: Optional[Context]) -> None:
    """Relê as perguntas prontas se o arquivo mudou (atualização da CSAPI, feita por este ou por outro perfil) e
    pede ao aplicativo para listar os prompts de novo."""
    if not PERGUNTAS.atualizar():
        return
    cat = PERGUNTAS.catalogo
    FERRAMENTAS._auditar(20, "perguntas_carregadas", versao=cat.versao, total=len(cat.perguntas))
    if ctx is not None:
        try:
            await ctx.session.send_prompt_list_changed()
        except Exception:  # aplicativo que não aceita o aviso: a lista nova vale ao reabrir
            pass


def _com_aviso(resultado: str) -> str:
    """Acrescenta à resposta da ferramenta os avisos ao usuário: licença perto de vencer (uma vez por dia) e perguntas
    prontas atualizadas (uma vez por versão), contados por usuário do Windows."""
    avisos = [PERGUNTAS.aviso(), ACESSO.aviso() if ACESSO is not None else ""]
    if CONTROLE is not None:
        try:
            avisos.append(licenca.aviso_vencimento(CONTROLE.ultima()))
        except Exception:  # o aviso nunca atrapalha a resposta
            pass
    aviso = "\n\n".join(a for a in avisos if a)
    if not aviso:
        return resultado
    try:
        dados = json.loads(resultado)
        if isinstance(dados, dict):
            return _json({"aviso_ao_usuario": aviso, **dados})
    except ValueError:
        pass
    return f"{aviso}\n\n{resultado}"


def _segmentos_atuais() -> Tuple[str, ...]:
    """Segmentos da licença (ramo de atividade do cliente): os da verificação de hoje, se liberada; antes de ela
    terminar, os dos .key locais com o CNPJ da última validação. Sem configuração ou com erro, nenhum."""
    if CONTROLE is None:
        return ()
    s = CONTROLE.ultima()
    if s is not None:
        return s.segmentos if s.liberada else ()
    try:
        return licenca.segmentos_locais(licenca.caminho_registro(PERFIL))
    except Exception:  # noqa: BLE001 - os segmentos só escolhem perguntas e orientações; nunca impedem o uso
        return ()


def _segmentos_descritos() -> List[perguntas.Segmento]:
    """Segmentos da licença que a lista de perguntas descreve (nome e orientação para a IA)."""
    return perguntas.segmentos_do_cliente(PERGUNTAS.catalogo, _segmentos_atuais())


def _perguntas_liberadas() -> List[perguntas.Pergunta]:
    """Perguntas que este usuário pode ver: sem as de áreas do ERP sem permissão e só as gerais ou do segmento
    da licença. Roda numa thread (as permissões podem ser lidas do banco). Sem configuração válida, nenhuma."""
    cat = PERGUNTAS.catalogo
    if CFG is None or not cat.perguntas:
        return []
    areas = FERRAMENTAS._areas
    bloqueadas: set = set()
    if any(p.area for p in cat.perguntas):
        nomes = set(FERRAMENTAS.permissoes_erp().bloqueadas)
        bloqueadas = {k for k, a in areas.items() if permissoes.nome_completo(a) in nomes}
    return perguntas.liberadas(cat, areas.keys(), bloqueadas, _segmentos_atuais())


def _texto_prompt(p: perguntas.Pergunta, valores: Optional[dict]) -> str:
    """Mensagem que o aplicativo coloca na conversa: a pergunta com o perfil (servidor e banco) dela."""
    texto = p.montar(valores)
    if CFG is None:
        return texto
    c = CFG.conexao
    return (f"{texto}\n\n(Pergunta pronta \"{p.titulo}\": consulte pelo {nome_servidor_mcp(PERFIL)}, servidor "
            f"{c.servidor}, banco {c.banco}.)")


class ServidorLicenciado(MCPServer):
    """MCPServer que esconde as ferramentas de consulta quando a licença foi recusada e serve as perguntas prontas
    como prompts."""

    async def _prompts_liberados(self) -> List[perguntas.Pergunta]:
        """Perguntas visíveis: nenhuma com a licença recusada hoje."""
        await _acompanhar_perguntas(None)
        if CONTROLE is not None:
            s = await _situacao(ESPERA_LISTA)
            if s is not None and not s.liberada:
                return []
        return await anyio.to_thread.run_sync(_perguntas_liberadas)

    async def list_prompts(self):
        """Prompts do MCP para as perguntas prontas liberadas (menu "+" do Claude Desktop, etc.)."""
        return [Prompt(name=p.id, title=p.titulo, description=f"{p.categoria}: {p.resumo()}"[:300],
                       arguments=[PromptArgument(name=a.nome, description=a.descricao or None, required=a.obrigatorio)
                                  for a in p.argumentos] or None)
                for p in await self._prompts_liberados()]

    async def get_prompt(self, name, arguments=None, context=None):
        """Texto da pergunta pronta `name`, com os `arguments` preenchidos; levanta ValueError se ela não
        existir ou não estiver liberada."""
        p = next((x for x in await self._prompts_liberados() if x.id == name), None)
        if p is None:
            raise ValueError(f"Pergunta pronta não disponível: {name}")
        FERRAMENTAS.registrar_pergunta_pronta("menu", id=p.id)
        return GetPromptResult(description=p.titulo, messages=[
            {"role": "user", "content": {"type": "text", "text": _texto_prompt(p, arguments)}}])

    async def list_tools(self):
        """Todas as ferramentas, ou só a situacao_licenca quando a licença já foi recusada hoje."""
        global _LISTA_COMPLETA
        ferramentas = await super().list_tools()
        if CONTROLE is None:
            return [f for f in ferramentas if f.name != FERRAMENTA_LICENCA]
        s = await _situacao(ESPERA_LISTA)
        # Ainda verificando: mostra todas; a chamada espera o resultado e recusa se a licença não valer.
        # (Esconder agora e mostrar depois dependeria de o aplicativo atender ao aviso de lista alterada.)
        _LISTA_COMPLETA = s is None or s.liberada
        return ferramentas if _LISTA_COMPLETA else [f for f in ferramentas if f.name == FERRAMENTA_LICENCA]

    async def run_stdio_async(self) -> None:
        """Como o MCPServer, mas anunciando que a lista de ferramentas pode mudar (licença na virada do dia).

        As instruções vão na resposta do initialize: aqui elas ganham as colunas das views principais e as áreas sem
        permissão, se as leituras em segundo plano terminarem em até ESPERA_INSTRUCOES segundos, e o segmento do
        cliente (da licença)."""
        async with stdio_server() as (leitura, escrita):
            servidor = self._lowlevel_server
            colunas, areas = await anyio.to_thread.run_sync(LEITURAS.aguardar, ESPERA_INSTRUCOES)
            segmentos = await anyio.to_thread.run_sync(_segmentos_descritos)
            servidor.instructions = _instrucoes(colunas, areas, segmentos)
            await servidor.run(leitura, escrita, servidor.create_initialization_options(
                notification_options=NotificationOptions(tools_changed=True, prompts_changed=True)))


# Colunas das views principais (evita o descrever_tabela delas em cada conversa) e áreas do ERP sem permissão:
# lidas do banco em segundo plano (LEITURAS.iniciar, no __main__), nunca antes de o servidor atender o protocolo.
LEITURAS = LeiturasIniciais(FERRAMENTAS)


def _instrucoes(colunas: str = "", areas: tuple = (), segmentos: Sequence[perguntas.Segmento] = ()) -> str:
    """Instruções do servidor para a IA, com as listas lidas do banco e o segmento do cliente quando prontos."""
    return instrucoes(CFG, ERRO_CONFIG, colunas, PERFIL, OUTROS_PERFIS, areas,
                      [(s.nome, s.orientacao) for s in segmentos])


mcp = ServidorLicenciado("mcp-sql-ceosoftware", version=VERSION, instructions=_instrucoes())


@mcp.tool(annotations=SOMENTE_LEITURA)
async def listar_tabelas(ctx: Context, filtro: str = "") -> str:
    """Lista tabelas e views que podem ser consultadas, agrupadas por tipo (nomes sem schema são dbo).
    Prefira as views 'cns' (consultas prontas do ERP). Use `filtro` com parte do nome (ex.: 'cnsvendas',
    'cnsreceber', 'cliente'): sem filtro, num banco grande, vem só um resumo."""
    if (motivo := await _bloqueio_licenca(ctx)):
        return _json({"erro": motivo})
    return _com_aviso(await anyio.to_thread.run_sync(FERRAMENTAS.listar_tabelas, filtro))


@mcp.tool(annotations=SOMENTE_LEITURA)
async def descrever_tabela(ctx: Context, nome_tabela: str, colunas: str = "") -> str:
    """Colunas e tipos de até 5 tabelas ou views: 'Tabela', 'schema.Tabela' ou várias separadas por
    vírgula. Use `colunas` com partes do nome (ex.: 'valor,data') para receber só as colunas que
    interessam. Colunas de dados pessoais são omitidas."""
    if (motivo := await _bloqueio_licenca(ctx)):
        return _json({"erro": motivo})
    return _com_aviso(await anyio.to_thread.run_sync(FERRAMENTAS.descrever_tabela, nome_tabela, colunas))


@mcp.tool(annotations=SOMENTE_LEITURA)
async def consultar_sql(ctx: Context, query: str) -> str:
    """Executa UMA consulta SELECT/WITH (T-SQL, somente leitura) e retorna JSON com colunas, linhas e
    truncado. O filtro por empresa é aplicado automaticamente (o campo `empresa` diz em quais tabelas).
    Nomeie as colunas (SELECT * é recusado) e prefira consultas agregadas (GROUP BY, TOP) a listagens
    grandes. Se o nome de uma coluna ou tabela não existir, o erro traz nomes parecidos em `dica`.
    Resultado maior que o limite: vem só o começo, com `total_linhas` e um `aviso` do que dizer ao usuário."""
    if (motivo := await _bloqueio_licenca(ctx)):
        return _json({"erro": motivo})
    return _com_aviso(await anyio.to_thread.run_sync(FERRAMENTAS.consultar_sql, query))


@mcp.tool(annotations=EXPORTACAO)
async def exportar_consulta(ctx: Context, query: str, nome_arquivo: str = "", descricao: str = "",
                            grafico: str = "") -> str:
    """Grava o resultado COMPLETO de uma consulta SELECT/WITH numa planilha do Excel (.xlsx) na pasta
    Documentos\\CEOSoftware\\Exportacoes do usuário e devolve o caminho, o total de linhas e uma amostra de 3
    linhas (o conteúdo não volta para você). Use SOMENTE quando o usuário pedir uma planilha (ou um gráfico em
    planilha) ou confirmar a exportação que você ofereceu: o consultar_sql avisa quando o resultado passa do
    limite de uma resposta. Mesmas regras do consultar_sql (filtro de empresa, colunas pelo nome, dados pessoais
    mascarados), sem TOP. `nome_arquivo`: nome curto do conteúdo (ex.: 'produtos_ncm'); data e hora são
    acrescentadas. `descricao`: uma frase dizendo o que a planilha contém, com período e filtros (ex.: 'Produtos
    ativos com NCM, todos os grupos'), que vai para a aba Sobre e é o título do gráfico. `grafico`: vazio (sem
    gráfico), 'colunas' ou 'barras' (rankings, até 30 itens), 'linha' (evolução no tempo) ou 'pizza'
    (participação, até 10 fatias); a primeira coluna da consulta é o rótulo (produto, mês, vendedor) e as colunas
    de valor seguintes viram as séries (até 4), e o gráfico usa as primeiras linhas: ordene a consulta."""
    if (motivo := await _bloqueio_licenca(ctx)):
        return _json({"erro": motivo})
    return _com_aviso(await anyio.to_thread.run_sync(FERRAMENTAS.exportar_consulta, query, nome_arquivo, descricao,
                                                     grafico))


class AlertaDashboard(BaseModel):
    """Limites de alerta de um cartão."""
    model_config = ConfigDict(extra="ignore")
    amarelo: float = Field(description="A partir deste valor o cartão fica em Atenção.")
    vermelho: float = Field(description="A partir deste valor fica Crítico. Vermelho maior que amarelo = quanto maior, "
                                        "pior (ex.: vencidos); menor que amarelo = quanto menor, pior.")


class CartaoDashboard(BaseModel):
    """Um cartão de um painel 'cartoes': mostra o valor de uma coluna da consulta do painel."""
    model_config = ConfigDict(extra="ignore")
    rotulo: str = Field(description="Nome do indicador (ex.: 'Faturamento').")
    coluna: str = Field(description="Coluna da consulta do painel com o valor.")
    formato: str = Field("", description="moeda, numero, inteiro ou percentual (valor já em %, ex.: 12.5); "
                                         "vazio = automático.")
    comparar_com: str = Field("", description="Coluna com o valor do período anterior: mostra a variação %.")
    rotulo_comparacao: str = Field("", description="Nome do período anterior (ex.: 'nov/2026').")
    sentido: str = Field("maior_melhor", description="maior_melhor (vendas), menor_melhor (vencidos, custos) ou "
                                                     "neutro (compras): a cor da variação.")
    meta: Optional[float] = Field(None, description="Meta informada pelo USUÁRIO na conversa (o ERP não tem metas): "
                                                    "barra de progresso.")
    alerta: Optional[AlertaDashboard] = Field(None, description="Limites de alerta, só para o que pede ação.")
    texto: str = Field("", description="Coluna de texto para cartão de destaque (ex.: nome do produto mais vendido).")
    tendencia: str = Field("", description="Consulta SELECT opcional (rótulo, valor), até 31 pontos em ordem, "
                                           "para a mini-tendência sob o número.")
    calculo: str = Field(description="O que o número significa e a conta, em português simples e sem nomes de "
                                     "colunas (ex.: 'Vendas menos devoluções do período, com os descontos "
                                     "abatidos'). Descreva o que a SUA consulta faz. Aparece ao passar o mouse.")
    exemplo: str = Field("", description="A mesma conta com números inventados, para o leitor entender (ex.: 'R$ "
                                         "10.000 vendidos menos R$ 500 devolvidos = R$ 9.500'). Aparece ao passar o "
                                         "mouse e na impressão.")


class PainelDashboard(BaseModel):
    """Um painel do dashboard."""
    model_config = ConfigDict(extra="ignore")
    tipo: str = Field(description="cartoes (números de relance), colunas, barras (ranking), linha (evolução), "
                                  "participacao (partes de um todo) ou tabela (lista).")
    titulo: str = Field("", description="Título do painel (opcional nos cartões).")
    query: str = Field(description="Consulta SELECT/WITH. Cartões: 1 linha, uma coluna por número. Gráficos: "
                                   "rótulo na 1ª coluna, valores em seguida (até 4 séries), na ordem em que devem "
                                   "aparecer. Tabela: até 50 linhas.")
    largura: str = Field("metade", description="metade ou inteira (cartões ocupam sempre a largura toda).")
    formato: str = Field("", description="Formato das colunas de valor: moeda, numero, inteiro ou percentual.")
    criterio: str = Field("", description="Obrigatório em gráficos e tabelas: o que entra e como é calculado, em "
                                          "português simples e sem nomes de colunas (ex.: 'Vendas menos devoluções, "
                                          "por dia; dia sem venda aparece com zero').")
    cartoes: List[CartaoDashboard] = Field(default_factory=list, description="Só no tipo cartoes: até 6.")
    exemplo: str = Field("", description="Gráficos e tabelas: a conta do criterio com números inventados.")


class TermoLegenda(BaseModel):
    """Um termo da legenda do dashboard."""
    model_config = ConfigDict(extra="ignore")
    termo: str = Field(description="O termo como aparece no painel (ex.: 'Risco alto').")
    texto: str = Field(description="O que significa, em português simples (ex.: 'parado entre 2 e 3 vezes o seu "
                                   "intervalo normal de compra').")


@mcp.tool(annotations=EXPORTACAO)
async def gerar_dashboard(ctx: Context, titulo: str, paineis: List[PainelDashboard], descricao: str = "",
                          analise: Optional[List[str]] = None, nome_arquivo: str = "", pdf: bool = False,
                          legenda: Optional[List[TermoLegenda]] = None) -> str:
    """Monta um DASHBOARD em HTML (cartões, gráficos e tabelas) na pasta Documentos\\CEOSoftware\\Exportacoes do
    usuário e abre no navegador. Use quando ele pedir dashboard, painel, resumo visual ou visão geral com gráficos.
    Antes, confira as colunas das views (descrever_tabela). Monte até 8 painéis, um por consulta, com as mesmas
    regras do consultar_sql (filtro de empresa, permissões, dados pessoais mascarados):
    - comece por um painel 'cartoes' (3 a 6 números de relance: total, média, contagem, saldo), com comparar_com
      quando o período anterior fizer sentido e alerta só para o que pede ação (vencidos, abaixo do mínimo);
    - 'barras' para ranking (ordene e não use TOP: o gráfico mostra os 10 primeiros, ou 25 na largura inteira, e
      calcula a participação sobre o total), 'colunas' para poucas categorias, faixas ou meses, 'linha' para
      evolução no tempo, 'participacao' para partes de um todo (até 5 partes + Outros), 'tabela' para a lista que
      o usuário vai ler item a item;
    - os nomes das colunas aparecem na tela: use apelidos legíveis e com acento (AS [Mais antigo], AS [Saídas]);
    - não repita num cartão o total de um gráfico ao lado;
    - explique toda conta: calculo em cada cartão e criterio em cada gráfico e tabela, com um exemplo fictício
      (exemplo) sempre que a conta não for óbvia. Eles formam a seção "Como os números são calculados", no fim da
      página (variação, alerta, média e participação o programa explica sozinho);
    - rótulos que se entendam sozinhos (ex.: 'Clientes que compraram em 12 meses', e não 'Clientes na base').
    `legenda`: até 8 termos do painel explicados (estágios, siglas, faixas), em "Como ler este painel".
    `descricao`: período e filtros (vai no cabeçalho). `analise`: até 5 frases de conclusão, SÓ se você já conhece
    os números (de consultas anteriores); senão deixe vazio e comente na conversa. Se uma consulta falhar, nada é
    gravado e o erro diz qual painel corrigir. A resposta traz um resumo de cada painel e os destaques calculados.
    `pdf`: true quando o usuário pedir o dashboard em PDF. O HTML é gravado do mesmo jeito, o PDF (A4 paisagem) sai
    ao lado e é ele que abre; se o PDF falhar, pdf_erro diz o motivo e o HTML abre no navegador."""
    if (motivo := await _bloqueio_licenca(ctx)):
        return _json({"erro": motivo})
    dados = [p.model_dump() for p in paineis]
    termos = [t.model_dump() for t in legenda] if legenda else None
    return _com_aviso(await anyio.to_thread.run_sync(FERRAMENTAS.gerar_dashboard, titulo, dados, descricao,
                                                     analise or None, nome_arquivo, bool(pdf), termos))


@mcp.tool(annotations=SOMENTE_LEITURA)
async def perguntas_prontas(ctx: Context, categoria: str = "") -> str:
    """Perguntas prontas da CEOSoftware que o usuário pode usar (as de áreas do ERP sem permissão ficam de fora).
    Use quando ele perguntar quais perguntas prontas existem: mostre título e categoria e, quando ele escolher,
    faça a pergunta escolhida trocando cada {argumento} do texto pelo que ele informar (pergunte o que faltar;
    vazio usa o padrão). `categoria`: parte do nome da categoria (ex.: 'vendas') para listar só ela."""
    if (motivo := await _bloqueio_licenca(ctx)):
        return _json({"erro": motivo})
    lista = await anyio.to_thread.run_sync(_perguntas_liberadas)
    filtro = categoria.strip().casefold()
    if filtro:
        lista = [x for x in lista if filtro in x.categoria.casefold()]
    FERRAMENTAS.registrar_pergunta_pronta("ferramenta", categoria=filtro or "todas", total=len(lista))
    cat = PERGUNTAS.catalogo
    ramo = [s.nome for s in await anyio.to_thread.run_sync(_segmentos_descritos)]
    return _com_aviso(_json({
        "versao": cat.versao, "atualizado_em": cat.atualizado_em, "total": len(lista),
        **({"segmento_do_cliente": ", ".join(ramo)} if ramo else {}),
        "perguntas": [{"id": x.id, "titulo": x.titulo, "categoria": x.categoria, "texto": x.texto_inteiro,
                       **({"do_segmento": True} if x.segmentos else {}),
                       **({"argumentos": [{"nome": a.nome, "descricao": a.descricao, "obrigatorio": a.obrigatorio,
                                           "padrao": a.padrao} for a in x.argumentos]} if x.argumentos else {})}
                      for x in lista]}))


@mcp.tool(annotations=CONSULTA_LICENCA)
async def situacao_licenca(ctx: Context) -> str:
    """Mostra se a licença do MCP está liberada, até quando vale e, se não estiver, o motivo e o que
    fazer, e o uso de hoje (teto de linhas por dia e de consultas por minuto). Quando a licença está
    recusada, verifica de novo na hora (ex.: depois de copiar o .key novo).
    Também lê de novo, na hora, as permissões do usuário no menu do ERP: areas_sem_permissao e, em
    o_que_bloqueia, a rotina e o sistema que bloqueiam cada área. Chame quando o usuário disser que uma área
    já foi liberada para ele no ERP."""
    _identificar_cliente(ctx)
    await _acompanhar_perguntas(ctx)
    if CONTROLE is None:
        return _json({"liberada": False, "mensagem": ERRO_CONFIG})
    s = await _situacao(ESPERA_FERRAMENTA)
    if s is not None and not s.liberada:
        s = await _situacao(ESPERA_FERRAMENTA, reverificar=True)
    await _avisar_mudanca(ctx, s)
    if s is None:
        return _json({"liberada": False, "mensagem": "A licença ainda está sendo verificada. Tente de novo em instantes."})
    dados = s.para_dict()
    if USO is not None:
        dados["uso"] = USO.situacao()  # teto de linhas por dia e consultas por minuto
        dados["uso"]["limite_linhas_exportacao"] = CFG.regras.max_linhas_exportacao or "exportação desligada"
    if ACESSO is not None:
        r = await anyio.to_thread.run_sync(ACESSO.conferir)
        dados["usuario_erp"] = {"usuario": CFG.sessao.usuario_erp, **r.para_dict()}
        if not r.liberado:
            dados["liberada"] = False
            dados["mensagem"] = r.mensagem
    if CFG is not None:
        p = await anyio.to_thread.run_sync(lambda: FERRAMENTAS.permissoes_erp(atualizar=True))
        dados["permissoes_erp"] = {
            "estado": {permissoes.ATIVO: "conferidas no menu do ERP",
                       permissoes.DESLIGADO: "não se aplica (" + p.detalhe + ")",
                       permissoes.FALHA: "não conferidas: " + p.detalhe}.get(p.estado, p.estado),
            "areas_sem_permissao": list(p.bloqueadas) or "nenhuma"}
        if p.motivos:
            dados["permissoes_erp"]["o_que_bloqueia"] = dict(p.motivos)
    cat = PERGUNTAS.catalogo
    dados["perguntas_prontas"] = ({"versao": cat.versao, "atualizado_em": cat.atualizado_em,
                                   "total": len(cat.perguntas)} if cat.versao else "nenhuma lista instalada")
    ramo = _segmentos_atuais()
    dados["segmento_do_cliente"] = (", ".join((cat.segmento(c).nome if cat.segmento(c) else c) for c in ramo)
                                    if ramo else "nenhum (só as perguntas gerais)")
    return _com_aviso(_json(dados))


if __name__ == "__main__":
    LEITURAS.iniciar()  # colunas e permissões para as instruções, em segundo plano
    if CONTROLE is not None:
        CONTROLE.iniciar()  # verificação ao abrir o aplicativo de IA, em paralelo com o início do protocolo
    mcp.run()
