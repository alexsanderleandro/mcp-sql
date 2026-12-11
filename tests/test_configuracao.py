"""Configuração local: selo DPAPI, validação dos campos e escape da connection string."""

import json
import sys

import pytest

from mcpsql import cofre, configuracao
from mcpsql.conexao import ler_cslogin, montar_conn_str, valor_odbc
from mcpsql.configuracao import Conexao, Configuracao, ConfiguracaoInvalida, Regras, Sessao

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI só existe no Windows")


def _cfg(**sessao):
    """Configuração válida de exemplo, com senha cifrada contendo caracteres especiais."""
    return Configuracao(
        conexao=Conexao(servidor=r"SRV\INST", banco="ERP", usuario="csagente_leitura",
                        senha_cifrada=cofre.cifrar("s3nh@;}x")),
        sessao=Sessao(usuario_erp="ANA", codusuario=7, empresa=sessao.get("empresa", "1"), empresa_nome="Matriz"),
        regras=Regras(),
    )


def test_cofre_ida_e_volta():
    """Cifrar e decifrar devolvem o texto original; valor corrompido ou sem prefixo é recusado."""
    assert cofre.decifrar(cofre.cifrar("çãé 123")) == "çãé 123"
    with pytest.raises(cofre.SegredoIlegivel):
        cofre.decifrar("dpapi:AAAA")
    with pytest.raises(cofre.SegredoIlegivel):
        cofre.decifrar("texto-puro")


def test_grava_e_carrega(tmp_path):
    """Configuração gravada é carregada igual e a senha nunca fica em texto puro no arquivo."""
    p = configuracao.gravar(_cfg(), tmp_path / "config.json")
    cfg = configuracao.carregar(p)
    assert cfg.sessao.empresa == "1" and cfg.senha_leitura() == "s3nh@;}x"
    assert "s3nh" not in p.read_text(encoding="utf-8")  # senha nunca em texto puro


@pytest.mark.parametrize("alterar", [
    lambda d: d["sessao"].__setitem__("empresa", "2"),
    lambda d: d["regras"].__setitem__("mascarar_conteudo", False),
    lambda d: d["regras"].__setitem__("tabelas_bloqueadas", []),
    lambda d: d["regras"].__setitem__("colunas_sensiveis", []),
    lambda d: d["conexao"].__setitem__("banco", "OUTRA"),
    lambda d: d.__setitem__("extra", 1),
    lambda d: d.pop("selo"),
])
def test_edicao_manual_invalida_o_selo(tmp_path, alterar):
    """Qualquer alteração manual (empresa, regras, banco, chave extra, selo removido) invalida o selo."""
    p = configuracao.gravar(_cfg(), tmp_path / "config.json")
    dados = json.loads(p.read_text(encoding="utf-8"))
    alterar(dados)
    p.write_text(json.dumps(dados), encoding="utf-8")
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.carregar(p)


def test_configuracao_ausente(tmp_path):
    """Sem arquivo, a mensagem orienta a rodar o configurar.py."""
    with pytest.raises(ConfiguracaoInvalida, match="configurar.py"):
        configuracao.carregar(tmp_path / "nao-existe.json")


@pytest.mark.parametrize("campo,valor", [
    ("servidor", "SRV;Trusted_Connection=yes"),
    ("servidor", "SRV}"),
    ("banco", "ERP;UID=sa"),
    ("usuario", "x;PWD=y"),
    ("driver", "Driver}"),
    ("encrypt", "talvez"),
])
def test_conexao_com_caracteres_de_injecao_e_recusada(campo, valor):
    """Servidor, banco, usuário ou driver com ';' ou '}' são recusados (injeção na connection string)."""
    d = {"servidor": "SRV", "banco": "ERP", "usuario": "u", "senha_cifrada": "x", campo: valor}
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.validar_conexao(d)


def test_servidores_validos():
    """Formatos legítimos de servidor são aceitos: nome, instância, IP com porta, '.' e '(local)'."""
    for s in ("SRV", r"SRV\INST", "192.168.0.10,1433", ".", "(local)", r"CEOSOFT-SERV2\ADM"):
        assert configuracao.validar_conexao({"servidor": s, "banco": "ERP", "usuario": "u", "senha_cifrada": "x"})


def test_regras_invalidas():
    """Modo de empresa desconhecido, limite fora da faixa e nome de coluna com ';' são recusados."""
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.validar_regras({"modo_empresa": "livre"})
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.validar_regras({"max_linhas": 0})
    with pytest.raises(ConfiguracaoInvalida):
        configuracao.validar_regras({"colunas_empresa": ["Cod;Empresa"]})


def test_senha_com_caracteres_especiais_fica_escapada():
    """Senha com ';' e '}' fica entre chaves e não acrescenta atributos à connection string."""
    assert valor_odbc("a;b}c") == "{a;b}}c}"
    cs = montar_conn_str(Conexao(servidor="SRV", banco="ERP"), "u", "x;Trusted_Connection=yes}")
    assert "PWD={x;Trusted_Connection=yes}}};" in cs
    assert "ApplicationIntent=ReadOnly" in cs
    assert "Trusted_Connection=yes;" not in cs.replace("PWD={x;Trusted_Connection=yes}}};", "")


def test_ler_cslogin(tmp_path):
    """CSLogin.xml: lê bases SQL Server, remove repetidas, ignora outros tipos e nomes inválidos."""
    xml = tmp_path / "CSLogin.xml"
    xml.write_text(
        '<?xml version="1.0"?><BancosLogin>'
        '<Configuracao LoginID="1"><TipoBanco>SQLSERVER</TipoBanco><NomeServidor>SRV\\A</NomeServidor>'
        '<NomeBanco>ERP</NomeBanco></Configuracao>'
        '<Configuracao LoginID="2"><TipoBanco>SQLSERVER</TipoBanco><NomeServidor>srv\\a</NomeServidor>'
        '<NomeBanco>erp</NomeBanco></Configuracao>'
        '<Configuracao LoginID="3"><TipoBanco>ACCESS</TipoBanco><NomeServidor>X</NomeServidor>'
        '<NomeBanco>Y</NomeBanco></Configuracao>'
        '<Configuracao LoginID="4"><TipoBanco>MSDE</TipoBanco><NomeServidor>SRV;UID=sa</NomeServidor>'
        '<NomeBanco>Z</NomeBanco></Configuracao>'
        '</BancosLogin>', encoding="utf-8")
    assert ler_cslogin(xml) == [("SRV\\A", "ERP")]
    assert ler_cslogin(tmp_path / "nao-existe.xml") == []
