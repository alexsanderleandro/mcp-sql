"""
Licença do mcp-sql: validação online pela CSAPI
================================================
O servidor MCP só oferece as ferramentas de consulta com uma licença do CSAgente do tipo
"Anthropic/OpenAI/Google", gerada pelo CSLicenca. Ela vale para qualquer provedor (Claude, Codex,
Antigravity).

  Arquivo     C:\\CEOSoftware\\mcp-ceosoftware\\*.key (JSON do CSLicenca com o campo `token`).
  Validação   POST /csagente/validar-licenca na CSAPI, sem o API_TOKEN: o token da licença é a credencial.
              A CSAPI confere no banco se a licença do CNPJ da empresa configurada existe, se o token é o
              atual, se está ativa, se está na validade e se o usuário do ERP está na lista.
  Quando      ao iniciar o servidor (cada vez que o aplicativo de IA abre) e de novo quando o dia vira.
              Falha que pode passar sozinha (CSAPI ou banco do ERP sem responder) é verificada de novo na
              próxima chamada depois de 1 minuto, sem esperar o dia virar nem reabrir o aplicativo.
  Vencimento  a partir de 15 dias antes da validade, a resposta da ferramenta traz o aviso para a IA repassar
              (uma vez por dia e por licença, para cada usuário do Windows: aviso_vencimento.json).
  Versão      a requisição leva a versão do programa (programa_versao), que a CSAPI registra no painel de
              acessos do CSLicenca (última versão e último uso de cada usuário).
  Sem conexão vale a última validação bem-sucedida, se foi NO MESMO DIA e a validade não venceu
              (registro em %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\licenca.json, ou licenca_<perfil>.json,
              selado com DPAPI).
  Atualização cada gravação no CSLicenca gera um token novo. Quando o .key ainda tem um token anterior da
              mesma licença, a CSAPI valida a licença atual e devolve o token novo (`licenca_atualizada`):
              o .key é regravado aqui, sem ninguém copiar o arquivo. Os usuários podem alterar o conteúdo
              dos .key da pasta comum (instalar.ps1), mas não criar nem apagar arquivos nela. Antes de
              regravar, uma cópia do .key vai para %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\licencas_anteriores
              (as 10 últimas de cada arquivo), e um token que já está em outro .key da pasta não é gravado.

Por que online: o token é assinado com HMAC e a MASTER_KEY do CSLicenca. Quem tem a chave para conferir a
assinatura também consegue gerar licenças, então ela não pode ficar na máquina do cliente.

Limite honesto: o mcp-sql é código Python na máquina do usuário. A verificação impede o uso sem licença
por quem usa o aplicativo normalmente; quem altera o código-fonte consegue retirá-la.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from mcpsql import cofre, perguntas
from mcpsql.configuracao import pasta_padrao, sufixo_perfil

URL_API = "https://cscollectapi.onrender.com/csagente/validar-licenca"
PASTA_LICENCA = Path(r"C:\CEOSoftware\mcp-ceosoftware")
APLICATIVO = "CSAgente"
TIPO_LICENCA = "Anthropic/OpenAI/Google"
RE_SEGMENTO = re.compile(r"[a-z0-9_]{1,40}")  # chave de segmento (SEGMENTOS_CSAGENTE no CSLicenca)
MAX_SEGMENTOS = 5  # o CSLicenca deixa marcar 3; folga para não perder segmentos se ele aumentar
TIMEOUT_API = 75  # a CSAPI no Render pode levar perto de 1 minuto para responder quando está parada
MAX_ARQUIVO = 64 * 1024
_log = logging.getLogger(__name__)
PASTA_COPIAS = "licencas_anteriores"  # dentro da pasta do registro, uma por usuário do Windows
MAX_COPIAS = 10                       # cópias guardadas de cada .key
MAX_RESPOSTA = 512 * 1024  # a resposta pode trazer a lista de perguntas prontas (até 256 KB)
VERSAO_REGISTRO = 1
SEM_VALIDADE = date(9999, 12, 31)
DIAS_AVISO_VENCIMENTO = 15            # a partir de quantos dias antes do vencimento o usuário é avisado
ARQUIVO_AVISO_VENCIMENTO = "aviso_vencimento.json"  # na pasta do registro: licenças já avisadas hoje
# Falhas que podem passar sozinhas (CSAPI ou banco do ERP sem responder): verificadas de novo depois deste tempo,
# sem esperar a virada do dia. As recusas da CSAPI (licença vencida, desativada...) continuam valendo o dia todo.
MOTIVOS_TRANSITORIOS = {"sem_conexao", "erro"}
RETENTAR_FALHA = 60.0

# Respostas da CSAPI que negam a licença. As demais falhas (rede, timeout, HTTP 5xx...) são "sem conexão".
MOTIVOS_NEGADA = {"parametro_invalido", "licenca_nao_encontrada", "token_invalido", "licenca_desativada",
                  "licenca_expirada", "usuario_nao_autorizado"}
ORIENTACAO = {
    "token_invalido": " Peça a licença atualizada e copie o arquivo .key para C:\\CEOSoftware\\mcp-ceosoftware.",
    "licenca_nao_encontrada": " Peça a licença à CEOSoftware.",
    "licenca_desativada": " Fale com a CEOSoftware.",
    "licenca_expirada": " Peça a renovação à CEOSoftware.",
    "usuario_nao_autorizado": " Peça à CEOSoftware para incluir o usuário na licença.",
}


@dataclass(frozen=True)
class ArquivoLicenca:
    """Licença lida de um .key. Os dados do payload NÃO são confiáveis (a assinatura só é conferida na
    CSAPI): servem para escolher o arquivo e para a validade na tolerância sem conexão."""
    caminho: Path
    token: str
    cnpjs: Tuple[str, ...]
    validade: date  # SEM_VALIDADE quando a licença não vence
    segmentos: Tuple[str, ...] = ()  # ramo de atividade do cliente (chaves do CSLicenca): escolhe as perguntas prontas


@dataclass(frozen=True)
class Situacao:
    """Resultado de uma verificação da licença."""
    liberada: bool
    motivo: str      # ok, sem_conexao_mesmo_dia, sem_arquivo, cnpj_nao_licenciado, sem_conexao, motivos da CSAPI
    mensagem: str    # texto para o usuário
    dia: date        # dia em que foi verificada (a licença é verificada de novo quando o dia vira)
    validade: Optional[str] = None
    arquivo: str = ""
    nome_cliente: str = ""
    perguntas: str = ""  # o que aconteceu com a lista de perguntas prontas mandada pela CSAPI ("" = nada)
    segmentos: Tuple[str, ...] = ()  # segmentos da licença liberada (vazio = só as perguntas gerais)

    def dias_para_vencer(self, hoje: Optional[date] = None) -> Optional[int]:
        """Dias até a validade (0 = vence hoje, último dia de uso); None sem validade ou sem licença liberada."""
        validade = _data(self.validade) if self.liberada and self.validade else None
        if validade is None or validade == SEM_VALIDADE:
            return None
        return (validade - (hoje or self.dia)).days

    def para_dict(self) -> Dict[str, Any]:
        """Forma mostrada pela ferramenta situacao_licenca e gravada no log."""
        dados = {"liberada": self.liberada, "motivo": self.motivo, "mensagem": self.mensagem,
                 "verificada_em": self.dia.isoformat(),
                 "validade": self.validade or ("sem validade" if self.liberada else ""),
                 "arquivo": self.arquivo, "cliente": self.nome_cliente}
        dias = self.dias_para_vencer()
        if dias is not None and dias >= 0:
            dados["dias_para_vencer"] = dias
        return dados


# ------------------------------------------------------------------ aviso de vencimento
def caminho_aviso_vencimento() -> Path:
    """Caminho do arquivo que guarda, por usuário do Windows, a última versão da licença já avisada."""
    return pasta_padrao() / ARQUIVO_AVISO_VENCIMENTO


def _texto_vencimento(dias: int, validade: date) -> str:
    """Texto do aviso de vencimento para `dias` dias restantes, pedindo para repassar ao usuário."""
    quando = validade.strftime("%d/%m/%Y")
    if dias == 0:
        prazo = f"vale só até hoje ({quando})"
    elif dias == 1:
        prazo = f"vence amanhã: vale até {quando}"
    else:
        prazo = f"vence em {dias} dias: vale até {quando}"
    return (f"AVISO AO USUÁRIO (repasse no início da resposta): a licença do MCP SQL {prazo}. Para não ficar sem "
            "acesso às consultas pela IA, peça a renovação à CEOSoftware.")


def aviso_vencimento(s: Optional[Situacao], hoje: Optional[date] = None, caminho: Optional[Path] = None) -> str:
    """Aviso de licença perto de vencer ("" = nada a avisar): a partir de DIAS_AVISO_VENCIMENTO dias antes, uma vez
    por dia e por licença para este usuário do Windows (vale para todos os perfis dele)."""
    if s is None:
        return ""
    hoje = hoje or date.today()
    dias = s.dias_para_vencer(hoje)
    if dias is None or not 0 <= dias <= DIAS_AVISO_VENCIMENTO:
        return ""
    caminho = caminho or caminho_aviso_vencimento()
    chave = f"{s.validade}|{s.arquivo}"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        avisadas = dados.get("avisadas") if dados.get("dia") == hoje.isoformat() else []
        avisadas = [str(a) for a in avisadas] if isinstance(avisadas, list) else []
    except (OSError, ValueError, AttributeError):
        avisadas = []
    if chave in avisadas:
        return ""
    try:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps({"dia": hoje.isoformat(), "avisadas": (avisadas + [chave])[-20:]}),
                           encoding="utf-8")
    except OSError:
        pass  # sem gravar, o aviso pode se repetir hoje: melhor que não avisar
    return _texto_vencimento(dias, _data(s.validade))


# ------------------------------------------------------------------ arquivos .key
def _b64url(texto: str) -> bytes:
    """Base64 URL-safe sem padding (formato do token do CSLicenca)."""
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _data(valor: Any) -> Optional[date]:
    """'AAAA-MM-DD' (ou ISO com hora) → date; vazio → SEM_VALIDADE; inválido → None."""
    texto = str(valor or "").strip()
    if not texto:
        return SEM_VALIDADE
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _ler_json(caminho: Path) -> Any:
    """JSON do .key. O CSLicenca grava em UTF-8; arquivos editados no Bloco de Notas podem vir em ANSI."""
    bruto = caminho.read_bytes()[:MAX_ARQUIVO + 1]
    if len(bruto) > MAX_ARQUIVO:
        raise ValueError("arquivo grande demais para ser uma licença")
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            return json.loads(bruto.decode(codificacao))
        except (UnicodeDecodeError, ValueError):
            continue
    raise ValueError("não é um JSON válido")


def _payload(token: str) -> Any:
    """Dados do token (sem conferir a assinatura: quem confere é a CSAPI)."""
    partes = token.split(".")
    if len(partes) != 2 or not all(partes):
        raise ValueError("token da licença em formato desconhecido")
    try:
        return json.loads(_b64url(partes[0]).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("token da licença corrompido") from e


def _segmentos(valor: Any) -> Tuple[str, ...]:
    """Segmentos do payload: só chaves no formato do CSLicenca (a-z, 0-9 e _), sem repetir, até MAX_SEGMENTOS.
    Valor estranho é ignorado (a licença continua valendo, só sem as perguntas do ramo)."""
    if not isinstance(valor, list):
        return ()
    chaves = [s for s in valor if isinstance(s, str) and RE_SEGMENTO.fullmatch(s)]
    return tuple(dict.fromkeys(chaves))[:MAX_SEGMENTOS]


def ler_arquivo(caminho: Path) -> Optional[ArquivoLicenca]:
    """Lê um .key; None se não for licença do CSAgente do tipo Anthropic/OpenAI/Google.
    Levanta OSError/ValueError se o arquivo não puder ser lido ou estiver corrompido."""
    doc = _ler_json(caminho)
    if not isinstance(doc, dict) or doc.get("aplicativo") != APLICATIVO or doc.get("tipo_licenca") != TIPO_LICENCA:
        return None
    token = str(doc.get("token") or "").strip()
    payload = _payload(token)
    if not isinstance(payload, dict) or payload.get("aplicativo") != APLICATIVO \
            or payload.get("tipo_licenca") != TIPO_LICENCA:
        return None
    validade = _data(payload.get("validade"))
    if validade is None:
        raise ValueError("validade da licença em formato desconhecido")
    cnpjs = tuple("".join(ch for ch in str(c) if ch.isdigit()) for c in payload.get("cnpjs") or [])
    return ArquivoLicenca(caminho=caminho, token=token, cnpjs=cnpjs, validade=validade,
                          segmentos=_segmentos(payload.get("segmentos")))


def conteudo_arquivo(token: str) -> bytes:
    """.key no formato do CSLicenca (serializar_licenca_csagente) a partir do token, que já traz os dados."""
    payload = _payload(token)
    if not isinstance(payload, dict) or payload.get("aplicativo") != APLICATIVO \
            or payload.get("tipo_licenca") != TIPO_LICENCA:
        raise ValueError("a licença devolvida pela CSAPI não é do CSAgente/Anthropic-OpenAI-Google")
    cnpjs, usuarios = list(payload.get("cnpjs") or []), list(payload.get("usuarios") or [])
    doc = {"aplicativo": APLICATIVO, "tipo_licenca": TIPO_LICENCA, "cnpjs": cnpjs,
           "nomes": list(payload.get("nomes") or []), "usuarios": usuarios,
           "segmentos": list(_segmentos(payload.get("segmentos"))), "token": token,
           "validade": payload.get("validade"), "nome_cliente": payload.get("nome_cliente") or "",
           "sql_servidor": payload.get("sql_servidor") or "", "sql_banco": payload.get("sql_banco") or "",
           "qtde_cnpjs": len(cnpjs), "qtde_usuarios": len(usuarios)}
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")


def _regravar(caminho: Path, conteudo: bytes) -> None:
    """Troca o conteúdo do arquivo no lugar (sem temporário nem renomear: na pasta comum os usuários só
    podem alterar o conteúdo dos .key)."""
    with open(caminho, "r+b") as f:
        f.seek(0)
        f.write(conteudo)
        f.truncate()


def guardar_copia(caminho: Path, conteudo: bytes, pasta: Path) -> Path:
    """Guarda o conteúdo anterior de um .key antes de regravá-lo e mantém só as MAX_COPIAS mais novas."""
    pasta.mkdir(parents=True, exist_ok=True)
    copia = pasta / f"{caminho.stem}_{datetime.now():%Y%m%d-%H%M%S-%f}.key"
    copia.write_bytes(conteudo)
    for antiga in sorted(pasta.glob(f"{caminho.stem}_*.key"))[:-MAX_COPIAS]:
        try:
            antiga.unlink()
        except OSError:
            pass
    return copia


def atualizar_arquivo(lic: ArquivoLicenca, token_novo: str, pasta_copias: Optional[Path] = None) -> ArquivoLicenca:
    """Regrava o .key com o token atual devolvido pela CSAPI e confere lendo de novo; se o arquivo não ficar
    certo, volta o conteúdo anterior. Antes, guarda uma cópia do conteúdo anterior (sem a cópia, não regrava).
    Levanta PermissionError/OSError/ValueError."""
    conteudo = conteudo_arquivo(token_novo)
    anterior = lic.caminho.read_bytes()
    guardar_copia(lic.caminho, anterior, pasta_copias or (pasta_padrao() / PASTA_COPIAS))
    _regravar(lic.caminho, conteudo)
    try:
        lida = ler_arquivo(lic.caminho)
        if lida is None or lida.token != token_novo:
            raise ValueError("o arquivo gravado não confere")
    except (OSError, ValueError):
        _regravar(lic.caminho, anterior)
        raise
    return lida


def ler_licencas(pasta: Optional[Path] = None) -> Tuple[List[ArquivoLicenca], List[str]]:
    """Licenças do CSAgente/Anthropic-OpenAI-Google na pasta, e os problemas de leitura encontrados."""
    pasta = pasta or PASTA_LICENCA
    licencas, problemas = [], []
    try:
        arquivos = sorted(pasta.glob("*.key"))
    except OSError as e:
        return [], [f"não foi possível listar {pasta}: {e.strerror or e}"]
    for caminho in arquivos:
        try:
            lic = ler_arquivo(caminho)
        except PermissionError:
            problemas.append(f"{caminho.name}: sem permissão de leitura para este usuário do Windows")
            continue
        except (OSError, ValueError) as e:
            problemas.append(f"{caminho.name}: {getattr(e, 'strerror', None) or e}")
            continue
        if lic is not None:
            licencas.append(lic)
    return licencas, problemas


# ------------------------------------------------------------------ CSAPI
def dados_perfil(perfil: Optional[str], servidor: str, banco: str) -> Dict[str, str]:
    """Perfil instalado (nome, servidor SQL e banco) mandado à CSAPI, para o painel do CSLicenca mostrar os perfis
    em uso de cada licença. O perfil padrão vai como "padrao"."""
    return {"nome": (perfil or "padrao")[:40], "servidor": str(servidor or "").strip()[:128],
            "banco": str(banco or "").strip()[:128]}


def consultar_api(cnpj: str, usuario: str, token: str, timeout: float = TIMEOUT_API,
                  url: Optional[str] = None, perguntas_versao: Optional[int] = None,
                  perfil: Optional[Dict[str, str]] = None) -> Tuple[str, Dict[str, Any]]:
    """Valida na CSAPI. Devolve ("ok", resposta), ("negada", resposta) ou ("sem_conexao", {"mensagem": ...}).

    Manda também a versão das perguntas prontas em uso (havendo uma mais nova, a resposta traz perguntas_atualizadas),
    a versão do programa e o perfil instalado (`dados_perfil`), que a CSAPI registra para o painel do CSLicenca."""
    url = url or URL_API
    try:
        from version import VERSION  # version.py fica na pasta do programa, fora do pacote
    except ImportError:
        VERSION = "?"
    if perguntas_versao is None:
        try:
            perguntas_versao = perguntas.versao_local()
        except Exception:  # as perguntas nunca atrapalham a licença
            perguntas_versao = 0
    pedido = {"cnpj": cnpj, "tipo_licenca": TIPO_LICENCA, "usuario": usuario, "token": token,
              "perguntas_versao": perguntas_versao, "programa_versao": VERSION}
    if perfil:
        pedido["perfil"] = perfil
    corpo = json.dumps(pedido).encode()
    req = urllib.request.Request(url, data=corpo, method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json", "User-Agent": f"mcp-sql/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # HTTPS com certificado conferido (padrão)
            dados = json.loads(r.read(MAX_RESPOSTA).decode("utf-8"))
        return ("ok", dados) if isinstance(dados, dict) else ("sem_conexao", {"mensagem": "resposta inválida"})
    except urllib.error.HTTPError as e:
        try:
            dados = json.loads(e.read(MAX_RESPOSTA).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, OSError):
            dados = None
        if isinstance(dados, dict) and dados.get("motivo") in MOTIVOS_NEGADA:
            return "negada", dados
        return "sem_conexao", {"mensagem": f"a CSAPI respondeu HTTP {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        motivo = getattr(e, "reason", None) or e
        return "sem_conexao", {"mensagem": f"sem resposta da CSAPI ({motivo})"}


# ------------------------------------------------------------------ registro da última validação
def caminho_registro(perfil: Optional[str] = None) -> Path:
    """Registro da última validação online bem-sucedida deste usuário do Windows: licenca.json (perfil
    padrão) ou licenca_<perfil>.json. Um por perfil, para a tolerância sem conexão valer em todos ao mesmo
    tempo (cada perfil tem a sua empresa e o seu CNPJ)."""
    return pasta_padrao() / f"licenca{sufixo_perfil(perfil)}.json"


def _hash_token(token: str) -> str:
    """O registro guarda só o SHA-256 do token, nunca o token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def gravar_registro(caminho: Path, dia: date, cnpj: str, usuario: str, token: str,
                    validade: Optional[str]) -> None:
    """Grava o registro selado com DPAPI (alterar o arquivo à mão o invalida)."""
    dados: Dict[str, Any] = {"versao": VERSAO_REGISTRO, "dia": dia.isoformat(), "cnpj": cnpj,
                             "usuario": usuario, "token_sha256": _hash_token(token), "validade": validade}
    dados["selo"] = cofre.selar(dados)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    temporario.replace(caminho)


