"""Gera docs/DICIONARIO_AREAS.md: confere o dicionário de áreas (mcpsql/areas_erp.json) contra um banco do ERP.

Uso interno da CEOSoftware (não vai no pacote). Só lê o banco, com a conta de leitura do perfil:

    .\\.venv\\Scripts\\python.exe ferramentas\\gerar_dicionario_areas.py --perfil ceosoft-008

Para cada área, mostra as rotinas e os objetos (tabelas e views) que ela pega naquele banco, e quantos usuários
têm a área liberada; depois, quais áreas ficariam bloqueadas para cada usuário, as rotinas sem área e os
objetos que estão em mais de uma área. Revise o resultado e ajuste o areas_erp.json.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import logging
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from mcpsql import configuracao, permissoes  # noqa: E402
from mcpsql.servidor import Ferramentas  # noqa: E402

# Rotinas que são só o nome do sistema ou um menu que agrupa outros (não dão acesso a dados por si).
CONTEINERES = {"mnucadastros", "mnuconsultas", "mnulancamentos", "mnurelatorios", "mnuutilidades", "mnuutilitarios",
               "mnufinanceiro", "mnutabelas", "mnutipos", "mnulivros", "mnulivrosfiscais", "mnuguias", "mnurecalculos",
               "mnuconfiguracoes", "mnumercadorias", "mnulogistica", "mnunotasfiscais", "mnuoutrossistemas",
               "mnurelfinanceiros", "mnurelcadastros", "btimprimir"}


def _ler(perfil: str):
    cfg = configuracao.carregar(configuracao.caminho_padrao(perfil))
    f = Ferramentas(cfg, log=logging.getLogger("dicionario"))
    conn = f._conectar()
    conn.timeout = 150
    cur = conn.cursor()
    menu = cur.execute("SELECT NomeRotina, NomeSistema, CodUsuario, CAST(LiberadoSN AS int) "
                       "FROM dbo.MenuEstrutura WITH (NOLOCK)").fetchall()
    objetos = [r[0] for r in cur.execute("SELECT name FROM sys.objects WHERE type IN ('U','V') "
                                         "AND is_ms_shipped = 0").fetchall()]
    return cfg, menu, objetos


def gerar(perfil: str, saida: Path) -> None:
    cfg, menu, objetos = _ler(perfil)
    areas = permissoes.carregar_areas()
    sistemas_de = collections.defaultdict(set)
    liberadas_por_usuario = collections.defaultdict(set)
    linhas_por_usuario = collections.defaultdict(list)
    for rotina, sistema, usuario, liberado in menu:
        sistemas_de[rotina].add(sistema)
        linhas_por_usuario[int(usuario)].append((rotina, sistema, liberado, liberado))
        if liberado:
            liberadas_por_usuario[int(usuario)].add(rotina)
    existentes = set(sistemas_de)
    usuarios = sorted({int(r[2]) for r in menu})
    sistemas = sorted({r[1] for r in menu})

    bloqueio = {u: permissoes.areas_bloqueadas(areas, permissoes.RotinasUsuario.de_linhas(linhas_por_usuario[u],
                                                                                          existentes))
                for u in usuarios}
    objetos_por_area = {k: sorted([o for o in objetos if permissoes.casa(o, a.objetos)], key=str.lower)
                        for k, a in areas.items()}
    rotinas_por_area = {k: permissoes.rotinas_da_area(a, existentes) for k, a in areas.items()}

    L = [f"# Dicionário de áreas do ERP (rotinas do menu e objetos do banco)", "",
         "Uso interno da CEOSoftware. Gerado por `ferramentas/gerar_dicionario_areas.py` a partir de "
         "`mcpsql/areas_erp.json`, conferido contra o banco abaixo. **Não edite este arquivo à mão:** ajuste o "
         "`areas_erp.json` e gere de novo.", "",
         f"- Banco: {cfg.conexao.banco} (servidor {cfg.conexao.servidor}), perfil `{perfil}`; gerado em "
         f"{dt.datetime.now():%d/%m/%Y %H:%M}.",
         f"- MenuEstrutura: {len(existentes)} rotinas, {len(usuarios)} usuários, sistemas: {', '.join(sistemas)}.",
         f"- Objetos (tabelas e views) no banco: {len(objetos)}.", "",
         "## Regras", "",
         "- Quem decide são os dois ERPs completos, **WinConte e Gestão (CSCOMERCIAL)**: a rotina que o usuário tem num "
         "deles só conta neles. Os outros sistemas (CSFinanc, CSCompras, CSBalcao, CSPAFECF...) só contam para a rotina "
         "que ele não tem em nenhum dos dois. O menu guarda sistemas antigos que a empresa não usa mais, e um bloqueio "
         "esquecido neles não fecha a área.",
         "- A área segue as suas **rotinas de consulta** (`mnuCns*`, listadas em cada área abaixo). Uma consulta "
         "bloqueada (LiberadoSN = 0) em **qualquer** sistema que conta para ela não vale. A área fica "
         "liberada se pelo menos uma consulta dela estiver liberada em todos esses sistemas.",
         "- Cada consulta do menu tem a sua área: notas de saída, pedidos, orçamentos e vendas são áreas separadas "
         "(o mesmo em compras, estoque e transportadores). Bloquear uma consulta fecha só as views dela.",
         "- Consultas que ficam na área mas **não decidem** (`nao_decidem` no dicionário): a `mnuCnsNotasFiscais` "
         "(mostra notas de vários tipos), as consultas secundárias de notas (`mnuCNSNotaSaida...`, "
         "`mnuCNSNotaEntrada...`), a `mnuCnsMediaVendas` (vendas seguem também os relatórios de venda) e a "
         "`mnuCnsFornecedores`.",
         "- Se o usuário não tem nenhuma consulta da área (a área não tem consulta, ou ela só existe num sistema que "
         "ele não tem), vale a regra geral: a área fica liberada se **qualquer** rotina dela estiver liberada em "
         "**qualquer** sistema que conta para ela.",
         "- Se o usuário não tem **nenhuma** rotina da área (ex.: pedidos de venda, que só existem no CSLogis e no "
         "CSPedido), ele não usa o sistema da área, e a área não se aplica a ele. Usuário sem nenhuma rotina no menu "
         "fica com todas as áreas bloqueadas.",
         "- Só contam rotinas de menu, consulta e relatório de **uma** área. Não liberam área nenhuma: botões de dentro "
         "das telas (`CRGravar`, `NFSNovo`...), painéis (`plTotaisReceber`...) e relatórios que juntam duas áreas "
         "(`mnuRelMensalPagarReceber`, `mnuRelPagarReceber`, `mnuCnsIntegradaPagarReceber`).",
         "- Área cujas rotinas não existem neste banco não é aplicada.",
         "- Um objeto em duas áreas fica bloqueado se qualquer uma estiver bloqueada.",
         "- O bloqueio é pelo nome do objeto: dados da área em objetos fora do dicionário não são barrados.",
         "- Os cadastros são subáreas do grupo **Cadastros**, conforme os grupos de menu do ERP (Mercadorias, Clientes "
         "e Fornecedores, Vendedores e Compradores, Veículos, Cadastros gerais).",
         "- Fornecedores ficam na tabela `Clientes`: a área de clientes segue a consulta de clientes; quem não tem "
         "nenhuma consulta de clientes é liberado pelas rotinas de fornecedores.",
         "- Ficam fora do bloqueio as tabelas de apoio (empresas, unidades, tipos e motivos, regiões, feriados, CEP) "
         "e as tabelas públicas (NCM, CNAE, TIPI, NBS, IBPT).", "",
         "## Áreas", "",
         "| Grupo | Área | Rotinas neste banco | Objetos | Usuários com a área bloqueada |",
         "|---|---|---|---|---|"]
    for k, a in areas.items():
        bloq = [u for u in usuarios if k in bloqueio[u]]
        aplicada = "" if rotinas_por_area[k] else " (não se aplica: nenhuma rotina neste banco)"
        L.append(f"| {a.grupo} | {a.descricao}{aplicada} | {len(rotinas_por_area[k])} | {len(objetos_por_area[k])} | "
                 f"{', '.join(map(str, bloq)) or '—'} |")
    for k, a in areas.items():
        L += ["", f"### {permissoes.nome_completo(a)} (`{k}`)", "",
              f"**Rotinas de consulta (decidem a área):** "
              + (", ".join(f"`{r}`" for r in rotinas_por_area[k] if permissoes.decide(areas[k], r))
                 or "nenhuma (vale qualquer rotina da área)"), "",
              f"**Rotinas ({len(rotinas_por_area[k])}):** "
              + (", ".join(f"`{r}`" for r in rotinas_por_area[k]) or "nenhuma neste banco"), "",
              f"**Objetos ({len(objetos_por_area[k])}):** "
              + (", ".join(f"`{o}`" for o in objetos_por_area[k]) or "nenhum neste banco")]

    L += ["", "## Áreas bloqueadas por usuário", "",
          "| CodUsuario | Rotinas liberadas | Áreas bloqueadas |", "|---|---|---|"]
    for u in usuarios:
        nomes = [permissoes.nome_completo(areas[k]) for k in bloqueio[u]]
        L.append(f"| {u} | {len(liberadas_por_usuario[u])} | {', '.join(nomes) or 'nenhuma'} |")

    em_varias = {o: [areas[k].descricao for k in areas if o in objetos_por_area[k]] for o in objetos}
    em_varias = {o: v for o, v in em_varias.items() if len(v) > 1}
    L += ["", f"## Objetos em mais de uma área ({len(em_varias)})", ""]
    L += [f"- `{o}`: {', '.join(v)}" for o, v in sorted(em_varias.items(), key=lambda x: x[0].lower())] or ["- nenhum"]

    sem_area = sorted([r for r in existentes
                       if not any(r in rotinas_por_area[k] for k in areas)
                       and permissoes.normalizar_nome(r) not in CONTEINERES
                       and r not in sistemas], key=str.lower)
    L += ["", f"## Rotinas sem área ({len(sem_area)})", "",
          "Não liberam nem bloqueiam nada. Revise se alguma deveria entrar numa área.", "",
          ", ".join(f"`{r}`" for r in sem_area)]
    saida.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"{saida} gerado: {len(areas)} áreas, {len(usuarios)} usuários, {len(sem_area)} rotinas sem área.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--perfil", default="ceosoft-008", help="perfil cujo banco será lido (padrão: ceosoft-008)")
    p.add_argument("--saida", type=Path, default=RAIZ / "docs" / "DICIONARIO_AREAS.md")
    a = p.parse_args()
    gerar(a.perfil, a.saida)


if __name__ == "__main__":
    main()
