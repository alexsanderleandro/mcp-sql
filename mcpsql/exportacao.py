"""
Exportação do resultado completo de uma consulta para uma planilha do Excel (.xlsx)
===================================================================================

O consultar_sql devolve à IA no máximo `max_linhas` (500): uma lista de produtos com 32 mil linhas não cabe
na conversa, e trazê-la em partes gastaria o plano de IA do usuário e o limite diário. Quando o resultado
passa do limite, a IA explica isso ao usuário e oferece a exportação; com a confirmação dele, chama o
exportar_consulta, que grava TODAS as linhas numa planilha no computador do usuário.

  - As linhas não passam pela IA: não gastam tokens nem vão para o provedor (só uma amostra de 3 linhas).
  - Mesmas proteções do consultar_sql: validação, filtro de empresa, colunas sensíveis e CPF/CNPJ/e-mail
    mascarados (o mascaramento fica no servidor, que entrega aqui os valores já tratados).
  - Só o nome do arquivo vem da IA, e ele é limpo (sem pasta, sem caracteres especiais): a pasta é sempre
    Documentos\\CEOSoftware\\Exportacoes do usuário do Windows.
  - Texto é gravado sempre como texto: um valor do banco começando com '=' nunca vira fórmula.
  - Teto por arquivo: `max_linhas_exportacao` das regras seladas (padrão 100.000; 0 desliga a exportação).
  - Colunas de valor (decimal ou float no banco) saem com separador de milhar e casas decimais; códigos e outros
    inteiros ficam sem formatação, para um código 12345 não virar "12.345".
  - Aba "Sobre": o que a planilha contém, quando foi gerada, de onde vieram os dados e a consulta usada, para quem
    receber o arquivo saber o que está vendo.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional, Sequence, Tuple

LIMITE_EXCEL = 1_048_575          # linhas de dados numa planilha (fora o cabeçalho)
MAX_TEXTO_CELULA = 32_000         # o Excel aceita até 32.767 caracteres numa célula
MAX_NOME = 60
NUMERO_EXATO = 10 ** 15           # inteiros maiores perdem dígitos no Excel: vão como texto
FORMATO_VALOR = "#,##0.00##"      # 2 a 4 casas; o Excel mostra no padrão do Windows (1.234,56 no Brasil)
DECIMAL = "decimal"               # tipo de coluna que recebe FORMATO_VALOR
SUBPASTA = Path("CEOSoftware") / "Exportacoes"
_DOCUMENTOS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"  # FOLDERID_Documents


class PlanilhaExcedeu(Exception):
    """O resultado passou do teto de linhas da exportação (o arquivo parcial é apagado)."""


def pasta_documentos() -> Path:
    """Pasta Documentos do usuário do Windows (também quando redirecionada para a rede ou o OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            class _GUID(ctypes.Structure):
                """Estrutura GUID do Windows (ctypes), usada só para chamar SHGetKnownFolderPath."""
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                            ("Data4", ctypes.c_ubyte * 8)]

            u = uuid.UUID(_DOCUMENTOS)
            guid = _GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            caminho = ctypes.c_wchar_p()
            shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
            if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(caminho)) == 0:
                try:
                    return Path(caminho.value)
                finally:
                    ole32.CoTaskMemFree(caminho)
        except (OSError, AttributeError, ValueError):
            pass
    return Path(os.path.expanduser("~")) / "Documents"


def pasta_exportacoes() -> Path:
    """Documentos\\CEOSoftware\\Exportacoes do usuário."""
    return pasta_documentos() / SUBPASTA


def nome_seguro(nome: Any) -> str:
    """Nome de arquivo sem pasta, extensão nem caracteres especiais (letras com acento, números, espaço,
    '-' e '_'); vazio vira 'consulta'."""
    texto = Path(str(nome or "")).name  # descarta qualquer pasta que a IA tenha posto no nome
    texto = re.sub(r"\.xlsx?$", "", texto, flags=re.IGNORECASE)
    texto = re.sub(r"[^\w\- ]+", "_", texto, flags=re.UNICODE)
    texto = re.sub(r"[_ ]{2,}", "_", texto).strip(" _-.")
    return texto[:MAX_NOME].strip(" _-") or "consulta"


def caminho_novo(pasta: Path, nome: Any, agora: Optional[dt.datetime] = None) -> Path:
    """pasta/<nome>_AAAAMMDD_HHMMSS.xlsx, sem sobrescrever um arquivo que já existe."""
    carimbo = (agora or dt.datetime.now()).strftime("%Y%m%d_%H%M%S")
    base = f"{nome_seguro(nome)}_{carimbo}"
    caminho = pasta / f"{base}.xlsx"
    n = 2
    while caminho.exists():
        caminho = pasta / f"{base}_{n}.xlsx"
        n += 1
    return caminho


def _largura(valor: Any) -> int:
    """Largura aproximada da coluna para o valor."""
    if isinstance(valor, dt.datetime):
        return 17
    if isinstance(valor, dt.date):
        return 11
    return min(len(str(valor)) if valor is not None else 0, 60)


