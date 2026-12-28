"""Criação da dbo.mcpUsuarioAcesso pelo instalador (configurar.py --criar-procedure)."""

import types
from pathlib import Path

import pyodbc
import pytest

import configurar
from mcpsql import acesso_erp, procedure_acesso
from mcpsql.acesso_erp import Resultado

RAIZ = Path(__file__).resolve().parent.parent
FALHA_LOGIN = pyodbc.Error("28000", "[28000] Login failed for user 'x'. (18456)")


class _Conn:
    """Conexão falsa: guarda os comandos; `linhas` são as respostas em ordem; `erro_em` falha no comando com o texto."""

    def __init__(self, linhas=(), erro_em=""):
        self.linhas, self.erro_em = list(linhas), erro_em
        self.comandos, self.eventos, self.autocommit = [], [], True

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        comando = params[0] if params and "sp_executesql" in sql else sql
        self.comandos.append((sql, comando))
        if self.erro_em and self.erro_em in comando:
            raise pyodbc.ProgrammingError("42000", "sem permissão (262)")
        return self

    def fetchone(self):
        return self.linhas.pop(0)

    def commit(self):
        self.eventos.append("commit")

    def rollback(self):
        self.eventos.append("rollback")

    def close(self):
        self.eventos.append("close")


# ---------------------------------------------------------------- mcpsql/procedure_acesso.py
@pytest.mark.parametrize("executa, falta", [(1, False), (0, True), (None, True)])
def test_falta(executa, falta):
    assert procedure_acesso.falta(_Conn([(executa, "csagente_leitura")])) == (falta, "csagente_leitura")


@pytest.mark.parametrize("linha, pode", [((1, 0), True), ((0, 1), True), ((0, 0), False), ((None, None), False)])
def test_pode_criar_exige_administrador_ou_dono_da_base(linha, pode):
    assert procedure_acesso.pode_criar(_Conn([linha]), "ERP") is pode


def test_pode_criar_sem_acesso_a_base():
    assert procedure_acesso.pode_criar(_Conn(erro_em="IS_SRVROLEMEMBER"), "ERP") is False


def test_criar_so_mexe_na_base_do_perfil_e_na_procedure():
    conn = _Conn()
    procedure_acesso.criar(conn, "ERP]X", "leitura]y")
    assert [sql for sql, _ in conn.comandos] == ["EXEC [ERP]]X].sys.sp_executesql ?"] * 3
    apagar, criar, permitir = [c for _, c in conn.comandos]
    assert apagar == ("IF OBJECT_ID(N'dbo.mcpUsuarioAcesso', N'P') IS NOT NULL DROP PROCEDURE dbo.mcpUsuarioAcesso;")
    assert criar == procedure_acesso.SQL_CRIAR
    assert permitir == "GRANT EXECUTE ON dbo.mcpUsuarioAcesso TO [leitura]]y];"
    assert conn.eventos == ["commit"] and conn.autocommit is True


def test_criar_desfaz_tudo_se_falhar():
    conn = _Conn(erro_em="GRANT")
    with pytest.raises(pyodbc.Error):
        procedure_acesso.criar(conn, "ERP", "csagente_leitura")
    assert conn.eventos == ["rollback"] and conn.autocommit is True


# ---------------------------------------------------------------- configurar.py --criar-procedure
def _cfg(servidor="SRV", banco="ERP", exigir=True):
    return types.SimpleNamespace(
        conexao=types.SimpleNamespace(servidor=servidor, banco=banco, usuario="csagente_leitura"),
        sessao=types.SimpleNamespace(exigir_gerente=exigir, codusuario=7, usuario_erp="ANA"),
        senha_leitura=lambda: "segredo-leitura")


