"""
Criptografia de segredos guardados na configuração local (DPAPI do Windows)
===========================================================================
Adaptado de CSAgente/common/cofre.py (só a parte DPAPI: o mcp-sql roda apenas em Windows).

O valor cifrado só pode ser lido NESTA máquina e pela MESMA conta do Windows que o gravou:
copiar o arquivo de configuração para outra máquina ou outro usuário não revela a senha.
Não há chave para guardar ou perder.

Também gera o "selo" da configuração: um resumo (SHA-256) dos campos cifrado com DPAPI. Alterar
a empresa, as regras ou o banco no arquivo à mão invalida o selo e o servidor recusa iniciar.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
from typing import Any, Mapping

PREFIXO_DPAPI = "dpapi:"
_ENTROPIA = b"CEOSoftware/mcp-sql/v1"


class SegredoIlegivel(Exception):
    """O segredo foi gravado em outra máquina/conta ou está corrompido."""


if sys.platform != "win32":  # pragma: no cover - o produto só roda em Windows
    def _dpapi(dados: bytes, cifrar: bool) -> bytes:
        """Indisponível fora do Windows."""
        raise SegredoIlegivel("O mcp-sql guarda senhas com DPAPI e só roda em Windows.")
else:
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        """Estrutura DATA_BLOB da API do Windows (tamanho + ponteiro)."""
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    _CRYPTPROTECT_UI_FORBIDDEN = 0x1

    def _entrada(dados: bytes):
        """Monta um DATA_BLOB com uma cópia dos bytes; devolve também o buffer, para mantê-lo vivo."""
        buf = ctypes.create_string_buffer(dados, len(dados))
        return _Blob(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _dpapi(dados: bytes, cifrar: bool) -> bytes:
        """Chama CryptProtectData/CryptUnprotectData (sem interface) e libera a memória alocada pelo Windows."""
        entrada, _b1 = _entrada(dados)
        entropia, _b2 = _entrada(_ENTROPIA)
        saida = _Blob()
        funcao = _crypt32.CryptProtectData if cifrar else _crypt32.CryptUnprotectData
        ok = funcao(ctypes.byref(entrada), None, ctypes.byref(entropia), None, None,
                    _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(saida))
        if not ok:
            raise SegredoIlegivel(
                "Não foi possível ler a configuração protegida: ela foi gravada em outra máquina ou por outra "
                "conta do Windows. Execute a configuração novamente (configurar.py) com este usuário."
            )
        try:
            return ctypes.string_at(saida.pbData, saida.cbData)
        finally:
            _kernel32.LocalFree(saida.pbData)


def cifrar(texto: str) -> str:
    """Cifra o segredo com DPAPI (prefixo dpapi:)."""
    return PREFIXO_DPAPI + base64.b64encode(_dpapi(texto.encode("utf-8"), cifrar=True)).decode("ascii")


def decifrar(valor: str) -> str:
    """Decifra um segredo gravado por `cifrar`; levanta SegredoIlegivel se não for possível."""
    if not isinstance(valor, str) or not valor.startswith(PREFIXO_DPAPI):
        raise SegredoIlegivel("Formato de segredo desconhecido.")
    try:
        bruto = base64.b64decode(valor[len(PREFIXO_DPAPI):], validate=True)
    except ValueError as e:
        raise SegredoIlegivel("Segredo corrompido.") from e
    return _dpapi(bruto, cifrar=False).decode("utf-8")


def _resumo(dados: Mapping[str, Any]) -> str:
    """SHA-256 da forma canônica (chaves ordenadas) dos dados, sem o campo 'selo'."""
    canonico = json.dumps({k: v for k, v in dados.items() if k != "selo"},
                          sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def selar(dados: Mapping[str, Any]) -> str:
    """Selo da configuração: resumo dos dados cifrado com DPAPI."""
    return cifrar(_resumo(dados))


def selo_confere(dados: Mapping[str, Any]) -> bool:
    """True se o selo existe, é legível por esta conta e corresponde aos dados atuais."""
    selo = dados.get("selo")
    if not selo:
        return False
    try:
        esperado = decifrar(selo)
    except SegredoIlegivel:
        return False
    return hmac.compare_digest(esperado, _resumo(dados))