def tipo_coluna(tipo_banco: Any) -> Optional[str]:
    """DECIMAL para colunas decimal/numeric/money/float (type_code do cursor.description do pyodbc); None para o
    resto (inteiros, textos, datas)."""
    import decimal
    return DECIMAL if tipo_banco in (decimal.Decimal, float) else None


def gravar_planilha(caminho: Path, colunas: Sequence[str], lotes: Iterable[Sequence[Sequence[Any]]],
                    limite: int, tipos: Optional[Sequence[Optional[str]]] = None,
                    sobre: Optional[Callable[[int], Sequence[Tuple[str, str]]]] = None) -> int:
    """Grava cabeçalho e linhas (já mascaradas) em `caminho` e devolve o total de linhas.

    `tipos`: um por coluna (DECIMAL recebe o formato de valor). `sobre`: recebe o total de linhas e devolve as linhas
    (rótulo, valor) da aba "Sobre", gravada depois da aba dos dados.

    `lotes` traz as linhas em blocos (fetchmany), para não carregar o resultado inteiro na memória. Passou de
    `limite` linhas: apaga o arquivo e levanta PlanilhaExcedeu. Grava num nome temporário e só renomeia no fim,
    para nunca deixar uma planilha pela metade com o nome final.
    """
    import xlsxwriter

    limite = min(limite, LIMITE_EXCEL)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.stem + ".parcial.xlsx")
    livro = xlsxwriter.Workbook(str(temporario), {
        "constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
        "strings_to_numbers": False})
    total = 0
    try:
        folha = livro.add_worksheet("Consulta")
        negrito = livro.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1})
        fmt_data = livro.add_format({"num_format": "dd/mm/yyyy"})
        fmt_data_hora = livro.add_format({"num_format": "dd/mm/yyyy hh:mm:ss"})
        fmt_valor = livro.add_format({"num_format": FORMATO_VALOR})
        formatos = [fmt_valor if tipos and i < len(tipos) and tipos[i] == DECIMAL else None
                    for i in range(len(colunas))]
        larguras: List[int] = [len(str(c)) for c in colunas]
        primeiro = True
        for lote in lotes:
            if primeiro:  # larguras pelo cabeçalho e pelo primeiro bloco (antes de gravar as linhas)
                for linha in lote[:200]:
                    for i, v in enumerate(linha):
                        larguras[i] = max(larguras[i], _largura(v))
                for i, w in enumerate(larguras):
                    folha.set_column(i, i, min(max(w, 6), 60) + 2)
                folha.write_row(0, 0, [str(c) for c in colunas], negrito)
                folha.freeze_panes(1, 0)
                primeiro = False
            for linha in lote:
                total += 1
                if total > limite:
                    raise PlanilhaExcedeu(limite)
                for i, v in enumerate(linha):
                    _gravar_celula(folha, total, i, v, fmt_data, fmt_data_hora, formatos[i] if i < len(formatos) else None)
        if primeiro:  # nenhuma linha: só o cabeçalho
            folha.write_row(0, 0, [str(c) for c in colunas], negrito)
        if colunas:
            folha.autofilter(0, 0, max(total, 1), len(colunas) - 1)
        if sobre is not None:
            _gravar_sobre(livro, sobre(total))
        livro.close()
    except BaseException:
        try:
            livro.close()
        except Exception:
            pass
        temporario.unlink(missing_ok=True)
        raise
    os.replace(temporario, caminho)
    return total


def _gravar_sobre(livro: Any, linhas: Sequence[Tuple[str, str]]) -> None:
    """Aba "Sobre": rótulo em negrito e valor como texto (nunca fórmula), com quebra de linha."""
    folha = livro.add_worksheet("Sobre")
    rotulo = livro.add_format({"bold": True, "valign": "top"})
    valor = livro.add_format({"text_wrap": True, "valign": "top"})
    folha.set_column(0, 0, 22)
    folha.set_column(1, 1, 100)
    for i, (r, v) in enumerate(linhas):
        folha.write_string(i, 0, str(r), rotulo)
        folha.write_string(i, 1, str(v)[:MAX_TEXTO_CELULA], valor)


def _gravar_celula(folha: Any, linha: int, coluna: int, v: Any, fmt_data: Any, fmt_data_hora: Any,
                   fmt_numero: Any = None) -> None:
    """Grava pelo tipo: número como número, data como data, todo o resto como texto (nunca fórmula)."""
    if v is None:
        return
    if isinstance(v, bool):
        folha.write_boolean(linha, coluna, v)
    elif isinstance(v, int) and abs(v) < NUMERO_EXATO:
        folha.write_number(linha, coluna, v, fmt_numero)
    elif isinstance(v, float) and v == v and v not in (float("inf"), float("-inf")):
        folha.write_number(linha, coluna, v, fmt_numero)
    elif isinstance(v, dt.datetime):
        folha.write_datetime(linha, coluna, v.replace(tzinfo=None), fmt_data_hora)
    elif isinstance(v, dt.date):
        folha.write_datetime(linha, coluna, dt.datetime(v.year, v.month, v.day), fmt_data)
    else:
        folha.write_string(linha, coluna, str(v)[:MAX_TEXTO_CELULA])
