"""Instalação: a licença de cada empresa escolhida é conferida antes de gravar o perfil, e na instalação
complementar o Enter mantém as empresas que o perfil já tem."""

from datetime import date

import pytest

import configurar
from mcpsql import erp, licenca

EMPRESAS = [("1", "MATRIZ"), ("2", "FILIAL"), ("3", "LOJA")]
CNPJS = {"1": "11111111000111", "2": "22222222000122", "3": "33333333000133"}


def _situacao(liberada, motivo="ok", mensagem=""):
    return licenca.Situacao(liberada, motivo, mensagem or motivo, date(2026, 12, 18))


def _respostas(monkeypatch, *textos):
    fila = list(textos)
    monkeypatch.setattr("builtins.input", lambda *_: fila.pop(0))
    return fila


def _licenca(monkeypatch, por_cnpj):
    """licenca.verificar falso: por_cnpj = {cnpj: Situacao}; guarda os CNPJs consultados."""
    consultados = []

    def verificar(cnpj, usuario, **kw):
        consultados.append(cnpj)
        assert "registro" in kw and "mcpsql-licenca-" in str(kw["registro"])  # não mexe no registro do perfil
        return por_cnpj[cnpj]
    monkeypatch.setattr(configurar.licenca, "verificar", verificar)
    return consultados


def test_empresas_licenciadas_passam_sem_perguntar_de_novo(monkeypatch):
    _licenca(monkeypatch, {CNPJS["1"]: _situacao(True), CNPJS["2"]: _situacao(True)})
    escolhidas = [EMPRESAS[0], EMPRESAS[1]]
    assert configurar._conferir_licenca_empresas(escolhidas, EMPRESAS, CNPJS, "ANA") == escolhidas


def test_empresa_fora_da_licenca_nao_entra_e_escolhe_de_novo(monkeypatch, capsys):
    """A filial está fora da licença: é citada, sai da lista e o usuário escolhe entre as outras."""
    _licenca(monkeypatch, {CNPJS["1"]: _situacao(True),
                           CNPJS["2"]: _situacao(False, "cnpj_nao_licenciado", "CNPJ fora da licença.")})
    _respostas(monkeypatch, "1")
    escolhidas = configurar._conferir_licenca_empresas([EMPRESAS[0], EMPRESAS[1]], EMPRESAS, CNPJS, "ANA")
    saida = capsys.readouterr().out
    assert escolhidas == [EMPRESAS[0]]
    assert "A licença NÃO vale para:" in saida and "2 - FILIAL: CNPJ fora da licença." in saida
    assert "2. 3 - LOJA" in saida and "FILIAL" not in saida.split("sem as recusadas")[1]


def test_usuario_fora_da_licenca_em_todas_encerra(monkeypatch):
    """Nenhuma empresa sobra: a configuração termina com erro, antes de gravar o perfil."""
    negada = _situacao(False, "usuario_nao_autorizado", "Usuário fora da licença.")
    _licenca(monkeypatch, {c: negada for c in CNPJS.values()})
    _respostas(monkeypatch, "T")
    with pytest.raises(SystemExit):
        configurar._conferir_licenca_empresas([EMPRESAS[0]], EMPRESAS, CNPJS, "ANA")


def test_sem_resposta_da_csapi_so_avisa(monkeypatch, capsys):
    """Sem conexão (ou sem .key) não dá para conferir agora: segue com aviso, uma vez só."""
    sem = _situacao(False, "sem_conexao", "CSAPI fora do ar.")
    _licenca(monkeypatch, {CNPJS["1"]: sem, CNPJS["2"]: sem})
    escolhidas = [EMPRESAS[0], EMPRESAS[1]]
    assert configurar._conferir_licenca_empresas(escolhidas, EMPRESAS, CNPJS, "ANA") == escolhidas
    assert capsys.readouterr().out.count("AVISO: a licença não pôde ser conferida agora") == 1


def test_empresa_sem_cnpj_no_erp_nao_entra(monkeypatch):
    consultados = _licenca(monkeypatch, {CNPJS["1"]: _situacao(True)})
    _respostas(monkeypatch, "1")
    escolhidas = configurar._conferir_licenca_empresas([EMPRESAS[1]], EMPRESAS, {**CNPJS, "2": ""}, "ANA")
    assert escolhidas == [EMPRESAS[0]] and CNPJS["2"] not in consultados


def test_mesmo_cnpj_consultado_uma_vez(monkeypatch):
    consultados = _licenca(monkeypatch, {CNPJS["1"]: _situacao(True)})
    cnpjs = {"1": CNPJS["1"], "2": CNPJS["1"]}
    configurar._conferir_licenca_empresas([EMPRESAS[0], EMPRESAS[1]], EMPRESAS, cnpjs, "ANA")
    assert consultados == [CNPJS["1"]]


def test_enter_mantem_as_empresas_atuais_do_perfil(monkeypatch, capsys):
    """Instalação complementar: Enter mantém as atuais; para incluir, digita as atuais e a nova."""
    _respostas(monkeypatch, "")
    assert configurar._escolher_empresas(EMPRESAS, ["3", "1"]) == [EMPRESAS[0], EMPRESAS[2]]
    assert "Enter mantém as empresas atuais deste perfil (1,3)" in capsys.readouterr().out
    _respostas(monkeypatch, "1,2,3")
    assert configurar._escolher_empresas(EMPRESAS, ["1", "3"]) == EMPRESAS


def test_sem_perfil_anterior_enter_nao_vale(monkeypatch):
    _respostas(monkeypatch, "", "2")
    assert configurar._escolher_empresas(EMPRESAS) == [EMPRESAS[1]]


def test_empresas_anteriores_de_perfil_inexistente(tmp_path):
    assert configurar._empresas_anteriores(tmp_path / "config_x.json") == []


class _Conn:
    def __init__(self, linhas):
        self.linhas, self.sql, self.params = linhas, None, None

    def cursor(self):
        return self

    def execute(self, sql, params):
        self.sql, self.params = sql, params
        return self

    def fetchall(self):
        return self.linhas


def test_cnpjs_das_empresas_so_com_digitos():
    conn = _Conn([(1, "11.111.111/0001-11"), (2, None)])
    assert erp.cnpjs_das_empresas(conn, ["1", "2"]) == {"1": "11111111000111", "2": ""}
    assert conn.sql.count("?") == 2 and conn.params == ("1", "2")
    assert erp.cnpjs_das_empresas(conn, []) == {}
