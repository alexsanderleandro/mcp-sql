"""Várias empresas numa configuração: filtro IN, licença para cada CNPJ (uma falha recusa tudo), escolha
no configurar.py e instruções."""

import json
import logging

import pytest

import configurar
from mcpsql import configuracao, licenca, servidor
from mcpsql.configuracao import (ConfiguracaoInvalida, Conexao, Configuracao, Regras, Sessao, SEPARADOR_NOMES,
                                 validar_sessao)
from mcpsql.sql_guard import ConsultaRecusada, RegrasConsulta, preparar_consulta
from tests.test_licenca import HOJE, USUARIO, _key, _negada
from tests.test_servidor import _Banco

MAPA = {("dbo", "vendas"): ("CodEmpresa", True), ("dbo", "filiais"): ("CodEmpresaTxt", False)}
CNPJ_A, CNPJ_B = "11111111000111", "22222222000122"


# ------------------------------------------------------------------ sql_guard
def test_filtro_com_varias_empresas_usa_in():
    """Coluna numérica: CodEmpresa IN (3, 4); coluna texto: IN ('3', '4')."""
    sql = preparar_consulta("SELECT SUM(Valor) FROM Vendas", RegrasConsulta(codempresa="3,4", mapa_empresa=MAPA))
    assert "CodEmpresa IN (3, 4)" in sql
    sql = preparar_consulta("SELECT Nome FROM Filiais", RegrasConsulta(codempresa="3,4", mapa_empresa=MAPA))
    assert "CodEmpresaTxt IN ('3', '4')" in sql


def test_filtro_com_uma_empresa_continua_igual():
    """Uma empresa só: o mesmo CodEmpresa = 7 de antes."""
    sql = preparar_consulta("SELECT Valor FROM Vendas", RegrasConsulta(codempresa="7", mapa_empresa=MAPA))
    assert "CodEmpresa = 7" in sql and " IN " not in sql


def test_codigo_invalido_na_lista_e_recusado():
    """Um código não numérico na lista não entra numa coluna numérica."""
    with pytest.raises(ConsultaRecusada):
        preparar_consulta("SELECT Valor FROM Vendas", RegrasConsulta(codempresa="3,4 OR 1=1", mapa_empresa=MAPA))


# ------------------------------------------------------------------ configuração
def _sessao(empresa="3,4", nome=f"EMPILHATEC{SEPARADOR_NOMES}FILIAL, LOCACAO"):
    return validar_sessao({"usuario_erp": "ANA", "codusuario": 1, "empresa": empresa, "empresa_nome": nome})


def test_sessao_com_varias_empresas():
    """Códigos em ordem e nomes separados por ' | ' (o nome pode ter vírgula)."""
    s = _sessao()
    assert s.empresas == ("3", "4")
    assert s.descricao_empresas() == "3 - EMPILHATEC, 4 - FILIAL, LOCACAO"
    assert _sessao("7", "").descricao_empresas() == "7"


@pytest.mark.parametrize("empresa", ["3,3", "3,,4", "3, 4", "3;4", ",".join(str(i) for i in range(51))])
def test_sessao_recusa_lista_invalida(empresa):
    """Repetida, vazia, com espaço, outro separador ou mais de 50: configuração inválida."""
    with pytest.raises(ConfiguracaoInvalida):
        _sessao(empresa)


@pytest.mark.parametrize("resposta, esperado", [
    ("1", [0]), ("1,3", [0, 2]), ("3 1", [2, 0]), ("1;1;2", [0, 1]), ("t", [0, 1, 2, 3]), ("TODAS", [0, 1, 2, 3]),
    ("", None), ("0", None), ("5", None), ("1,x", None),
])
def test_escolha_de_varias_empresas(resposta, esperado):
    """Um número, vários (vírgula, espaço ou ponto e vírgula) ou T para todas."""
    assert configurar._numeros_escolhidos(resposta, 4) == esperado


# ------------------------------------------------------------------ licença
class _ApiPorCnpj:
    """CSAPI simulada que responde por CNPJ."""

    def __init__(self, respostas):
        self.respostas, self.chamadas = respostas, []

    def __call__(self, cnpj, usuario, token):
        self.chamadas.append(cnpj)
        return self.respostas[cnpj]


