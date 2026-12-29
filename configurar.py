"""
Configuração do mcp-sql nesta máquina (login do ERP + escolha da empresa)
=========================================================================
Executado pelo instalar.ps1, e de novo sempre que for preciso trocar de empresa ou de base.
Deve ser executado COM O USUÁRIO DO WINDOWS que vai usar a IA (Claude, Codex ou Antigravity): a senha da conta de
leitura é cifrada com DPAPI e só abre para essa conta, nesta máquina.

Passos:
  1. Base: --servidor/--banco, o instalacao.json gravado pelo formulário do instalar.ps1
     (C:\\CEOSoftware\\mcp-ceosoftware, ou a pasta do programa) ou o
     CSLogin.xml do ERP, nessa ordem.
  2. Login do ERP: a conta SQL de login (csagente_login, senha digitada e NÃO gravada) executa a
     dbo.csspValidaSenha; o usuário precisa estar ativo e ser gerente ou usuário do MCP (variável
     UsrMCPCEOSoftware com Conteudo 1 na UsuariosConfiguracaoVariavel), salvo --nao-exigir-gerente.
  3. Empresa: uma das empresas de EmpresasAutorizado do usuário. Vira o filtro obrigatório. A licença de cada
     empresa escolhida é conferida na CSAPI antes de gravar: empresa fora da licença (ou com o usuário fora dela)
     não entra; escolha de novo entre as outras. Num perfil que já existe, Enter mantém as empresas atuais.
  4. Conta de leitura (csagente_leitura): a senha é testada e as permissões conferidas no banco;
     se a conta puder gravar ou ler a tabela Usuarios, a configuração é recusada.
  5. Grava %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\config.json com a senha cifrada e o selo.

Perfis (vários servidores/bancos para o mesmo usuário): --perfil <nome> grava config_<perfil>.json e
usa instalacao_<perfil>.json e licenca_<perfil>.json; sem --perfil, os arquivos de sempre (perfil padrão).
Os outros usos também aceitam --perfil.

Outros usos:
  python configurar.py --mostrar   mostra a configuração atual (sem senha) e se o selo confere
  python configurar.py --testar    conecta com a configuração atual, confere a conta de leitura e valida a
                                   licença na CSAPI (código de saída 2 se a licença não estiver liberada)
  python configurar.py --zerar-limite        zera a contagem de uso de hoje (libera na hora)
  python configurar.py --limites 50000       muda o teto de linhas por dia (--limite-minuto N: consultas
                                             por minuto; 0 = sem limite), sem refazer o login
  python configurar.py --limite-exportacao 200000   muda o teto de linhas de uma planilha exportada para o
                                             Excel (0 = sem exportação), sem refazer o login
  python configurar.py --criar-procedure     confere em cada perfil (ou no --perfil) a dbo.mcpUsuarioAcesso, da
                                             conferência diária do usuário do ERP, e a cria onde faltar. O
                                             instalar.ps1 roda isto no final. Código de saída 3 se ficou faltando

Ao final da configuração, a licença é validada de novo. Sem o arquivo .key ou sem resposta da CSAPI, não dá para
conferir no passo 3: a configuração é gravada mesmo assim, mas o MCP fica indisponível nos aplicativos de IA até a
licença ser resolvida (ver mcpsql/licenca.py).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import getpass
import json
import os
import re
import shutil
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pyodbc

from mcpsql import acesso_erp, cofre, configuracao, erp, licenca, permissoes, procedure_acesso, uso
from mcpsql.conexao import conectar, ler_cslogin, mensagem_falha_conexao, problemas_conta_leitura
from mcpsql.configuracao import (
    BANCO_VALIDO, SEPARADOR_NOMES, SERVIDOR_VALIDO, Conexao, Configuracao, ConfiguracaoInvalida, Regras, Sessao,
)
from mcpsql.sql_guard import parse_lista
from mcpsql.servidor import Ferramentas, criar_log_auditoria, destinos_log_padrao
from version import VERSION

TENTATIVAS_SENHA = 3
MAX_OPCOES_BASE = 20  # acima disso, a escolha da base começa por um filtro
# Servidor e banco gravados pelo formulário do instalar.ps1 (sem senha), em ordem: a pasta comum da
# máquina/TS (o analista informa uma vez para todos os usuários) e a pasta do programa (versões anteriores,
# ou quando a pasta comum não pôde ser usada).
ARQUIVOS_INSTALACAO = [
    Path(r"C:\CEOSoftware\mcp-ceosoftware\instalacao.json"),
    Path(__file__).resolve().parent / "instalacao.json",
]


def _sair(msg: str, codigo: int = 1) -> None:
    """Mostra a mensagem de erro e encerra."""
    print(f"\nERRO: {msg}", file=sys.stderr)
    sys.exit(codigo)


def _ler_senha(texto: str) -> str:
    """Lê uma senha mostrando um * por caractere (Backspace apaga). Fora de um console, usa o getpass."""
    if sys.platform != "win32" or not sys.stdin.isatty():
        return getpass.getpass(texto)
    import msvcrt
    print(texto, end="", flush=True)
    chars: List[str] = []
    while True:
        c = msvcrt.getwch()
        if c in ("\r", "\n"):
            print()
            return "".join(chars)
        if c == "\x03":  # Ctrl+C
            print()
            raise KeyboardInterrupt
        if c in ("\x08", "\x7f"):  # Backspace
            if chars:
                chars.pop()
                print("\b \b", end="", flush=True)
            continue
        if c in ("\x00", "\xe0"):  # setas, F1...: descarta o segundo código da tecla
            msvcrt.getwch()
            continue
        if c < " ":
            continue
        chars.append(c)
        print("*", end="", flush=True)


def _erro_login(e: pyodbc.Error) -> bool:
    """True quando o servidor recusou a conta ou a senha (erro 18456, SQLSTATE 28000)."""
    return "18456" in str(e) or (bool(e.args) and e.args[0] == "28000")


def _perguntar(texto: str, padrao: str = "") -> str:
    """input() com valor padrão."""
    resposta = input(f"{texto}{f' [{padrao}]' if padrao else ''}: ").strip()
    return resposta or padrao


def _escolher(titulo: str, opcoes: List[str]) -> int:
    """Lista numerada; devolve o índice escolhido."""
    print(f"\n{titulo}")
    for i, o in enumerate(opcoes, 1):
        print(f"  {i}. {o}")
    while True:
        r = input("Número: ").strip()
        if r.isdigit() and 1 <= int(r) <= len(opcoes):
            return int(r) - 1
        print("Opção inválida.")


def _numeros_escolhidos(resposta: str, total: int) -> Optional[List[int]]:
    """'1' → [0]; '1,3' ou '1 3' → [0, 2]; 'T' → todas. None se a resposta for inválida."""
    r = resposta.strip().upper()
    if r in ("T", "TODAS"):
        return list(range(total))
    partes = [p for p in re.split(r"[,;\s]+", r) if p]
    if not partes or not all(p.isdigit() and 1 <= int(p) <= total for p in partes):
        return None
    return list(dict.fromkeys(int(p) - 1 for p in partes))  # sem repetir, na ordem digitada


def _escolher_varias(titulo: str, opcoes: List[str], padrao: Sequence[int] = ()) -> List[int]:
    """Lista numerada; devolve os índices escolhidos (um, vários ou todos). `padrao`: índices que o Enter mantém
    (as empresas que o perfil já tem)."""
    print(f"\n{titulo}")
    for i, o in enumerate(opcoes, 1):
        print(f"  {i}. {o}")
    print("Uma empresa: o número (ex.: 1). Várias: os números separados por vírgula (ex.: 1,3). Todas: T.")
    print("Com várias, as consultas trazem os dados delas juntos, e a licença precisa incluir o CNPJ de cada uma.")
    if padrao:
        atuais = ",".join(str(i + 1) for i in padrao)
        nova = next((i + 1 for i in range(len(opcoes)) if i not in padrao), None)
        print(f"Enter mantém as empresas atuais deste perfil ({atuais})."
              + (f" Para incluir uma empresa, digite as atuais e a nova (ex.: {atuais},{nova})." if nova else ""))
    while True:
        resposta = input("Número(s): ")
        if padrao and not resposta.strip():
            return list(padrao)
        escolha = _numeros_escolhidos(resposta, len(opcoes))
        if escolha:
            return escolha
        print("Opção inválida.")


def _lista_arg(valor: Optional[str]) -> Optional[List[str]]:
    """'a, b' → ['a', 'b']; None mantém o padrão."""
    if valor is None:
        return None
    return [p.strip() for p in valor.split(",") if p.strip()]


def _argumentos() -> argparse.Namespace:
    """Argumentos de linha de comando."""
    p = argparse.ArgumentParser(description="Configura o mcp-sql nesta máquina (login do ERP).")
    p.add_argument("--perfil", default="",
                   help="nome do perfil (ex.: matriz): grava config_<perfil>.json; sem ele, o perfil sem nome das instalações antigas")
    p.add_argument("--config", type=Path, default=None, help="arquivo de configuração (padrão: %%LOCALAPPDATA%%)")
    p.add_argument("--mostrar", action="store_true", help="mostra a configuração atual e sai")
    p.add_argument("--testar", action="store_true", help="testa a configuração atual e sai")
    p.add_argument("--zerar-limite", action="store_true",
                   help="zera a contagem de uso de hoje (libera na hora quem atingiu o limite diário) e sai")
    p.add_argument("--criar-procedure", action="store_true",
                   help="cria a dbo.mcpUsuarioAcesso nas bases dos perfis onde ela faltar (pede uma conta administradora) e sai")
    g = p.add_argument_group("base")
    g.add_argument("--servidor")
    g.add_argument("--banco")
    g.add_argument("--cslogin", type=Path, default=Path(r"C:\CEOSoftware\CSLogin.xml"))
    g.add_argument("--driver", default="ODBC Driver 17 for SQL Server")
    g.add_argument("--encrypt", default="yes",
                   help="criptografia da conexão (yes, padrão; no só para servidor antigo sem TLS 1.2)")
    g.add_argument("--trust-server-certificate", default="yes")
    g = p.add_argument_group("contas SQL")
    g.add_argument("--auth-login", choices=("sql", "windows"), default="sql",
                   help="conta que valida o login do ERP: sql (csagente_login) ou windows (conta atual)")
    g.add_argument("--usuario-login", default="csagente_login")
    g.add_argument("--usuario-leitura", default="csagente_leitura")
    g = p.add_argument_group("regras do login")
    g.add_argument("--nao-exigir-gerente", action="store_true", help="aceita usuários que não são gerentes nem usuários do MCP")
    g.add_argument("--empresas-somente-ativas", action="store_true")
    g = p.add_argument_group("regras das consultas (padrão = CSAgente)")
    g.add_argument("--colunas-empresa", help="padrão: CodEmpresa")
    g.add_argument("--tabelas-bloqueadas", help="padrão: Usuarios (Usuarios é sempre incluída)")
    g.add_argument("--modo-empresa", choices=("filtrar", "estrito"))
    g.add_argument("--tabelas-globais")
    g.add_argument("--colunas-sensiveis", help="padrões com * (vazio desativa: não recomendado)")
    g.add_argument("--nao-mascarar-conteudo", action="store_true", help="não recomendado")
    g.add_argument("--max-linhas", type=int)
    g.add_argument("--timeout", type=int, help="timeout de cada consulta, em segundos")
    g.add_argument("--limites", type=int, metavar="LINHAS_DIA",
                   help="teto de linhas por dia (padrão 20000; 0 = sem limite). Sozinho, só altera a "
                        "configuração existente, sem refazer o login")
    g.add_argument("--limite-minuto", type=int, metavar="CONSULTAS",
                   help="teto de consultas por minuto (padrão 30; 0 = sem limite). Sozinho, como --limites")
    g.add_argument("--limite-exportacao", type=int, metavar="LINHAS",
                   help="teto de linhas de uma planilha exportada para o Excel (padrão 100000; 0 = sem "
                        "exportação). Sozinho, como --limites")
    return p.parse_args()


def _regras(a: argparse.Namespace, anterior: Optional[Regras] = None) -> Regras:
    """Regras padrão do CSAgente com os ajustes dos argumentos. Os tetos de uso já gravados (`anterior`, de
    uma configuração existente) continuam valendo ao refazer a configuração, salvo --limites/--limite-minuto/
    --limite-exportacao."""
    padrao = Regras()
    base_limites = anterior or padrao
    bloqueadas = _lista_arg(a.tabelas_bloqueadas) or list(padrao.tabelas_bloqueadas)
    if not any(t.lower().split(".")[-1] == "usuarios" for t in bloqueadas):
        bloqueadas.append("Usuarios")  # a tabela de senhas nunca é liberada
    sensiveis = (padrao.colunas_sensiveis if a.colunas_sensiveis is None
                 else sorted(parse_lista(a.colunas_sensiveis)))
    return Regras(
        colunas_empresa=_lista_arg(a.colunas_empresa) or list(padrao.colunas_empresa),
        tabelas_bloqueadas=bloqueadas,
        modo_empresa=a.modo_empresa or padrao.modo_empresa,
        tabelas_globais=_lista_arg(a.tabelas_globais) or [],
        colunas_sensiveis=sensiveis,
        mascarar_conteudo=not a.nao_mascarar_conteudo,
        max_linhas=a.max_linhas or padrao.max_linhas,
        timeout_segundos=a.timeout or padrao.timeout_segundos,
        limite_linhas_dia=base_limites.limite_linhas_dia if a.limites is None else a.limites,
        limite_consultas_minuto=(base_limites.limite_consultas_minuto if a.limite_minuto is None
                                 else a.limite_minuto),
        max_linhas_exportacao=(base_limites.max_linhas_exportacao if a.limite_exportacao is None
                               else a.limite_exportacao),
    )


def _arquivos_instalacao(perfil: str = "") -> List[Path]:
    """ARQUIVOS_INSTALACAO do perfil: instalacao.json (padrão) ou instalacao_<perfil>.json, nas mesmas pastas."""
    sufixo = configuracao.sufixo_perfil(perfil)
    if not sufixo:
        return list(ARQUIVOS_INSTALACAO)
    return [a.with_name(f"instalacao{sufixo}.json") for a in ARQUIVOS_INSTALACAO]


def _base_da_instalacao(perfil: str = "") -> Optional[Tuple[str, str]]:
    """Servidor e banco informados pelo analista no formulário do instalar.ps1: o primeiro
    instalacao.json (do perfil) de ARQUIVOS_INSTALACAO que existir e tiver valores válidos."""
    for arquivo in _arquivos_instalacao(perfil):
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8-sig"))
            servidor, banco = str(dados.get("servidor", "")).strip(), str(dados.get("banco", "")).strip()
        except (OSError, ValueError, AttributeError):
            continue
        if SERVIDOR_VALIDO.match(servidor) and BANCO_VALIDO.match(banco):
            return servidor, banco
    return None


def _escolher_base(a: argparse.Namespace) -> Tuple[str, str]:
    """Servidor e banco: argumentos, CSLogin.xml ou digitados."""
    if a.servidor and a.banco:
        return a.servidor.strip(), a.banco.strip()
    perfil = getattr(a, "perfil", "")
    salva = _base_da_instalacao(perfil)
    if salva:
        print(f"Base definida na instalação ({_arquivos_instalacao(perfil)[0].name}): {salva[0]} — {salva[1]}")
        return salva
    bases = ler_cslogin(a.cslogin)
    if len(bases) == 1 and not perfil:  # num perfil extra, a única base do CSLogin.xml pode ser a do padrão
        print(f"Base do CSLogin.xml: {bases[0][0]} — {bases[0][1]}")
        return bases[0]
    while len(bases) > MAX_OPCOES_BASE:
        print(f"\nO CSLogin.xml tem {len(bases)} bases.")
        filtro = _perguntar("Digite parte do nome do servidor ou da base (vazio = digitar servidor e base)")
        if not filtro:
            bases = []
            break
        achadas = [b for b in bases if filtro.casefold() in f"{b[0]} {b[1]}".casefold()]
        if not achadas:
            print("Nenhuma base encontrada com esse trecho.")
        elif len(achadas) > MAX_OPCOES_BASE:
            print(f"{len(achadas)} bases encontradas; digite um trecho maior.")
        else:
            bases = achadas
    if bases:
        opcoes = [f"{s} — {b}" for s, b in bases] + ["Outra (digitar)"]
        i = _escolher("Bases do ERP encontradas no CSLogin.xml:", opcoes)
        if i < len(bases):
            return bases[i]
    return _perguntar("Servidor SQL (ex.: SERVIDOR\\INSTANCIA)"), _perguntar("Nome da base")


def _outros_perfis(perfil: str) -> List[str]:
    """Perfis configurados para este usuário do Windows, menos o atual ('padrão' = config.json)."""
    nomes = [n or "padrão" for n in configuracao.perfis_configurados()]
    return [n for n in nomes if n != (perfil or "padrão")]


def _mostrar(caminho: Path, perfil: str) -> None:
    """Resumo da configuração atual, sem a senha."""
    try:
        cfg = configuracao.carregar(caminho)
    except ConfiguracaoInvalida as e:
        _sair(str(e))
    c, s, r = cfg.conexao, cfg.sessao, cfg.regras
    print(f"Versão do mcp-sql: {VERSION}")
    outros = _outros_perfis(perfil)
    print(f"Perfil:           {perfil or 'padrão'}"
          + (f" (outros: {', '.join(outros)}; veja com --perfil <nome>)" if outros else ""))
    print(f"Arquivo:          {caminho}")
    principal, alternativo = destinos_log_padrao()
    print(f"Log de acesso:    {principal} (se a pasta não puder ser usada: {alternativo})")
    print(f"Base:             {c.servidor} — {c.banco}")
    print(f"Conta de leitura: {c.usuario} (senha cifrada com DPAPI)")
    print(f"Empresa(s):       {s.descricao_empresas()}")
    print(f"Usuário do ERP:   {s.usuario_erp} (código {s.codusuario})")
    print("Acesso ao MCP:    " + ("gerente ou usuário do MCP (variável UsrMCPCEOSoftware), conferido no app a cada dia"
                                  if s.exigir_gerente else "qualquer usuário ativo (instalado com --nao-exigir-gerente)"))
    print(f"Configurado em:   {s.configurado_em} por {s.usuario_windows}")
    print(f"Modo empresa:     {r.modo_empresa} | colunas: {', '.join(r.colunas_empresa)}")
    print(f"Bloqueadas:       {', '.join(r.tabelas_bloqueadas)}")
    print(f"Sensíveis:        {len(r.colunas_sensiveis)} padrão(ões) | mascarar conteúdo: {r.mascarar_conteudo}")
    print(f"Limites:          {r.max_linhas} linhas, {r.timeout_segundos}s, {r.max_caracteres_resposta} caracteres")
    u = uso.ControleUso(uso.caminho_uso(perfil), r.limite_linhas_dia, r.limite_consultas_minuto).situacao()
    print(f"Teto de uso:      {uso.descrever(r.limite_linhas_dia, r.limite_consultas_minuto)}")
    print(f"Exportação Excel: {_texto_exportacao(r.max_linhas_exportacao)}")
    print(f"Uso de hoje:      {u['linhas_hoje']} linhas"
          + (f" (contagem zerada em {u['zerado_em']})" if u.get("zerado_em") else "")
          + "; para liberar: configurar.py --zerar-limite")
    print("Selo:             confere")
    licencas, problemas = licenca.ler_licencas()
    nomes = ", ".join(lic.caminho.name for lic in licencas) or "nenhum arquivo"
    print(f"Licença:          {nomes} (em {licenca.PASTA_LICENCA}; tipo {licenca.TIPO_LICENCA})")
    for problema in problemas:
        print(f"                  AVISO: {problema}")
    reg = licenca.ler_registro(licenca.caminho_registro(perfil))
    if reg:
        print(f"Última validação: {reg['dia']} (validade {reg.get('validade') or 'sem validade'}); "
              "para validar agora: configurar.py --testar")
    else:
        print("Última validação: nenhuma (para validar agora: configurar.py --testar)")
    _mostrar_permissoes(cfg)


def _mostrar_permissoes(cfg: Configuracao) -> None:
    """Áreas do ERP sem permissão para o usuário (rotinas do menu), que a IA não consulta."""
    try:
        p = Ferramentas(cfg).permissoes_erp()
    except Exception as e:  # noqa: BLE001 - só informativo
        print(f"Permissões ERP:   não conferidas ({e})")
        return
    if p.estado == permissoes.DESLIGADO:
        print(f"Permissões ERP:   não se aplicam ({p.detalhe}): nenhuma área bloqueada")
    elif p.estado == permissoes.FALHA:
        print(f"Permissões ERP:   AVISO: {p.detalhe}. Até conseguir ler, a IA não consulta nenhuma área do ERP.")
    else:
        print("Permissões ERP:   áreas sem permissão no menu do ERP (a IA não consulta):"
              + ("" if p.motivos else " " + ("; ".join(p.bloqueadas) or "nenhuma")))
        for area, motivo in p.motivos:
            print(f"                  - {area}: {motivo}")
        if p.detalhe:
            print(f"                  AVISO: {p.detalhe}")


def _verificar_licenca(cfg: Configuracao, perfil: str) -> bool:
    """Valida a licença na CSAPI e mostra o resultado. Não impede a configuração: sem licença, o MCP só fica
    indisponível nos aplicativos de IA até ela ser resolvida."""
    print("\nVerificando a licença na CSAPI (pode levar até 1 minuto)...")
    try:
        empresas = Ferramentas(cfg).cnpjs_empresas()
    except RuntimeError as e:
        print(f"AVISO: licença não verificada: {e}.")
        return False
    s = licenca.verificar_empresas(empresas, cfg.sessao.usuario_erp, registro=licenca.caminho_registro(perfil))
    if s.liberada:
        print(f"Licença liberada: validade {s.validade or 'sem validade'} (arquivo {s.arquivo}).")
        return True
    print(f"AVISO: licença NÃO liberada: {s.mensagem}")
    print("O MCP fica indisponível nos aplicativos de IA até a licença ser resolvida.")
    return False


def _erro_tls(e: pyodbc.Error) -> bool:
    """True quando a falha de conexão é da criptografia (TLS/SSL), e não de senha ou rede."""
    texto = str(e).lower()
    return any(p in texto for p in ("ssl", "tls", "encryption", "criptograf", "certificate", "certificado"))


def _conferir_conta(conexao: Conexao, usuario: str, senha: str, bloqueadas: List[str], timeout: int,
                    sensiveis: List[str] = (), senha_recusada_volta: bool = False) -> bool:
    """Conecta com a conta de leitura e encerra com erro se ela não for somente leitura.

    Com senha_recusada_volta, a senha recusada pelo servidor devolve False (para pedir de novo)
    em vez de encerrar.
    """
    try:
        with closing(conectar(conexao, usuario, senha, timeout)) as conn:
            diag = problemas_conta_leitura(conn, bloqueadas, sensiveis)
    except pyodbc.Error as e:
        if senha_recusada_volta and _erro_login(e):
            return False
        _sair(f"Não foi possível conectar com a conta de leitura '{usuario}': {e}")
    for aviso in diag.avisos:
        print(f"AVISO: {aviso}")
    if diag.graves:
        _sair("A conta de leitura NÃO é somente leitura, configuração recusada:\n  - "
              + "\n  - ".join(diag.graves)
              + "\nRode o script criar_logins_csagente.sql (como sysadmin) e use a conta csagente_leitura.")
    return True


def _conferir_usuario_mcp(conexao: Conexao, usuario_leitura: str, senha: str, usuario: erp.UsuarioErp,
                          timeout: int) -> erp.UsuarioErp:
    """Confere com a conta de leitura se o usuário do ERP é usuário do MCP (variável UsrMCPCEOSoftware = 1).

    Usado quando a conta de login não lê a dbo.UsuariosConfiguracaoVariavel (criar_logins_csagente.sql antigo na
    base) e o usuário não é gerente: a conta de leitura lê a tabela. Encerra com "Acesso negado" se ele não for
    usuário do MCP ou se nem a conta de leitura conseguir ler a variável.
    """
    try:
        with closing(conectar(conexao, usuario_leitura, senha, timeout)) as conn:
            liberado, conteudos = erp.ler_usuario_mcp(conn.cursor(), usuario.codigo)
    except erp.VariavelIlegivel as e:
        _sair(f"Acesso negado: não foi possível conferir se {usuario.nome} é usuário do MCP nem com a conta de "
              f"leitura '{usuario_leitura}' ({e}). Rode de novo o criar_logins_csagente.sql nesta base "
              "(como sysadmin).")
    except pyodbc.Error as e:
        _sair(f"Falha ao conferir o usuário do MCP com a conta de leitura: {e}")
    if not liberado:
        _sair(f"Acesso negado: {erp.motivo_sem_acesso(conteudos)}")
    print(f"Usuário {usuario.nome} validado como usuário do MCP (conferido com a conta de leitura).")
    return dataclasses.replace(usuario, acesso="usuário do MCP", pendente=False)


def _somente_windows(base: Conexao) -> Optional[bool]:
    """O servidor aceita só a autenticação do Windows? True = sim; False = modo misto; None = não deu para saber.

    Conecta no master com o usuário do Windows de quem instala, só para ler SERVERPROPERTY: as contas SQL
    não servem para isso, porque é justamente elas que o servidor recusa quando o modo misto está desligado.
    Sem acesso desse usuário ao SQL Server, não há como saber (None).
    """
    try:
        teste = dataclasses.replace(base, banco="master", timeout_conexao=10)
        with closing(conectar(teste, None, None, 10)) as conn:
            valor = conn.cursor().execute(
                "SELECT CAST(SERVERPROPERTY('IsIntegratedSecurityOnly') AS int)").fetchone()[0]
    except (pyodbc.Error, ValueError, TypeError):
        return None
    return None if valor is None else bool(valor)


def _alertar_modo_autenticacao(base: Conexao) -> bool:
    """Avisa (sem interromper) quando o servidor aceita só a autenticação do Windows. Devolve True se avisou."""
    if not _somente_windows(base):
        return False
    print(f"\nATENÇÃO: o SQL Server {base.servidor} aceita só a autenticação do Windows (modo misto desligado).")
    print("As contas csagente_login e csagente_leitura são contas SQL: o servidor vai recusá-las com qualquer senha.")
    print("Peça ao administrador do SQL Server para ligar o modo misto e reiniciar o serviço (PASSO 0 do passo a")
    print("passo, item \"Antes\"). A instalação continua; se as contas forem recusadas, configure este perfil")
    print("de novo depois da mudança.\n")
    return True


def _conectar_login(base: Conexao, usuario_login: Optional[str],
                    somente_windows: bool = False) -> Tuple[pyodbc.Connection, Conexao]:
    """Abre a conexão da conta de login, pedindo de novo a senha recusada (até TENTATIVAS_SENHA vezes).

    Devolve a conexão e a base (sem criptografia, se quem instala aceitou seguir sem ela).
    """
    for tentativa in range(1, TENTATIVAS_SENHA + 1):
        senha = _ler_senha(f"Senha da conta SQL '{usuario_login}' (não será gravada): ") if usuario_login else None
        try:
            try:
                return conectar(base, usuario_login, senha, 30, somente_leitura=False), base
            except pyodbc.Error as e:
                if base.encrypt == "no" or not _erro_tls(e):
                    raise
                # Servidor antigo sem TLS 1.2: só segue sem criptografia com a confirmação de quem instala.
                print(f"\nO servidor não aceitou a conexão criptografada: {e}")
                print("Sem criptografia, os dados das consultas e a senha do ERP passam em texto aberto pela rede.")
                if input("Continuar SEM criptografia? (S/N): ").strip().upper() != "S":
                    _sair("Configuração cancelada. Atualize o SQL Server (TLS 1.2) ou rode de novo e aceite "
                          "sem criptografia.")
                base = dataclasses.replace(base, encrypt="no")
                return conectar(base, usuario_login, senha, 30, somente_leitura=False), base
        except pyodbc.Error as e:
            if usuario_login and _erro_login(e) and tentativa < TENTATIVAS_SENHA:
                print(f"O servidor recusou a conta '{usuario_login}'. Confira a senha e digite de novo "
                      f"(tentativa {tentativa + 1} de {TENTATIVAS_SENHA}).")
                continue
            dica = ""
            if usuario_login and _erro_login(e):
                dica = ("\nO servidor aceita só a autenticação do Windows: ligue o modo misto (PASSO 0, item "
                        "\"Antes\") e configure de novo." if somente_windows else
                        "\nSe a senha estiver certa, veja o motivo no log do SQL Server (PASSO 0 do passo a passo: "
                        "modo de autenticação e xp_readerrorlog).")
            _sair(f"Não foi possível conectar para validar o login: {e}{dica}")
    raise AssertionError("inalcançável")


def _testar(caminho: Path, perfil: str) -> None:
    """Carrega a configuração, conecta e confere a conta."""
    try:
        cfg = configuracao.carregar(caminho)
        senha = cfg.senha_leitura()
    except ConfiguracaoInvalida as e:
        _sair(str(e))
    _conferir_conta(cfg.conexao, cfg.conexao.usuario, senha, cfg.regras.tabelas_bloqueadas,
                    cfg.regras.timeout_segundos, cfg.regras.colunas_sensiveis)
    print("OK: conexão feita e conta de leitura conferida (somente leitura, sem acesso às tabelas bloqueadas).")
    _mostrar_permissoes(cfg)
    if not _verificar_licenca(cfg, perfil):
        sys.exit(2)


def _bases_sem_procedure(perfis: Sequence[str]) -> Tuple[List[Tuple[Configuracao, str]], bool]:
    """Bases dos perfis em que falta a dbo.mcpUsuarioAcesso, uma vez cada: (configuração do perfil, usuário da conta
    de leitura na base). O segundo valor diz se todas as bases puderam ser conferidas.

    Perfil instalado com -NaoExigirGerente não usa a conferência diária: não entra.
    """
    faltam: List[Tuple[Configuracao, str]] = []
    vistas, todas = set(), True
    for perfil in perfis:
        nome = perfil or "sem nome"
        try:
            cfg = configuracao.carregar(configuracao.caminho_padrao(perfil))
            c = cfg.conexao
            chave = (c.servidor.lower(), c.banco.lower())
            if not cfg.sessao.exigir_gerente or chave in vistas:
                continue
            vistas.add(chave)
            with closing(conectar(c, c.usuario, cfg.senha_leitura(), 30)) as conn:
                falta, usuario = procedure_acesso.falta(conn)
        except ConfiguracaoInvalida as e:
            print(f"AVISO: perfil {nome} não conferido: {e}")
            todas = False
            continue
        except pyodbc.Error as e:
            print(f"AVISO: perfil {nome} não conferido: {mensagem_falha_conexao(e, c.servidor, c.banco) or e}")
            todas = False
            continue
        if falta:
            faltam.append((cfg, usuario))
    return faltam, todas


def _conectar_admin(conexao: Conexao) -> Optional[pyodbc.Connection]:
    """Conexão com uma conta que pode criar a procedure: a do Windows de quem instala ou, se ela não puder, uma conta
    SQL digitada (a senha não é gravada). None se quem instala deixar para depois."""
    try:
        conn = conectar(conexao, None, None, 30, somente_leitura=False)
        if procedure_acesso.pode_criar(conn, conexao.banco):
            return conn
        conn.close()
    except pyodbc.Error:
        pass  # o usuário do Windows não entra neste servidor: segue com a conta SQL
    print("Para criar agora, informe uma conta administradora do SQL Server (ex.: sa). A senha não será gravada.")
    print("Para deixar para depois, digite N no lugar da conta.")
    conta = "sa"
    for tentativa in range(1, TENTATIVAS_SENHA + 1):
        conta = _perguntar("Conta administradora", conta)
        if conta.upper() == "N":
            return None
        senha = _ler_senha(f"Senha da conta SQL '{conta}' (não será gravada): ")
        resta = f" (tentativa {tentativa + 1} de {TENTATIVAS_SENHA})" if tentativa < TENTATIVAS_SENHA else ""
        if not senha:
            print(f"Senha vazia.{resta}")
            continue
        try:
            conn = conectar(conexao, conta, senha, 30, somente_leitura=False)
        except pyodbc.Error as e:
            if not _erro_login(e):
                print(f"Não foi possível conectar: {mensagem_falha_conexao(e, conexao.servidor, conexao.banco) or e}")
                return None
            print(f"O servidor recusou a conta '{conta}'. Confira a conta e a senha.{resta}")
            continue
        finally:
            senha = ""
        if procedure_acesso.pode_criar(conn, conexao.banco):
            return conn
        conn.close()
        print(f"A conta '{conta}' não é administradora do servidor nem dona da base {conexao.banco}.{resta}")
    return None


def _executar_procedure(cfg: Configuracao) -> acesso_erp.Resultado:
    """Executa a procedure nova com a conta de leitura, como o app faz na primeira pergunta do dia."""
    c = cfg.conexao
    with closing(conectar(c, c.usuario, cfg.senha_leitura(), 30)) as conn:
        return acesso_erp.consultar(conn, cfg.sessao.codusuario, cfg.sessao.usuario_erp)


def _criar_procedures(perfil: str) -> None:
    """--criar-procedure: cria a dbo.mcpUsuarioAcesso nas bases dos perfis (ou só do --perfil) onde ela faltar.

    Encerra com código 3 se alguma base ficou sem a procedure ou não pôde ser conferida.
    """
    faltam, completo = _bases_sem_procedure([perfil] if perfil else configuracao.perfis_configurados())
    if not faltam:
        if completo:
            print("OK: a conferência diária do usuário do ERP está ativa nas bases dos perfis.")
            return
        sys.exit(3)
    log = criar_log_auditoria(destinos_log_padrao())
    por_servidor: Dict[str, List[Tuple[Configuracao, str]]] = {}
    for item in faltam:
        por_servidor.setdefault(item[0].conexao.servidor.lower(), []).append(item)
    for itens in por_servidor.values():
        servidor = itens[0][0].conexao.servidor
        bases = ", ".join(cfg.conexao.banco for cfg, _ in itens)
        print(f"\nFalta a procedure {acesso_erp.PROCEDURE} em {servidor}: {bases}.")
        print("Ela confere a cada dia se o usuário do ERP continua liberado para o MCP.")
        conn = _conectar_admin(itens[0][0].conexao)
        if conn is None:
            completo = False
            print(f"AVISO: procedure não criada em {servidor}. O MCP funciona, mas sem a conferência diária. Para criar "
                  "depois, rode o instalador de novo ou o SQL da procedure (Passo 0 do guia de instalação).")
            continue
        with closing(conn):
            for cfg, usuario in itens:
                banco = cfg.conexao.banco
                try:
                    procedure_acesso.criar(conn, banco, usuario)
                    r = _executar_procedure(cfg)
                except (pyodbc.Error, ConfiguracaoInvalida) as e:
                    completo = False
                    print(f"AVISO: não foi possível criar ou conferir a procedure em {banco}: {e}")
                    continue
                if r.motivo == acesso_erp.SEM_PROCEDURE:
                    completo = False
                    print(f"AVISO: a procedure foi criada em {banco}, mas a conta de leitura não consegue executá-la.")
                    continue
                print(f"OK: procedure criada em {banco}.")
                if not r.liberado:
                    print(f"AVISO: com a conferência ativa, o MCP vai parar neste perfil: {r.mensagem}")
                log.info("%s %s", "procedure_criada", json.dumps(
                    {"servidor": servidor, "banco": banco, "procedure": acesso_erp.PROCEDURE,
                     "windows": f"{os.getenv('USERDOMAIN', '')}\\{getpass.getuser()}"}, ensure_ascii=False))
    if not completo:
        sys.exit(3)


def _empresas_anteriores(caminho: Path) -> List[str]:
    """Códigos das empresas da configuração que já existe neste perfil (o Enter mantém na instalação complementar)."""
    try:
        return list(configuracao.carregar(caminho).sessao.empresas) if caminho.is_file() else []
    except ConfiguracaoInvalida:
        return []


def _escolher_empresas(empresas: List[Tuple[str, str]], atuais: Sequence[str] = (),
                       titulo: str = "Empresas autorizadas:") -> List[Tuple[str, str]]:
    """Escolha das empresas do perfil entre `empresas` ((código, nome)); com uma só, ela é escolhida."""
    if len(empresas) == 1:
        print(f"\nEmpresa: {empresas[0][0]} - {empresas[0][1]}")
        return list(empresas)
    padrao = [i for i, (c, _) in enumerate(empresas) if c in atuais]
    return [empresas[i] for i in _escolher_varias(titulo, [f"{c} - {n}" for c, n in empresas], padrao)]


# Sem o .key ou sem resposta da CSAPI, a licença não pode ser conferida na escolha: só avisa.
LICENCA_NAO_CONFERIDA = ("sem_arquivo", "sem_conexao")


def _conferir_licenca_empresas(escolhidas: List[Tuple[str, str]], empresas: List[Tuple[str, str]],
                               cnpjs: Dict[str, str], usuario: str, atuais: Sequence[str] = ()
                               ) -> List[Tuple[str, str]]:
    """Confere na CSAPI a licença de cada empresa escolhida, antes de gravar o perfil.

    Empresa recusada (CNPJ fora da licença, usuário fora dela, licença vencida ou desativada, empresa sem CNPJ no
    ERP) não entra: o usuário escolhe de novo entre as que não foram recusadas. Se não sobrar nenhuma, a
    configuração termina com erro. Quando a licença for liberada, a empresa entra na instalação complementar.
    """
    pasta = Path(tempfile.mkdtemp(prefix="mcpsql-licenca-"))
    registro = pasta / "licenca.json"  # a conferência não mexe no registro da última validação do perfil
    vistas: Dict[str, licenca.Situacao] = {}
    recusadas: Dict[str, str] = {}
    avisou = False
    try:
        while True:
            print("\nConferindo a licença das empresas escolhidas na CSAPI (pode levar até 1 minuto)...")
            for cod, _ in escolhidas:
                cnpj = cnpjs.get(cod, "")
                if not cnpj:
                    recusadas[cod] = "a empresa não tem CNPJ cadastrado no ERP."
                    continue
                s = vistas.get(cnpj)
                if s is None:
                    s = vistas[cnpj] = licenca.verificar(cnpj, usuario, registro=registro)
                if s.liberada:
                    continue
                if s.motivo in LICENCA_NAO_CONFERIDA:
                    if not avisou:
                        print(f"AVISO: a licença não pôde ser conferida agora: {s.mensagem}")
                        avisou = True
                    continue
                recusadas[cod] = s.mensagem
            fora = [(c, n) for c, n in escolhidas if c in recusadas]
            if not fora:
                return escolhidas
            print("\nA licença NÃO vale para:")
            for c, n in fora:
                print(f"  {c} - {n}: {recusadas[c]}")
            restantes = [e for e in empresas if e[0] not in recusadas]
            if not restantes:
                _sair("Nenhuma empresa autorizada para este usuário tem licença válida. Peça à CEOSoftware para "
                      "incluir o CNPJ da empresa e o usuário do ERP na licença e, depois, rode a instalação "
                      "complementar deste perfil (instalar.ps1 -SomenteConfigurar -Perfil <nome>).")
            print("Escolha entre as empresas abaixo (as recusadas ficaram de fora). Quando a licença for liberada, "
                  "inclua a empresa com a instalação complementar deste perfil.")
            escolhidas = _escolher_empresas(restantes, [c for c in atuais if c not in recusadas],
                                            "Empresas autorizadas (sem as recusadas pela licença):")
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def _regras_anteriores(caminho: Path) -> Optional[Regras]:
    """Regras da configuração que já existe neste perfil (para manter os tetos de uso ao refazer)."""
    try:
        return configuracao.carregar(caminho).regras if caminho.is_file() else None
    except ConfiguracaoInvalida:
        return None


def _texto_exportacao(teto: int) -> str:
    """'até 100.000 linhas por planilha' ou 'desligada'."""
    return f"até {teto:,} linhas por planilha".replace(",", ".") if teto else "desligada"


def _ajustar_limites(caminho: Path, a: argparse.Namespace) -> None:
    """--limites / --limite-minuto / --limite-exportacao (grava os tetos na configuração, de novo selada) e
    --zerar-limite (zera a contagem de hoje), sem refazer o login do ERP. Cada mudança fica na auditoria."""
    try:
        cfg = configuracao.carregar(caminho)
    except ConfiguracaoInvalida as e:
        _sair(str(e))
    log = criar_log_auditoria(destinos_log_padrao())
    quem = {"usuario_erp": cfg.sessao.usuario_erp, "windows": f"{os.getenv('USERDOMAIN', '')}\\{getpass.getuser()}",
            "banco": cfg.conexao.banco, "perfil": a.perfil or "padrao"}
    r = cfg.regras
    if a.limites is not None or a.limite_minuto is not None:
        novas = dataclasses.replace(
            r, limite_linhas_dia=r.limite_linhas_dia if a.limites is None else a.limites,
            limite_consultas_minuto=r.limite_consultas_minuto if a.limite_minuto is None else a.limite_minuto)
        try:
            configuracao.carregar(configuracao.gravar(dataclasses.replace(cfg, regras=novas), caminho))
        except (OSError, ConfiguracaoInvalida) as e:
            _sair(f"Não foi possível gravar os limites: {e}")
        print(f"Teto de uso gravado: {uso.descrever(novas.limite_linhas_dia, novas.limite_consultas_minuto)} "
              f"(antes: {uso.descrever(r.limite_linhas_dia, r.limite_consultas_minuto)}).")
        print("Vale quando o aplicativo de IA for reaberto (o Claude Desktop, pelo ícone perto do relógio).")
        log.info("%s %s", "limites_alterados", json.dumps(
            {**quem, "limite_linhas_dia": novas.limite_linhas_dia,
             "limite_consultas_minuto": novas.limite_consultas_minuto,
             "antes": f"{r.limite_linhas_dia}/{r.limite_consultas_minuto}"}, ensure_ascii=False))
        r = novas
    if a.limite_exportacao is not None:
        novas = dataclasses.replace(r, max_linhas_exportacao=a.limite_exportacao)
        try:
            configuracao.carregar(configuracao.gravar(dataclasses.replace(cfg, regras=novas), caminho))
        except (OSError, ConfiguracaoInvalida) as e:
            _sair(f"Não foi possível gravar o limite da exportação: {e}")
        print(f"Exportação para o Excel: {_texto_exportacao(novas.max_linhas_exportacao)} "
              f"(antes: {_texto_exportacao(r.max_linhas_exportacao)}).")
        print("Vale quando o aplicativo de IA for reaberto (o Claude Desktop, pelo ícone perto do relógio).")
        log.info("%s %s", "limite_exportacao_alterado", json.dumps(
            {**quem, "max_linhas_exportacao": novas.max_linhas_exportacao,
             "antes": r.max_linhas_exportacao}, ensure_ascii=False))
        r = novas
    if a.zerar_limite:
        controle = uso.ControleUso(uso.caminho_uso(a.perfil), r.limite_linhas_dia, r.limite_consultas_minuto)
        antes = controle.situacao()["linhas_hoje"]
        try:
            controle.zerar()
        except OSError as e:
            _sair(f"Não foi possível zerar a contagem: {e}")
        print(f"Contagem de hoje zerada (estava em {antes} linhas). Vale na hora, sem reabrir o aplicativo.")
        log.info("%s %s", "limite_zerado", json.dumps({**quem, "linhas_antes": antes}, ensure_ascii=False))


def main() -> None:
    """Fluxo interativo de configuração."""
    if sys.platform != "win32":
        _sair("O mcp-sql só roda em Windows (a senha é protegida com DPAPI).")
    a = _argumentos()
    try:
        a.perfil = configuracao.normalizar_perfil(a.perfil)
    except ValueError as e:
        _sair(str(e))
    caminho = a.config or configuracao.caminho_padrao(a.perfil)
    if a.mostrar:
        return _mostrar(caminho, a.perfil)
    if a.testar:
        return _testar(caminho, a.perfil)
    if a.criar_procedure:
        return _criar_procedures(a.perfil)
    if a.zerar_limite or a.limites is not None or a.limite_minuto is not None or a.limite_exportacao is not None:
        return _ajustar_limites(caminho, a)

    print(f"=== Configuração do MCP SQL Server (somente leitura) - versão {VERSION} ===")
    if a.perfil:
        print(f"Perfil: {a.perfil} (uma base a mais para este usuário: {caminho.name})")
    print(f"Usuário do Windows: {os.getenv('USERDOMAIN', '')}\\{getpass.getuser()}")
    print("A configuração vale só para este usuário do Windows nesta máquina.\n")

    regras = _regras(a, _regras_anteriores(caminho))
    servidor, banco = _escolher_base(a)
    try:
        base = configuracao.validar_conexao({
            "servidor": servidor, "banco": banco, "usuario": a.usuario_leitura, "senha_cifrada": "x",
            "driver": a.driver, "encrypt": a.encrypt, "trust_server_certificate": a.trust_server_certificate,
        })
    except ConfiguracaoInvalida as e:
        _sair(str(e))

    # ---- login do ERP
    somente_windows = _alertar_modo_autenticacao(base) if a.auth_login == "sql" else False
    conn_login, base = _conectar_login(base, a.usuario_login if a.auth_login == "sql" else None, somente_windows)

    with closing(conn_login):
        perfil_txt = f"perfil {a.perfil}, " if a.perfil else ""
        print(f"\nLogin do ERP ({perfil_txt}banco {base.banco} em {base.servidor}): "
              "o usuário pode ser diferente em cada perfil.")
        usuario_erp = ""
        usuario = None
        for tentativa in range(1, TENTATIVAS_SENHA + 1):
            usuario_erp = _perguntar("Usuário do ERP", usuario_erp)
            senha_erp = _ler_senha("Senha do ERP: ")
            try:
                usuario = erp.validar_usuario(conn_login, usuario_erp, senha_erp,
                                              exigir_gerente=not a.nao_exigir_gerente)
                break
            except erp.LoginInvalido:
                print("Usuário ou senha inválidos."
                      + (f" Digite de novo (tentativa {tentativa + 1} de {TENTATIVAS_SENHA}; Enter mantém o usuário)."
                         if tentativa < TENTATIVAS_SENHA else ""))
            except erp.LoginNegado as e:
                _sair(f"Acesso negado: {e}")
            except pyodbc.Error as e:
                _sair(f"Falha ao validar a senha (permissão da conta de login ou procedure ausente): {e}")
            finally:
                senha_erp = ""
        if usuario is None:
            _sair("Login do ERP não validado. Se esqueceu a senha, procure o supervisor do sistema.")
        if usuario.acesso:
            print(f"Usuário {usuario.nome} validado como {usuario.acesso}.")
        if usuario.aviso:
            print(f"AVISO: {usuario.aviso}")
        if usuario.pendente:
            print(f"Se {usuario.nome} é usuário do MCP será conferido com a conta de leitura, depois da senha dela.")
        try:
            empresas = erp.empresas_do_usuario(conn_login, usuario, a.empresas_somente_ativas)
        except erp.LoginNegado as e:
            _sair(str(e))
        except pyodbc.Error as e:
            _sair(f"Falha ao listar empresas: {e}")
        try:
            cnpjs: Optional[Dict[str, str]] = erp.cnpjs_das_empresas(conn_login, [c for c, _ in empresas])
        except pyodbc.Error as e:
            cnpjs = None
            print(f"AVISO: não foi possível ler o CNPJ das empresas para conferir a licença agora: {e}")

    # Só as empresas de EmpresasAutorizado do usuário (erp.empresas_do_usuario) podem ser escolhidas, e só
    # as que a licença cobre (conferidas na CSAPI antes de gravar).
    atuais = _empresas_anteriores(caminho)
    escolhidas = _escolher_empresas(empresas, atuais)
    if cnpjs is not None:
        escolhidas = _conferir_licenca_empresas(escolhidas, empresas, cnpjs, usuario.nome, atuais)
    codempresa = ",".join(c for c, _ in escolhidas)
    nome_empresa = SEPARADOR_NOMES.join(n for _, n in escolhidas)

    # ---- conta de leitura (usada pela IA)
    print()
    for tentativa in range(1, TENTATIVAS_SENHA + 1):
        senha_leitura = _ler_senha(f"Senha da conta SQL de leitura '{a.usuario_leitura}': ")
        if _conferir_conta(base, a.usuario_leitura, senha_leitura, regras.tabelas_bloqueadas,
                           regras.timeout_segundos, regras.colunas_sensiveis,
                           senha_recusada_volta=tentativa < TENTATIVAS_SENHA):
            break
        print(f"O servidor recusou a conta '{a.usuario_leitura}'. Confira a senha e digite de novo "
              f"(tentativa {tentativa + 1} de {TENTATIVAS_SENHA}).")
    if usuario.pendente:
        usuario = _conferir_usuario_mcp(base, a.usuario_leitura, senha_leitura, usuario, regras.timeout_segundos)

    cfg = Configuracao(
        conexao=Conexao(
            servidor=base.servidor, banco=base.banco, usuario=base.usuario,
            senha_cifrada=cofre.cifrar(senha_leitura), driver=base.driver, encrypt=base.encrypt,
            trust_server_certificate=base.trust_server_certificate,
        ),
        sessao=Sessao(
            usuario_erp=usuario.nome, codusuario=usuario.codigo, empresa=codempresa,
            empresa_nome=nome_empresa[:2000],
            usuario_windows=f"{os.getenv('USERDOMAIN', '')}\\{getpass.getuser()}",
            configurado_em=dt.datetime.now().isoformat(timespec="seconds"),
            exigir_gerente=not a.nao_exigir_gerente,
        ),
        regras=regras,
    )
    senha_leitura = ""
    try:
        destino = configuracao.gravar(cfg, caminho)
        configuracao.carregar(destino)  # confere que o servidor vai aceitar o que foi gravado
    except (OSError, ConfiguracaoInvalida) as e:
        _sair(f"Não foi possível gravar a configuração: {e}")
    print(f"\nConfiguração gravada em {destino}")
    print(f"Empresa(s) {cfg.sessao.descricao_empresas()} | usuário do ERP {usuario.nome}")
    _mostrar_permissoes(cfg)
    _verificar_licenca(cfg, a.perfil)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        _sair("Configuração cancelada.", 130)