def ler_registro(caminho: Path) -> Optional[Dict[str, Any]]:
    """Registro com o selo conferido; None se não existir, estiver alterado ou for de outro usuário."""
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict) or dados.get("versao") != VERSAO_REGISTRO or not cofre.selo_confere(dados):
        return None
    return dados


def apagar_registro(caminho: Path, token: str) -> None:
    """Apaga o registro do token negado pela CSAPI: a tolerância não vale para licença revogada."""
    reg = ler_registro(caminho)
    if reg is not None and reg.get("token_sha256") == _hash_token(token):
        try:
            caminho.unlink()
        except OSError:
            pass


def _tolerancia(reg: Optional[Dict[str, Any]], lic: ArquivoLicenca, cnpj: str, usuario: str, hoje: date) -> bool:
    """Sem conexão: a validação online bem-sucedida de HOJE, para a mesma licença, CNPJ e usuário, e dentro
    da validade (a devolvida pela CSAPI e a do .key)."""
    if reg is None or reg.get("dia") != hoje.isoformat():
        return False
    if reg.get("cnpj") != cnpj or str(reg.get("usuario", "")).casefold() != usuario.casefold():
        return False
    if reg.get("token_sha256") != _hash_token(lic.token) or lic.validade < hoje:
        return False
    validade_api = _data(reg.get("validade"))
    return validade_api is not None and validade_api >= hoje


