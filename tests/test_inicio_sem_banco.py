"""Início do servidor sem esperar o banco: as leituras das instruções rodam em segundo plano, o initialize espera
no máximo ESPERA_INSTRUCOES e, com o banco travado, o servidor sobe e responde com o erro em vez de travar."""

import json
import logging
import os
import queue
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from mcpsql import cofre, configuracao, permissoes, servidor
from mcpsql.configuracao import Conexao, Configuracao, Regras, Sessao

RAIZ = Path(__file__).resolve().parents[1]
DRIVER = "ODBC Driver 18 for SQL Server"


def _cfg(conexao=None):
    return Configuracao(conexao=conexao or Conexao(servidor="SRV", banco="ERP", senha_cifrada="dpapi:x"),
                        sessao=Sessao(usuario_erp="ANA", codusuario=7, empresa="1", empresa_nome="Matriz"),
                        regras=Regras())


def _coletor():
    """Logger de auditoria que guarda (nível, mensagem) de cada registro."""
    registros = []

    class _Handler(logging.Handler):
        def emit(self, record):
            registros.append((record.levelno, record.getMessage()))

    log = logging.getLogger(f"teste.inicio.{id(registros)}")
    log.setLevel(logging.INFO)
    log.propagate = False
    log.addHandler(_Handler())
    return log, registros


def test_leituras_prontas_entram_nas_instrucoes(monkeypatch):
    """Banco rápido: colunas e áreas sem permissão chegam antes do prazo, como antes da leitura em segundo plano."""
    log, registros = _coletor()
    f = servidor.Ferramentas(_cfg(), log=log)
    monkeypatch.setattr(f, "colunas_views_principais", lambda: "Colunas das views principais: x")
    monkeypatch.setattr(f, "permissoes_erp",
                        lambda: permissoes.Permissoes(permissoes.ATIVO, ("Financeiro › Contas a pagar",)))
    leituras = servidor.LeiturasIniciais(f)
    leituras.iniciar()
    assert leituras.aguardar(5) == ("Colunas das views principais: x", ("Financeiro › Contas a pagar",))
    assert not [m for nivel, m in registros if nivel >= logging.WARNING]


def test_permissoes_com_falha_nao_entram_nas_instrucoes(monkeypatch):
    """Falha ao ler as permissões no início: nada de áreas no texto fixo da sessão (as ferramentas conferem de novo)."""
    f = servidor.Ferramentas(_cfg(), log=_coletor()[0])
    monkeypatch.setattr(f, "colunas_views_principais", lambda: "")
    monkeypatch.setattr(f, "permissoes_erp", lambda: permissoes.falha_fechada(f._areas, "banco fora"))
    leituras = servidor.LeiturasIniciais(f)
    leituras.iniciar()
    assert leituras.aguardar(5) == ("", ())


def test_banco_lento_nao_segura_as_instrucoes(monkeypatch):
    """Banco lento: aguardar devolve sem as listas no prazo, registra o motivo e a leitura termina depois."""
    log, registros = _coletor()
    f = servidor.Ferramentas(_cfg(), log=log)
    liberar = threading.Event()

    def colunas_lentas():
        liberar.wait(10)
        return "Colunas das views principais: x"

    monkeypatch.setattr(f, "colunas_views_principais", colunas_lentas)
    leituras = servidor.LeiturasIniciais(f)
    leituras.iniciar()
    inicio = time.monotonic()
    assert leituras.aguardar(0.2) == ("", ())
    assert time.monotonic() - inicio < 2
    avisos = [m for nivel, m in registros if nivel == logging.WARNING]
    assert len(avisos) == 1 and avisos[0].startswith("colunas_instrucoes ") and "não respondeu em 0.2 s" in avisos[0]
    liberar.set()
    leituras._thread.join(5)
    assert not leituras._thread.is_alive()


def test_sem_configuracao_nao_le_o_banco():
    log, registros = _coletor()
    leituras = servidor.LeiturasIniciais(servidor.Ferramentas(None, "sem configuração", log=log))
    leituras.iniciar()
    assert leituras.aguardar(0) == ("", ()) and leituras._thread is None and not registros