@pytest.fixture
def ambiente(monkeypatch):
    """Perfis, conexões e console falsos. `faltam`: bases sem a procedure; `admins`: contas administradoras (None =
    usuário do Windows); `respostas` e `senhas`: o que quem instala digita."""
    a = types.SimpleNamespace(perfis={"matriz": _cfg()}, faltam={"ERP"}, admins={"sa": "certa"}, respostas=[], senhas=[],
                              resultado=Resultado(True, acesso_erp.GERENTE), criadas=[], conexoes=[], log=[], erro_criar=None)

    def conectar(conexao, usuario, senha, timeout, somente_leitura=True):
        a.conexoes.append((conexao.banco, usuario, somente_leitura))
        if usuario != "csagente_leitura" and (usuario not in a.admins or a.admins[usuario] != senha):
            raise FALHA_LOGIN
        conn = _Conn()
        conn.banco, conn.usuario = conexao.banco, usuario
        return conn

    def criar(conn, banco, usuario):
        if a.erro_criar:
            raise a.erro_criar
        a.criadas.append((banco, conn.usuario, usuario))

    monkeypatch.setattr(configurar.configuracao, "perfis_configurados", lambda: list(a.perfis))
    monkeypatch.setattr(configurar.configuracao, "caminho_padrao", lambda perfil: perfil)
    monkeypatch.setattr(configurar.configuracao, "carregar", lambda perfil: a.perfis[perfil])
    monkeypatch.setattr(configurar, "conectar", conectar)
    monkeypatch.setattr(configurar, "_ler_senha", lambda texto: a.senhas.pop(0))
    monkeypatch.setattr("builtins.input", lambda texto="": a.respostas.pop(0))
    monkeypatch.setattr(configurar, "destinos_log_padrao", lambda: [])
    monkeypatch.setattr(configurar, "criar_log_auditoria",
                        lambda destinos: types.SimpleNamespace(info=lambda *p: a.log.append(p)))
    monkeypatch.setattr(procedure_acesso, "falta", lambda conn: (conn.banco in a.faltam, "csagente_leitura"))
    monkeypatch.setattr(procedure_acesso, "pode_criar", lambda conn, banco: conn.usuario in a.admins)
    monkeypatch.setattr(procedure_acesso, "criar", criar)
    monkeypatch.setattr(acesso_erp, "consultar", lambda conn, cod, usuario: a.resultado)
    return a


def test_nada_a_fazer_nao_pede_conta(ambiente, capsys):
    ambiente.faltam = set()
    configurar._criar_procedures("")
    assert ambiente.criadas == [] and "está ativa" in capsys.readouterr().out


def test_usuario_do_windows_administrador_cria_sem_perguntar(ambiente, capsys):
    ambiente.admins = {None: None}
    configurar._criar_procedures("")
    assert ambiente.criadas == [("ERP", None, "csagente_leitura")]
    assert "OK: procedure criada em ERP." in capsys.readouterr().out
    assert ambiente.log[0][1] == "procedure_criada"


def test_enter_usa_o_sa_e_a_senha_errada_e_pedida_de_novo(ambiente, capsys):
    ambiente.respostas, ambiente.senhas = ["", ""], ["errada", "certa"]
    configurar._criar_procedures("")
    saida = capsys.readouterr().out
    assert ambiente.criadas == [("ERP", "sa", "csagente_leitura")]
    assert "recusou a conta 'sa'" in saida
    assert "certa" not in saida and "certa" not in str(ambiente.log)  # a senha não aparece nem vai para o log


def test_deixar_para_depois_avisa_e_sai_com_3(ambiente, capsys):
    ambiente.respostas = ["n"]
    with pytest.raises(SystemExit) as e:
        configurar._criar_procedures("")
    assert e.value.code == 3 and ambiente.criadas == []
    assert "sem a conferência diária" in capsys.readouterr().out