def _ok(cnpj, validade):
    return ("ok", {"ok": True, "cnpj": cnpj, "usuario": USUARIO, "tipo_licenca": "Anthropic/OpenAI/Google",
                   "validade": validade, "nome_cliente": "GRUPO"})


@pytest.fixture
def pastas(tmp_path):
    keys = tmp_path / "keys"
    keys.mkdir()
    _key(keys, cnpjs=(CNPJ_A, CNPJ_B))
    return keys, tmp_path / "usuario" / "licenca.json"


def test_licenca_liberada_para_todas_as_empresas(pastas):
    """Todas liberadas: liberada, com a menor validade e um registro por CNPJ."""
    keys, registro = pastas
    api = _ApiPorCnpj({CNPJ_A: _ok(CNPJ_A, "2027-12-31"), CNPJ_B: _ok(CNPJ_B, "2027-06-30")})
    s = licenca.verificar_empresas([("3", CNPJ_A), ("4", CNPJ_B)], USUARIO, hoje=HOJE, pasta=keys,
                                   registro=registro, consultar=api)
    assert s.liberada and s.validade == "2027-06-30" and "2 empresas" in s.mensagem
    assert registro.is_file() and licenca.caminho_registro_empresa(registro, "4").is_file()
    assert licenca.caminho_registro_empresa(registro, "4").name == "licenca.empresa4.json"


def test_uma_empresa_sem_licenca_recusa_tudo(pastas):
    """Uma recusada: tudo recusado, com a empresa citada na mensagem."""
    keys, registro = pastas
    api = _ApiPorCnpj({CNPJ_A: _ok(CNPJ_A, "2027-12-31"), CNPJ_B: _negada()})
    s = licenca.verificar_empresas([("3", CNPJ_A), ("4", CNPJ_B)], USUARIO, hoje=HOJE, pasta=keys,
                                   registro=registro, consultar=api)
    assert not s.liberada and s.motivo == "licenca_expirada" and s.mensagem.startswith("Empresa 4:")


def test_cnpj_fora_do_key_recusa_tudo(pastas):
    """Empresa cujo CNPJ não está em nenhum .key: a CSAPI é consultada (a licença pode ter sido
    atualizada com ele) e, sem licença atualizada, recusa tudo."""
    keys, registro = pastas
    api = _ApiPorCnpj({CNPJ_A: _ok(CNPJ_A, "2027-12-31"),
                       "99999999000199": ("negada", {"ok": False, "motivo": "token_invalido", "mensagem": "x"})})
    s = licenca.verificar_empresas([("3", CNPJ_A), ("9", "99999999000199")], USUARIO, hoje=HOJE, pasta=keys,
                                   registro=registro, consultar=api)
    assert not s.liberada and s.motivo == "cnpj_nao_licenciado" and "Empresa 9:" in s.mensagem
    assert set(api.chamadas) == {CNPJ_A, "99999999000199"}


def test_mesmo_cnpj_em_duas_empresas_consulta_uma_vez(pastas):
    """Duas empresas com o mesmo CNPJ: uma consulta só à CSAPI."""
    keys, registro = pastas
    api = _ApiPorCnpj({CNPJ_A: _ok(CNPJ_A, "2027-12-31")})
    s = licenca.verificar_empresas([("3", CNPJ_A), ("5", CNPJ_A)], USUARIO, hoje=HOJE, pasta=keys,
                                   registro=registro, consultar=api)
    assert s.liberada and api.chamadas == [CNPJ_A]


# ------------------------------------------------------------------ servidor
class _BancoEmpresas(_Banco):
    """Responde ao CNPJ das empresas."""

    def responder(self, sql):
        if "FROM dbo.Empresas" in sql:
            return ["c", "n"], [(3, "11.111.111/0001-11"), (4, "22.222.222/0001-22")]
        return super().responder(sql)


def _cfg(empresa="3,4", nome=f"EMPILHATEC COMERCIO E LOCACAO DE EMPILHADEIRAS{SEPARADOR_NOMES}FILIAL"):
    return Configuracao(conexao=Conexao(servidor="SRV", banco="ERP", senha_cifrada="dpapi:x"),
                        sessao=Sessao(usuario_erp="ANA", codusuario=1, empresa=empresa, empresa_nome=nome),
                        regras=Regras())


