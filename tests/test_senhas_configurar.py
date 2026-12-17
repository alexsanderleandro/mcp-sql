"""configurar.py: senha com asteriscos e nova tentativa quando o servidor recusa a senha."""

import sys
import types

import pyodbc
import pytest

import configurar
from mcpsql import configuracao


def _teclas(monkeypatch, teclas):
    """Simula o console: msvcrt.getwch devolve as teclas em ordem; isatty() verdadeiro."""
    fila = list(teclas)
    falso = types.SimpleNamespace(getwch=lambda: fila.pop(0))
    monkeypatch.setitem(sys.modules, "msvcrt", falso)
    monkeypatch.setattr(configurar.sys, "platform", "win32")
    monkeypatch.setattr(configurar.sys.stdin, "isatty", lambda: True, raising=False)


def test_ler_senha_mostra_asteriscos_e_apaga_com_backspace(monkeypatch, capsys):
    _teclas(monkeypatch, ["a", "b", "c", "\x08", "d", "\x00", "H", "\r"])  # \x00 H = seta para cima
    assert configurar._ler_senha("Senha: ") == "abd"
    saida = capsys.readouterr().out
    assert "abd" not in saida and "abc" not in saida
    assert saida.startswith("Senha: ***\b \b*")


def test_ler_senha_ctrl_c_interrompe(monkeypatch):
    _teclas(monkeypatch, ["x", "\x03"])
    with pytest.raises(KeyboardInterrupt):
        configurar._ler_senha("Senha: ")


def test_ler_senha_fora_do_console_usa_getpass(monkeypatch):
    monkeypatch.setattr(configurar.sys.stdin, "isatty", lambda: False, raising=False)
    monkeypatch.setattr(configurar.getpass, "getpass", lambda texto: "via-getpass")
    assert configurar._ler_senha("Senha: ") == "via-getpass"


def _falha_login():
    return pyodbc.Error("28000", "[28000] Login failed for user 'csagente_login'. (18456)")


def _base():
    return configuracao.validar_conexao({"servidor": "SRV", "banco": "ERP", "usuario": "csagente_leitura",
                                         "senha_cifrada": "x"})


def test_conta_de_login_pede_a_senha_de_novo(monkeypatch, capsys):
    senhas = iter(["errada", "certa"])
    monkeypatch.setattr(configurar, "_ler_senha", lambda texto: next(senhas))
    usadas = []

    def conectar(base, usuario, senha, timeout, somente_leitura=True):
        usadas.append(senha)
        if senha != "certa":
            raise _falha_login()
        return "conexao"

    monkeypatch.setattr(configurar, "conectar", conectar)
    conn, _ = configurar._conectar_login(_base(), "csagente_login")
    assert conn == "conexao" and usadas == ["errada", "certa"]
    assert "digite de novo" in capsys.readouterr().out


def test_conta_de_login_encerra_depois_das_tentativas(monkeypatch):
    monkeypatch.setattr(configurar, "_ler_senha", lambda texto: "errada")

    def conectar(*a, **kw):
        raise _falha_login()

    monkeypatch.setattr(configurar, "conectar", conectar)
    with pytest.raises(SystemExit):
        configurar._conectar_login(_base(), "csagente_login")


def test_outro_erro_de_conexao_nao_pede_a_senha_de_novo(monkeypatch):
    chamadas = []
    monkeypatch.setattr(configurar, "_ler_senha", lambda texto: chamadas.append(1) or "x")

    def conectar(*a, **kw):
        raise pyodbc.Error("08001", "[08001] servidor não encontrado")

    monkeypatch.setattr(configurar, "conectar", conectar)
    with pytest.raises(SystemExit):
        configurar._conectar_login(_base(), "csagente_login")
    assert len(chamadas) == 1


def test_conta_de_leitura_senha_recusada_volta_falso(monkeypatch):
    def conectar(*a, **kw):
        raise _falha_login()

    monkeypatch.setattr(configurar, "conectar", conectar)
    assert configurar._conferir_conta(_base(), "csagente_leitura", "errada", [], 30,
                                      senha_recusada_volta=True) is False
    with pytest.raises(SystemExit):
        configurar._conferir_conta(_base(), "csagente_leitura", "errada", [], 30)