def _aplicar_atualizacao(lic: ArquivoLicenca, novo: Any, outras: Sequence[ArquivoLicenca] = (),
                         pasta_copias: Optional[Path] = None) -> Tuple[ArquivoLicenca, str]:
    """Grava no .key o token atual que a CSAPI devolveu para um token anterior. A validação já valeu: uma
    falha na gravação só vira aviso (o token anterior continua sendo trocado na próxima verificação).
    Um token que já está em outro .key da pasta é de outra licença: não é gravado."""
    if not isinstance(novo, dict) or not isinstance(novo.get("token"), str):
        return lic, ""
    token = novo["token"].strip()
    if not token or token == lic.token:
        return lic, ""
    if any(o.token == token for o in outras if o.caminho != lic.caminho):
        _log.warning("licença atualizada não gravada em %s: o token já está em outro .key da pasta",
                     lic.caminho.name)
        return lic, ""
    try:
        return (atualizar_arquivo(lic, token, pasta_copias),
                f" Licença atualizada no arquivo {lic.caminho.name}.")
    except PermissionError:
        return lic, (f" Há uma licença atualizada, mas este usuário do Windows não pode gravar em "
                     f"{lic.caminho.name}: rode o instalar.ps1 com o usuário que copiou a licença (ou como "
                     "administrador) para liberar a atualização automática, ou copie o .key novo.")
    except (OSError, ValueError) as e:
        return lic, f" Há uma licença atualizada, mas não foi possível gravá-la em {lic.caminho.name} ({e})."