@pytest.mark.permissoes_erp
def test_permissoes_lidas_uma_vez_com_chamadas_ao_mesmo_tempo(monkeypatch):
    """Leitura do início e primeira ferramenta ao mesmo tempo: uma consulta e um registro só."""
    log, registros = _coletor()

    class _Conexao:
        def close(self):
            pass

    f = servidor.Ferramentas(_cfg(), log=log, conectar_fn=_Conexao)
    leituras = []

    def ler(conn, codusuario, areas):
        leituras.append(codusuario)
        time.sleep(0.3)
        return permissoes.Permissoes(permissoes.ATIVO, ("Financeiro › Contas a pagar",))

    monkeypatch.setattr(permissoes, "ler_permissoes", ler)
    resultados = []
    threads = [threading.Thread(target=lambda: resultados.append(f.permissoes_erp())) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert len(leituras) == 1 and len(resultados) == 4 and all(r is resultados[0] for r in resultados)
    assert sum(1 for _, m in registros if m.startswith("permissoes ")) == 1


# ------------------------------------------------------------ ponta a ponta, com o servidor_sql.py de verdade
def _sql_travado():
    """Servidor TCP que aceita a conexão e nunca responde: um SQL Server travado (ex.: memória paginada)."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    conexoes = []

    def aceitar():
        while True:
            try:
                c, _ = sock.accept()
            except OSError:
                return
            conexoes.append(c)

    threading.Thread(target=aceitar, daemon=True).start()
    return sock, conexoes


def _ler_respostas(stdout, fila):
    for linha in stdout:
        try:
            fila.put((time.monotonic(), json.loads(linha)))
        except ValueError:
            continue


def _esperar(fila, pendentes, ident, limite):
    """(instante, mensagem) da resposta com `ident`, guardando em `pendentes` as que chegarem antes."""
    fim = time.monotonic() + limite
    while ident not in pendentes:
        restante = fim - time.monotonic()
        if restante <= 0:
            return None
        try:
            instante, msg = fila.get(timeout=restante)
        except queue.Empty:
            return None
        if "id" in msg:
            pendentes[msg["id"]] = (instante, msg)
    return pendentes.pop(ident)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI só existe no Windows")
def test_servidor_sobe_e_responde_com_o_banco_travado(tmp_path):
    pyodbc = pytest.importorskip("pyodbc")
    if DRIVER not in pyodbc.drivers():
        pytest.skip(f"{DRIVER} não instalado")
    sock, conexoes = _sql_travado()
    porta = sock.getsockname()[1]
    conexao = Conexao(servidor=f"127.0.0.1,{porta}", banco="ERP", senha_cifrada=cofre.cifrar("x"), driver=DRIVER,
                      timeout_conexao=6)
    caminho = configuracao.gravar(_cfg(conexao), tmp_path / "config.json")
    log = tmp_path / "auditoria.log"
    env = dict(os.environ, LOCALAPPDATA=str(tmp_path))  # uso e registro da licença fora da pasta real do usuário
    inicio = time.monotonic()
    p = subprocess.Popen([sys.executable, str(RAIZ / "servidor_sql.py"), "--config", str(caminho), "--logs", str(log)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                         cwd=str(tmp_path))
    fila, pendentes = queue.Queue(), {}
    threading.Thread(target=_ler_respostas, args=(p.stdout, fila), daemon=True).start()

    def enviar(msg):
        p.stdin.write((json.dumps(msg) + "\n").encode())
        p.stdin.flush()

    try:
        enviar({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {"name": "teste", "version": "1"}}})
        r = _esperar(fila, pendentes, 0, 30)
        assert r is not None, "o initialize não respondeu em 30 s (o Claude Code desiste do servidor)"
        # Antes: duas conexões de 6 s ao banco travado antes do initialize (12 s ou mais).
        assert r[0] - inicio < 9
        instrucoes = r[1]["result"]["instructions"]
        assert "SOMENTE LEITURA" in instrucoes and "Colunas das views principais" not in instrucoes
        # Perguntas prontas: o aplicativo é avisado quando a lista muda
        assert r[1]["result"]["capabilities"]["prompts"]["listChanged"] is True
        enviar({"jsonrpc": "2.0", "method": "notifications/initialized"})

        # Ferramenta que depende do banco (licença ainda lendo o CNPJ) e, enquanto ela espera, ping e tools/list.
        enviar({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "listar_tabelas", "arguments": {"filtro": "cns"}}})
        pedido_ping = time.monotonic()
        enviar({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        r = _esperar(fila, pendentes, 2, 5)
        assert r is not None and r[0] - pedido_ping < 2, "o servidor travou enquanto a ferramenta esperava o banco"
        pedido_lista = time.monotonic()
        enviar({"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}})
        r = _esperar(fila, pendentes, 3, 15)
        assert r is not None and r[0] - pedido_lista < 7 and r[1]["result"]["tools"]
        assert "perguntas_prontas" in {t["name"] for t in r[1]["result"]["tools"]}
        enviar({"jsonrpc": "2.0", "id": 4, "method": "prompts/list", "params": {}})
        r = _esperar(fila, pendentes, 4, 30)
        assert r is not None and isinstance(r[1]["result"]["prompts"], list)

        r = _esperar(fila, pendentes, 1, 60)
        assert r is not None, "a ferramenta não respondeu"
        texto = r[1]["result"]["content"][0]["text"]
        assert "erro" in texto and ("não foi possível ler o CNPJ" in texto or "Não foi possível conectar" in texto
                                    or "não está acessível" in texto)
    finally:
        p.kill()
        p.wait(10)
        sock.close()
        for c in conexoes:
            c.close()
    auditoria = log.read_text(encoding="utf-8")
    assert "inicio versao=" in auditoria
    assert "WARNING colunas_instrucoes" in auditoria and "não respondeu em 3 s ao abrir" in auditoria