def test_conta_que_nao_e_administradora_e_recusada(ambiente, monkeypatch, capsys):
    ambiente.respostas, ambiente.senhas = ["comum", "", ""], ["x", "x", "x"]
    ambiente.admins = {"comum": "x"}
    monkeypatch.setattr(procedure_acesso, "pode_criar", lambda conn, banco: False)
    with pytest.raises(SystemExit):
        configurar._criar_procedures("")
    assert ambiente.criadas == [] and "não é administradora" in capsys.readouterr().out


def test_varios_perfis_pedem_a_conta_uma_vez_por_servidor(ambiente):
    ambiente.perfis = {"a": _cfg("SRV", "ERP"), "b": _cfg("srv", "ERP2"), "c": _cfg("SRV", "erp"),
                       "d": _cfg("OUTRO", "ERP3"), "e": _cfg("SRV", "ERP4", exigir=False)}
    ambiente.faltam = {"ERP", "ERP2", "ERP3", "ERP4"}
    ambiente.respostas, ambiente.senhas = ["", ""], ["certa", "certa"]
    configurar._criar_procedures("")
    # a base repetida (erp) entra uma vez; o perfil sem a exigência de gerente (ERP4) não entra
    assert [c[0] for c in ambiente.criadas] == ["ERP", "ERP2", "ERP3"]
    assert ambiente.respostas == [] and ambiente.senhas == []


def test_so_o_perfil_pedido(ambiente):
    ambiente.perfis = {"a": _cfg(banco="ERP"), "b": _cfg(banco="ERP2")}
    ambiente.faltam, ambiente.admins = {"ERP", "ERP2"}, {None: None}
    configurar._criar_procedures("b")
    assert [c[0] for c in ambiente.criadas] == ["ERP2"]


def test_avisa_quando_o_usuario_do_perfil_vai_ser_bloqueado(ambiente, capsys):
    ambiente.admins = {None: None}
    ambiente.resultado = Resultado(False, acesso_erp.SEM_PERMISSAO, "o usuário do ERP ANA não está liberado")
    configurar._criar_procedures("")
    assert "o MCP vai parar neste perfil: o usuário do ERP ANA não está liberado" in capsys.readouterr().out


@pytest.mark.parametrize("motivo, erro", [(acesso_erp.SEM_PROCEDURE, None), (acesso_erp.GERENTE, FALHA_LOGIN)])
def test_falha_ao_criar_ou_executar_sai_com_3(ambiente, motivo, erro, capsys):
    ambiente.admins, ambiente.erro_criar = {None: None}, erro
    ambiente.resultado = Resultado(True, motivo, "falta")
    with pytest.raises(SystemExit) as e:
        configurar._criar_procedures("")
    assert e.value.code == 3 and "OK: procedure criada" not in capsys.readouterr().out and ambiente.log == []


def test_perfil_fora_do_ar_nao_impede_os_outros(ambiente, monkeypatch, capsys):
    ambiente.perfis = {"fora": _cfg("LONGE", "X"), "b": _cfg("SRV", "ERP")}
    ambiente.admins = {None: None}
    normal = configurar.conectar

    def conectar(conexao, *a, **kw):
        if conexao.servidor == "LONGE":
            raise pyodbc.OperationalError("08001", "sem rede")
        return normal(conexao, *a, **kw)

    monkeypatch.setattr(configurar, "conectar", conectar)
    with pytest.raises(SystemExit) as e:
        configurar._criar_procedures("")
    assert e.value.code == 3 and [c[0] for c in ambiente.criadas] == ["ERP"]
    assert "perfil fora não conferido" in capsys.readouterr().out


def test_instalador_confere_a_procedure_no_final_de_toda_execucao():
    ps1 = (RAIZ / "instalar.ps1").read_text(encoding="utf-8-sig")
    passo = ps1.index('"configurar.py" "--criar-procedure"')
    assert ps1.index("foreach ($p in $perfisExtras)") < passo < ps1.index("# 9. Encerra o Claude Desktop")
    assert '"-NaoFecharClaude", "-SemProcedure"' in ps1  # nos perfis extras, só o instalador principal confere