# ------------------------------------------------------------------ verificação
def verificar(cnpj: str, usuario: str, *, hoje: Optional[date] = None, pasta: Optional[Path] = None,
              registro: Optional[Path] = None,
              consultar: Optional[Callable[[str, str, str], Tuple[str, Dict[str, Any]]]] = None) -> Situacao:
    """Verifica a licença para o CNPJ da empresa configurada e o usuário do ERP."""
    hoje = hoje or date.today()
    pasta = pasta or PASTA_LICENCA
    consultar = consultar or consultar_api
    registro = registro or caminho_registro()
    licencas, problemas = ler_licencas(pasta)
    detalhe = (" Problemas: " + "; ".join(problemas) + ".") if problemas else ""
    if not licencas:
        return Situacao(False, "sem_arquivo",
                        f"Nenhuma licença do CSAgente ({TIPO_LICENCA}) encontrada em {pasta}. Copie o arquivo .key "
                        f"gerado pelo CSLicenca para essa pasta.{detalhe}", hoje)
    candidatas = [lic for lic in licencas if cnpj in lic.cnpjs]
    sem_candidata = not candidatas
    if sem_candidata:
        # O CNPJ pode ter entrado na licença depois deste .key: a CSAPI devolve a licença atual
        candidatas = licencas

    negada: Optional[Tuple[ArquivoLicenca, Dict[str, Any]]] = None
    sem_conexao: List[Tuple[ArquivoLicenca, str]] = []
    for lic in candidatas:
        estado, dados = consultar(cnpj, usuario, lic.token)
        if estado == "ok":
            confere = (dados.get("ok") is True and dados.get("cnpj") == cnpj
                       and str(dados.get("usuario", "")).casefold() == usuario.casefold()
                       and dados.get("tipo_licenca") == TIPO_LICENCA)
            if not confere:
                sem_conexao.append((lic, "resposta da CSAPI não confere com a licença"))
                continue
            validade = dados.get("validade") or None
            lic, nota = _aplicar_atualizacao(lic, dados.get("licenca_atualizada"), licencas,
                                             registro.parent / PASTA_COPIAS)
            try:
                gravar_registro(registro, hoje, cnpj, usuario, lic.token, validade)
            except OSError:
                pass  # sem o registro, só a tolerância sem conexão deixa de valer hoje
            # Perguntas prontas novas (só chegam com a licença validada); nunca mudam a situação da licença
            nota_perguntas = perguntas.aplicar_atualizacao(dados.get("perguntas_atualizadas"), pasta,
                                                           registro.parent / perguntas.PASTA_COPIAS)
            return Situacao(True, "ok", "Licença válida." + nota, hoje, validade, lic.caminho.name,
                            str(dados.get("nome_cliente") or ""), nota_perguntas, lic.segmentos)
        if estado == "negada":
            apagar_registro(registro, lic.token)
            negada = negada or (lic, dados)
        else:
            sem_conexao.append((lic, str(dados.get("mensagem") or "sem resposta da CSAPI")))

    reg = ler_registro(registro)
    for lic, _ in sem_conexao:
        if _tolerancia(reg, lic, cnpj, usuario, hoje):
            return Situacao(True, "sem_conexao_mesmo_dia",
                            "Licença validada hoje; a CSAPI não respondeu agora (vale até o fim do dia).", hoje,
                            reg.get("validade"), lic.caminho.name, segmentos=lic.segmentos)
    if sem_candidata:
        return Situacao(False, "cnpj_nao_licenciado",
                        "Nenhuma licença em " + str(pasta) + " inclui o CNPJ da empresa configurada. Peça à "
                        "CEOSoftware a licença dessa empresa ou rode o configurar.py para escolher outra empresa.",
                        hoje)
    if negada is not None:
        lic, dados = negada
        motivo = str(dados.get("motivo"))
        mensagem = str(dados.get("mensagem") or "Licença recusada pela CSAPI.") + ORIENTACAO.get(motivo, "")
        return Situacao(False, motivo, mensagem, hoje, arquivo=lic.caminho.name)
    lic, erro = sem_conexao[0]
    return Situacao(False, "sem_conexao",
                    f"Não foi possível validar a licença na CSAPI ({erro}) e não há validação bem-sucedida hoje. "
                    "Tente de novo em instantes; se continuar, confira a conexão com a internet ou fale com a "
                    "CEOSoftware.", hoje, arquivo=lic.caminho.name)


