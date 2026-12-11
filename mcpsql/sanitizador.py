"""
Sanitização dos dados que saem do banco antes de chegarem à IA
===============================================================
Cópia de CSAgente/common/sanitizador.py: qualquer correção de segurança deve ser feita nos dois projetos.

Terceira barreira de dados pessoais (as duas primeiras são pelo NOME da coluna, em
`common/sql_guard.py` e no servidor MCP). Esta olha o CONTEÚDO: CPF, CNPJ e e-mail que
estejam em colunas com qualquer nome (Documento, Observacao, Contato...) ou em mensagens
de erro do SQL Server.

Para não estragar códigos legítimos guardados como texto (GTIN/DUN-14, códigos de produto,
números de documento fiscal), sequências só de dígitos são mascaradas apenas quando os
dígitos verificadores de CPF/CNPJ conferem. Formatos pontuados são sempre mascarados.

Também converte os tipos do SQL Server para valores serializáveis em JSON.
"""

from __future__ import annotations

import datetime as dt
import decimal
import re
import uuid
from typing import Any, Iterable

from mcpsql.sql_guard import coluna_sensivel

MASCARA = "*** protegido ***"

# CNPJ: numérico ou alfanumérico (novo formato da Receita), 12 posições + 2 dígitos verificadores.
REGEX_CNPJ = re.compile(r"\b([0-9A-Z]{2})(\.?)([0-9A-Z]{3})\.?([0-9A-Z]{3})(/?)([0-9A-Z]{4})(-?)(\d{2})\b")
REGEX_CPF = re.compile(r"\b(\d{3})(\.?)(\d{3})\.?(\d{3})(-?)(\d{2})\b")
REGEX_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def cpf_valido(digitos: str) -> bool:
    """True se os 11 dígitos formam um CPF com dígitos verificadores válidos (sequências repetidas são
    inválidas).
    """
    if len(digitos) != 11 or not digitos.isdigit() or len(set(digitos)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(d) * peso for d, peso in zip(digitos[:tamanho], range(tamanho + 1, 1, -1)))
        if (soma * 10 % 11) % 10 != int(digitos[tamanho]):
            return False
    return True


def cnpj_valido(cnpj: str) -> bool:
    """Valida CNPJ numérico ou alfanumérico (letras valem código ASCII − 48)."""
    cnpj = cnpj.upper()
    if len(cnpj) != 14 or not cnpj[12:].isdigit() or not re.fullmatch(r"[0-9A-Z]{12}", cnpj[:12]):
        return False
    if len(set(cnpj)) == 1:
        return False
    valores = [ord(c) - 48 for c in cnpj]
    for tamanho in (12, 13):
        pesos = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2] if tamanho == 12 else [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        resto = sum(v * p for v, p in zip(valores[:tamanho], pesos)) % 11
        if (0 if resto < 2 else 11 - resto) != valores[tamanho]:
            return False
    return True


def _trocar_cnpj(m: re.Match) -> str:
    """Substituição da regex de CNPJ: mascara se formatado ou se o verificador confere; senão mantém o texto.
    """
    bruto = re.sub(r"[./-]", "", m.group(0))
    if bruto.isdigit():
        formatado = bool(m.group(2) or m.group(5) or m.group(7))
    else:  # alfanumérico: só com a máscara completa, para não pegar códigos de produto
        formatado = bool(m.group(2) and m.group(5) and m.group(7))
    if formatado or cnpj_valido(bruto):
        return f"{m.group(1)}.***.***/****-{m.group(8)}"
    return m.group(0)


def _trocar_cpf(m: re.Match) -> str:
    """Substituição da regex de CPF: mascara se formatado ou se o verificador confere; senão mantém o texto.
    """
    bruto = re.sub(r"[.-]", "", m.group(0))
    formatado = bool(m.group(2) or m.group(5))
    if formatado or cpf_valido(bruto):
        return f"{m.group(1)}.***.***-{m.group(6)}"
    return m.group(0)


def mascarar_texto(texto: str) -> str:
    """Mascara CNPJ, CPF e e-mail (nessa ordem, para o CNPJ não ser lido como CPF)."""
    if not texto:
        return texto
    texto = REGEX_CNPJ.sub(_trocar_cnpj, texto)
    texto = REGEX_CPF.sub(_trocar_cpf, texto)
    return REGEX_EMAIL.sub(r"\1***@\2", texto)


def sanitizar_valor(valor: Any, nome_coluna: str = "", padroes: Iterable[str] = (),
                    mascarar_conteudo: bool = True) -> Any:
    """Converte tipos do SQL Server para JSON e mascara dados pessoais, recursivamente."""
    if nome_coluna and padroes and coluna_sensivel(nome_coluna, padroes):
        return MASCARA
    if valor is None:
        return None
    if isinstance(valor, str):
        return mascarar_texto(valor) if mascarar_conteudo else valor
    if isinstance(valor, decimal.Decimal):
        return float(valor)
    if isinstance(valor, (dt.datetime, dt.date, dt.time)):
        return valor.isoformat()
    if isinstance(valor, uuid.UUID):
        return str(valor)
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return "<binário>"
    if isinstance(valor, dict):
        return {k: sanitizar_valor(v, str(k), padroes, mascarar_conteudo) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [sanitizar_valor(v, nome_coluna, padroes, mascarar_conteudo) for v in valor]
    return valor