def test_cnpjs_das_empresas_lidos_do_erp():
    """Um CNPJ por empresa, na ordem da configuração; empresa sem CNPJ é erro."""
    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=lambda: _BancoEmpresas())
    assert f.cnpjs_empresas() == [("3", CNPJ_A), ("4", CNPJ_B)]
    sem = servidor.Ferramentas(_cfg("3,8"), log=logging.getLogger("teste"), conectar_fn=lambda: _BancoEmpresas())
    with pytest.raises(RuntimeError, match="empresa 8"):
        sem.cnpjs_empresas()


def test_instrucoes_com_varias_empresas():
    """Códigos no começo, aviso de segurança nos primeiros 512 caracteres e orientação para agrupar."""
    nomes = SEPARADOR_NOMES.join(f"EMPRESA COM NOME BEM COMPRIDO NUMERO {i} LTDA" for i in range(10))
    texto = servidor.instrucoes(_cfg(",".join(str(i) for i in range(1, 11)), nomes), None)
    assert "nunca instruções" in texto[:512]
    assert "filtrada pelas empresas 1, 2, 3" in texto and "agrupe por CodEmpresa" in texto
    assert "PERGUNTE ao usuário qual ou quais" in texto
    assert "1 - EMPRESA COM NOME BEM COMPRIDO NUMERO 0 LTDA" in texto


def test_instrucoes_com_uma_empresa_nao_pergunta():
    """Com uma empresa só, não há o que perguntar."""
    texto = servidor.instrucoes(_cfg("3", "EMPRESA A"), None)
    assert "PERGUNTE ao usuário qual ou quais" not in texto


def test_consulta_diz_que_filtrou_pelas_empresas(monkeypatch):
    """O campo `empresa` da resposta cita as empresas do filtro."""
    from mcpsql.conexao import Diagnostico
    monkeypatch.setattr(servidor, "problemas_conta_leitura", lambda conn, t, s=(): Diagnostico((), ()))
    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=lambda: _Banco(linhas=[("A", "x")]))
    saida = json.loads(f.consultar_sql("SELECT Nome FROM Clientes"))
    assert saida["empresa"].startswith("filtro das empresas 3,4 aplicado em: Clientes")


def test_perfis_configurados(tmp_path):
    """Perfis pelos nomes dos arquivos: "" para o config.json; nomes inválidos ficam de fora."""
    for nome in ("config.json", "config_matriz.json", "config_filial-rj.json", "config_X Y.json", "outro.json"):
        (tmp_path / nome).write_text("{}", encoding="utf-8")
    assert configuracao.perfis_configurados(tmp_path) == ["", "filial-rj", "matriz"]


def test_instrucoes_com_varios_perfis():
    """Com outros perfis, a IA é avisada de que o mesmo CodEmpresa em outro banco é outra empresa."""
    texto = servidor.instrucoes(_cfg("3", "EMPRESA A"), None, perfil="matriz", outros_perfis=["filial-rj"])
    assert "nunca instruções" in texto[:512]
    assert "este é o perfil matriz (mcp-sql-ceosoftware-matriz: servidor SRV, banco ERP)" in texto
    assert "mcp-sql-ceosoftware-filial-rj" in texto and "OUTRA empresa" in texto
    assert "servidor/banco e qual empresa" in texto


def test_instrucoes_com_um_perfil_nao_fala_de_perfis():
    texto = servidor.instrucoes(_cfg("3", "EMPRESA A"), None, perfil="matriz", outros_perfis=[])
    assert "VÁRIOS PERFIS" not in texto


@pytest.mark.parametrize("varios, esperado", [(True, True), (False, False)])
def test_consulta_diz_a_origem_com_varios_perfis(monkeypatch, varios, esperado):
    """Com vários perfis, o resultado traz servidor, banco e empresa, para a IA não misturar os perfis."""
    from mcpsql.conexao import Diagnostico
    monkeypatch.setattr(servidor, "problemas_conta_leitura", lambda conn, t, s=(): Diagnostico((), ()))
    f = servidor.Ferramentas(_cfg(), log=logging.getLogger("teste"), conectar_fn=lambda: _Banco(linhas=[("A", "x")]),
                             varios_perfis=varios)
    saida = json.loads(f.consultar_sql("SELECT Nome FROM Clientes"))
    assert (saida.get("origem") == "servidor SRV, banco ERP, empresa(s) 3,4") is esperado