def segmentos_locais(registro: Optional[Path] = None, pasta: Optional[Path] = None) -> Tuple[str, ...]:
    """Segmentos dos .key da pasta comum que incluem o CNPJ da última validação (sem rede nem banco).

    Serve ao abrir o aplicativo, antes de a verificação do dia terminar: as instruções da IA saem com o ramo do
    cliente. Sem registro válido (primeira vez, outro usuário) devolve vazio; a verificação traz os segmentos depois.
    """
    reg = ler_registro(registro or caminho_registro())
    cnpj = str((reg or {}).get("cnpj") or "")
    if not cnpj:
        return ()
    licencas, _ = ler_licencas(pasta)
    return tuple(dict.fromkeys(seg for lic in licencas if cnpj in lic.cnpjs for seg in lic.segmentos))


def caminho_registro_empresa(registro: Path, codempresa: str) -> Path:
    """Registro da última validação de mais uma empresa da mesma configuração: 'licenca.empresa3.json'.
    O ponto separa do nome do perfil (que não aceita ponto), e o desinstalar.ps1 remove 'licenca*.json'."""
    return registro.with_name(f"{registro.stem}.empresa{codempresa}.json")


def verificar_empresas(empresas: Sequence[Tuple[str, str]], usuario: str, *, hoje: Optional[date] = None,
                       pasta: Optional[Path] = None, registro: Optional[Path] = None,
                       consultar: Optional[Callable[[str, str, str], Tuple[str, Dict[str, Any]]]] = None
                       ) -> Situacao:
    """Licença de uma configuração com uma ou várias empresas: `empresas` = [(código, CNPJ), ...].

    Com várias, a licença precisa valer para o CNPJ de cada uma: se uma falhar, tudo é recusado (a regra
    escolhida pela CEOSoftware), com a empresa citada na mensagem. Cada CNPJ tem o seu registro da última
    validação, para a tolerância sem internet valer para todos no mesmo dia.
    """
    registro = registro or caminho_registro()
    if not empresas:
        return Situacao(False, "erro", "Nenhuma empresa configurada.", hoje or date.today())
    if len(empresas) == 1:
        return verificar(empresas[0][1], usuario, hoje=hoje, pasta=pasta, registro=registro, consultar=consultar)
    vistas: Dict[str, Situacao] = {}
    liberadas: List[Situacao] = []
    for i, (cod, cnpj) in enumerate(empresas):
        s = vistas.get(cnpj)  # duas empresas com o mesmo CNPJ: uma consulta só
        if s is None:
            reg = registro if i == 0 else caminho_registro_empresa(registro, cod)
            s = vistas[cnpj] = verificar(cnpj, usuario, hoje=hoje, pasta=pasta, registro=reg,
                                         consultar=consultar)
        if not s.liberada:
            return replace(s, mensagem=f"Empresa {cod}: {s.mensagem} Com várias empresas configuradas, o MCP só "
                                       "fica disponível quando a licença vale para todas (ou rode o "
                                       "configurar.py e escolha só as empresas licenciadas).")
        liberadas.append(s)
    validades = sorted(s.validade for s in liberadas if s.validade)
    tolerancia = next((s for s in liberadas if s.motivo != "ok"), None)
    arquivos = ", ".join(dict.fromkeys(s.arquivo for s in liberadas if s.arquivo))
    return Situacao(True, tolerancia.motivo if tolerancia else "ok",
                    (tolerancia.mensagem if tolerancia else "Licença válida")
                    + ("" if tolerancia else f" para as {len(empresas)} empresas."),
                    liberadas[0].dia, validades[0] if validades else None, arquivos, liberadas[0].nome_cliente,
                    next((s.perguntas for s in liberadas if s.perguntas), ""),
                    tuple(dict.fromkeys(seg for s in liberadas for seg in s.segmentos)))


