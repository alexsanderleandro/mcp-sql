"""Terceira barreira de dados pessoais: mascaramento por conteúdo e conversão de tipos."""

import datetime as dt
import decimal
import uuid

from mcpsql.sanitizador import MASCARA, cnpj_valido, cpf_valido, mascarar_texto, sanitizar_valor

PADROES = frozenset({"*cpf*", "*email*", "*senha*"})


def test_cpf_valido_e_mascarado_com_ou_sem_pontuacao():
    """CPF válido é mascarado com ou sem pontuação."""
    assert cpf_valido("52998224725")
    assert mascarar_texto("529.982.247-25") == "529.***.***-25"
    assert mascarar_texto("52998224725") == "529.***.***-25"


def test_onze_digitos_sem_verificador_valido_sao_preservados():
    """Onze dígitos sem verificador de CPF válido (ou repetidos) não são mascarados."""
    assert not cpf_valido("12345678901")
    assert mascarar_texto("12345678901") == "12345678901"
    assert mascarar_texto("11111111111") == "11111111111"


def test_cnpj_numerico_e_alfanumerico():
    """CNPJ numérico e alfanumérico (novo formato) são validados e mascarados."""
    assert cnpj_valido("11222333000181") and cnpj_valido("12ABC34501DE35")
    assert mascarar_texto("11.222.333/0001-81") == "11.***.***/****-81"
    assert mascarar_texto("11222333000181") == "11.***.***/****-81"
    assert mascarar_texto("12.ABC.345/01DE-35") == "12.***.***/****-35"


def test_codigo_de_barras_e_codigo_de_produto_preservados():
    """GTIN-14, código de produto e chave de NF-e não são confundidos com CPF/CNPJ."""
    assert mascarar_texto("17891234567895") == "17891234567895"  # GTIN-14
    assert mascarar_texto("PROD12345678") == "PROD12345678"
    chave_nfe = "35260111222333000181550010000012341000012345"
    assert mascarar_texto(chave_nfe) == chave_nfe


def test_email_e_texto_misto():
    """E-mail é mascarado, inclusive no meio de texto com CPF."""
    assert mascarar_texto("joao.silva@empresa.com.br") == "j***@empresa.com.br"
    assert (mascarar_texto("Cliente 529.982.247-25 contato joao@x.com")
            == "Cliente 529.***.***-25 contato j***@x.com")


def test_erro_do_banco_nao_vaza_documento():
    """Mensagem de erro do SQL Server com documento sai mascarada."""
    erro = "Conversion failed when converting the varchar value '11222333000181' to data type int."
    assert "11222333000181" not in mascarar_texto(erro)


def test_conversao_de_tipos():
    """Tipos do SQL Server (Decimal, datas, UUID, binário) viram valores serializáveis em JSON."""
    assert sanitizar_valor(decimal.Decimal("10.50")) == 10.5
    assert sanitizar_valor(dt.date(2026, 12, 10)) == "2026-12-10"
    assert sanitizar_valor(dt.datetime(2026, 12, 10, 8, 30)) == "2026-12-10T08:30:00"
    u = uuid.uuid4()
    assert sanitizar_valor(u) == str(u)
    assert sanitizar_valor(b"\x00\x01") == "<binário>"
    assert sanitizar_valor(None) is None and sanitizar_valor(42) == 42


def test_recursivo_e_coluna_sensivel_por_nome():
    """Sanitização percorre dicionários e listas e mascara colunas sensíveis pelo nome."""
    dados = {"Nome": "Ana", "CPFCliente": "qualquer", "Obs": ["doc 52998224725", None], "Total": decimal.Decimal("1")}
    assert sanitizar_valor(dados, padroes=PADROES) == {
        "Nome": "Ana", "CPFCliente": MASCARA, "Obs": ["doc 529.***.***-25", None], "Total": 1.0,
    }
    assert sanitizar_valor("x", "SenhaUsuario", PADROES) == MASCARA


def test_mascarar_conteudo_desligado_mantem_mascara_por_nome():
    """Com o mascaramento por conteúdo desligado, a máscara por nome de coluna continua valendo."""
    assert sanitizar_valor("529.982.247-25", "Documento", PADROES, mascarar_conteudo=False) == "529.982.247-25"
    assert sanitizar_valor("529.982.247-25", "Cpf", PADROES, mascarar_conteudo=False) == MASCARA