class ControleLicenca:
    """Situação da licença do dia, verificada em segundo plano; refaz a verificação quando o dia vira.

    `dados` devolve (cnpj, usuario_erp) e pode levantar exceção com a mensagem para o usuário (ex.: banco
    fora do ar ao ler o CNPJ). `registrar` recebe cada situação nova (log de auditoria).

    Uma falha que pode passar sozinha (CSAPI ou banco sem responder) é verificada de novo na próxima chamada depois
    de RETENTAR_FALHA segundos: a rede que volta libera o uso sem reabrir o aplicativo.
    """

    def __init__(self, dados: Callable[[], Tuple[str, str]],
                 registrar: Optional[Callable[[Situacao], None]] = None,
                 verificar_fn: Callable[..., Situacao] = verificar,
                 hoje: Callable[[], date] = date.today,
                 relogio: Callable[[], float] = time.monotonic):
        """Recebe as funções que buscam os dados do ERP, registram a situação e verificam a licença
        (substituíveis nos testes), além de como obter a data e o relógio de hoje."""
        self._dados = dados
        self._registrar = registrar or (lambda s: None)
        self._verificar = verificar_fn
        self._hoje = hoje
        self._relogio = relogio
        self._quando = 0.0  # relógio de quando a situação atual foi obtida
        self._situacao: Optional[Situacao] = None
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._dia_thread: Optional[date] = None

    def _executar(self, dia: date) -> None:
        """Uma verificação completa do `dia` (roda na thread)."""
        try:
            cnpj, usuario = self._dados()
            situacao = self._verificar(cnpj, usuario, hoje=dia)
        except Exception as e:  # a thread nunca termina sem deixar uma situação
            situacao = Situacao(False, "erro", f"Não foi possível verificar a licença: {e}", dia)
        with self._lock:
            # Uma verificação do dia anterior que terminou atrasada não substitui a de hoje
            if self._situacao is None or self._situacao.dia <= dia:
                self._situacao = situacao
                self._quando = self._relogio()
        try:
            self._registrar(situacao)
        except Exception:
            logging.getLogger(__name__).exception("falha ao registrar a situação da licença")

    def _disparar(self) -> threading.Thread:
        """Inicia a verificação de hoje, se ela ainda não estiver em andamento (a de outro dia não serve)."""
        with self._lock:
            dia = self._hoje()
            if self._thread is None or not self._thread.is_alive() or self._dia_thread != dia:
                self._dia_thread = dia
                self._thread = threading.Thread(target=self._executar, args=(dia,), name="mcp-sql-licenca",
                                                daemon=True)
                self._thread.start()
            return self._thread

    def iniciar(self) -> None:
        """Verificação ao abrir o aplicativo de IA (o servidor MCP é iniciado junto com ele)."""
        self._disparar()

    def atual(self, esperar: float = 0.0) -> Optional[Situacao]:
        """Situação de hoje. Se ainda não há (início ou virada do dia), dispara a verificação e espera
        até `esperar` segundos; None quando a verificação ainda não terminou."""
        s = self._situacao
        if s is not None and s.dia == self._hoje() and not self._retentar(s):
            return s
        self._disparar().join(esperar)
        s = self._situacao
        return s if s is not None and s.dia == self._hoje() else None

    def ultima(self) -> Optional[Situacao]:
        """Situação de hoje já conhecida, sem disparar verificação nem esperar (None se ainda não há)."""
        s = self._situacao
        return s if s is not None and s.dia == self._hoje() else None

    def _retentar(self, s: Situacao) -> bool:
        """True quando a situação é uma falha transitória antiga o bastante para verificar de novo."""
        return (not s.liberada and s.motivo in MOTIVOS_TRANSITORIOS
                and self._relogio() - self._quando >= RETENTAR_FALHA)

    def reverificar(self, esperar: float = 0.0) -> Optional[Situacao]:
        """Verifica de novo agora (ex.: o usuário copiou a licença nova), sem esperar a virada do dia."""
        with self._lock:
            self._situacao = None
        return self.atual(esperar)
