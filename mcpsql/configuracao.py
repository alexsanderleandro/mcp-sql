"""
Configuração local do mcp-sql (uma por usuário do Windows)
==========================================================
Gravada pelo `configurar.py` depois do login do ERP e lida pelo `servidor_sql.py`.

Local padrão: %LOCALAPPDATA%\\CEOSoftware\\mcp-sql\\config.json
Com perfis (vários servidores/bancos para o mesmo usuário): config_<perfil>.json na mesma pasta.

O que fica no arquivo:
  conexao   servidor, banco e conta SQL de leitura (senha cifrada com DPAPI)
  sessao    usuário do ERP que fez o login e a empresa escolhida (vira o filtro obrigatório)
  regras    as mesmas regras do CSAgente (colunas de empresa, tabelas bloqueadas, colunas sensíveis...)
            e os tetos de uso (linhas por dia, consultas por minuto: mcpsql/uso.py)
  selo      resumo de tudo acima cifrado com DPAPI: editar o arquivo à mão invalida a configuração

As regras NÃO são lidas de variáveis de ambiente (diferente do CSAgente): no Claude, no Codex e no Antigravity
qualquer usuário pode editar as variáveis do servidor MCP, então afrouxar uma regra exige refazer a
configuração, o que passa pelo login do ERP.

Limite honesto: o processo roda com a conta do próprio usuário, na máquina dele. O selo e as
regras impedem erro e uso casual, mas a barreira que o usuário não consegue contornar é a conta
SQL `csagente_leitura` (somente leitura, sem a tabela Usuarios), conferida pelo servidor ao iniciar.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mcpsql import cofre
from mcpsql.sql_guard import COLUNAS_SENSIVEIS_PADRAO, parse_lista

VERSAO = 1
MAX_EMPRESAS = 50  # empresas numa configuração (filtro CodEmpresa IN e uma validação de licença por CNPJ)

# Servidor: nome, IP, instância (SRV\INST), porta (SRV,1433), "." e "(local)" (mesma regra do CSAgente).
SERVIDOR_VALIDO = re.compile(r"^[\w.\-()]+(\\[\w.\-$]+)?(,\d{1,5})?$")
# Base: letras, números, _, - e espaço (nomes de base do ERP).
BANCO_VALIDO = re.compile(r"^[\w\- ]+$")
DRIVER_VALIDO = re.compile(r"^[\w .\-]+$")
USUARIO_SQL_VALIDO = re.compile(r"^[\w.\-@$#\\]+$")
NOME_OBJETO_VALIDO = re.compile(r"^[\w.$#@ ]+$")
PADRAO_COLUNA_VALIDO = re.compile(r"^[\w*?\[\]]+$")
SIM_NAO = {"yes", "no", "true", "false", "mandatory", "optional", "strict"}
# Perfil (mesma regra do instalar.ps1/desinstalar.ps1): vira parte de nomes de arquivo e do registro nos aplicativos.
PERFIL_VALIDO = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")


class ConfiguracaoInvalida(Exception):
    """Configuração ausente, alterada à mão, de outra conta/máquina ou com valores inválidos."""


def pasta_padrao() -> Path:
    """%LOCALAPPDATA%\\CEOSoftware\\mcp-sql (por usuário: a senha cifrada só abre para essa conta)."""
    base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "CEOSoftware" / "mcp-sql"


def normalizar_perfil(perfil: Optional[str]) -> str:
    """Nome do perfil em minúsculas; "" é o perfil padrão. Levanta ValueError se o nome for inválido.

    Perfil = uma base (servidor + banco) com configuração e registro próprios nos aplicativos de IA,
    para o mesmo usuário consultar vários servidores/bancos (ex.: empresas em servidores distintos).
    """
    nome = (perfil or "").strip().lower()
    if nome and not PERFIL_VALIDO.match(nome):
        raise ValueError(f"Perfil inválido: {perfil!r}. Use até 24 letras minúsculas, números, '-' ou '_', "
                         "começando com letra ou número (ex.: perfil2).")
    return nome


def sufixo_perfil(perfil: Optional[str]) -> str:
    """'' para o perfil padrão; '_<perfil>' para os demais (usado nos nomes dos arquivos)."""
    nome = normalizar_perfil(perfil)
    return f"_{nome}" if nome else ""


def perfis_configurados(pasta: Optional[Path] = None) -> List[str]:
    """Perfis deste usuário do Windows, pelos nomes dos arquivos ("" = config.json, o perfil sem nome)."""
    pasta = pasta or pasta_padrao()
    nomes = [""] if (pasta / "config.json").exists() else []
    for arquivo in sorted(pasta.glob("config_*.json")):
        nome = arquivo.stem[len("config_"):]
        if PERFIL_VALIDO.match(nome):
            nomes.append(nome)
    return nomes


def caminho_padrao(perfil: Optional[str] = None) -> Path:
    """Arquivo de configuração: config.json (perfil padrão) ou config_<perfil>.json."""
    return pasta_padrao() / f"config{sufixo_perfil(perfil)}.json"


@dataclass(frozen=True)
class Conexao:
    """Servidor/banco e conta SQL de leitura usada pela IA."""
    servidor: str
    banco: str
    usuario: str = "csagente_leitura"
    senha_cifrada: str = ""
    driver: str = "ODBC Driver 17 for SQL Server"
    encrypt: str = "yes"  # TLS com o certificado do servidor: ninguém escutando a rede lê os dados
    trust_server_certificate: str = "yes"
    timeout_conexao: int = 10


SEPARADOR_NOMES = " | "  # entre os nomes das empresas em empresa_nome (nomes podem ter vírgula)


@dataclass(frozen=True)
class Sessao:
    """Quem fez o login do ERP nesta máquina e a(s) empresa(s) escolhida(s).

    `empresa` tem um código ou vários separados por vírgula ("3,4,1"): as consultas são filtradas por todas,
    e a licença precisa valer para o CNPJ de cada uma. `empresa_nome` tem os nomes na mesma ordem,
    separados por SEPARADOR_NOMES.
    """
    usuario_erp: str
    codusuario: int
    empresa: str
    empresa_nome: str = ""
    usuario_windows: str = ""
    configurado_em: str = ""
    # Exige que o usuário do ERP seja gerente ou usuário do MCP (variável UsrMCPCEOSoftware = 1 na UsuariosConfiguracaoVariavel), conferido também no app
    # na primeira pergunta do dia (mcpsql/acesso_erp.py). False = instalado com --nao-exigir-gerente.
    # Configurações anteriores a 26.12.24 não têm o campo e ficam com a exigência.
    exigir_gerente: bool = True

    @property
    def empresas(self) -> Tuple[str, ...]:
        """Códigos das empresas, na ordem escolhida."""
        return tuple(c.strip() for c in self.empresa.split(",") if c.strip())

    def descricao_empresas(self) -> str:
        """'3 - EMPILHATEC, 4 - FILIAL' (só o código quando o nome não foi gravado)."""
        nomes = self.empresa_nome.split(SEPARADOR_NOMES) if self.empresa_nome else []
        return ", ".join(cod + (f" - {nomes[i]}" if i < len(nomes) and nomes[i] else "")
                         for i, cod in enumerate(self.empresas))


@dataclass(frozen=True)
class Regras:
    """Mesmas regras do CSAgente (SQL_* do .env), aqui gravadas e seladas na configuração."""
    colunas_empresa: List[str] = field(default_factory=lambda: ["CodEmpresa"])
    tabelas_bloqueadas: List[str] = field(default_factory=lambda: ["Usuarios"])
    modo_empresa: str = "filtrar"  # filtrar | estrito
    tabelas_globais: List[str] = field(default_factory=list)
    colunas_sensiveis: List[str] = field(default_factory=lambda: sorted(parse_lista(COLUNAS_SENSIVEIS_PADRAO)))
    mascarar_conteudo: bool = True
    max_linhas: int = 500
    timeout_segundos: int = 60
    # Limite da resposta: tudo entra no contexto do modelo (e é cobrado em tokens). 20 mil caracteres são
    # ~5 mil tokens; acima disso a resposta sai cortada, com o aviso para agregar. Vale para configurações
    # gravadas a partir da versão 26.12.14 rev. 5; as anteriores mantêm o valor gravado até reconfigurar.
    max_caracteres_resposta: int = 20000
    max_caracteres_texto: int = 2000
    # Teto de volume (mcpsql/uso.py): linhas devolvidas por dia e consultas por minuto; 0 desliga.
    # Configurações anteriores a 26.12.18 não têm os campos e ficam com estes valores.
    limite_linhas_dia: int = 20000
    limite_consultas_minuto: int = 30
    # Teto de linhas de uma exportação para o Excel (exportar_consulta; mcpsql/exportacao.py); 0 desliga.
    max_linhas_exportacao: int = 100000


@dataclass(frozen=True)
class Configuracao:
    """Configuração completa, já validada e com o selo conferido."""
    conexao: Conexao
    sessao: Sessao
    regras: Regras = field(default_factory=Regras)

    def senha_leitura(self) -> str:
        """Senha da conta de leitura, decifrada (só funciona para a conta do Windows que configurou)."""
        try:
            return cofre.decifrar(self.conexao.senha_cifrada)
        except cofre.SegredoIlegivel as e:
            raise ConfiguracaoInvalida(str(e)) from e


# ------------------------------------------------------------------ validação
def _texto(valor: Any, nome: str, regex: Optional[re.Pattern] = None, maximo: int = 128,
           obrigatorio: bool = True) -> str:
    """Texto sem espaços nas pontas, dentro do tamanho e (se houver) casando com a regex."""
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        raise ConfiguracaoInvalida(f"'{nome}' deve ser texto.")
    v = valor.strip()
    if obrigatorio and not v:
        raise ConfiguracaoInvalida(f"'{nome}' não informado.")
    if len(v) > maximo:
        raise ConfiguracaoInvalida(f"'{nome}' é longo demais.")
    if v and regex is not None and not regex.match(v):
        raise ConfiguracaoInvalida(f"'{nome}' tem caracteres não permitidos: {v!r}.")
    return v


def _inteiro(valor: Any, nome: str, minimo: int, maximo: int) -> int:
    """Inteiro dentro da faixa (bool não vale)."""
    if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
        raise ConfiguracaoInvalida(f"'{nome}' deve ser um número entre {minimo} e {maximo}.")
    return valor


def _lista(valor: Any, nome: str, regex: re.Pattern) -> List[str]:
    """Lista de textos não vazios que casam com a regex."""
    if not isinstance(valor, list):
        raise ConfiguracaoInvalida(f"'{nome}' deve ser uma lista.")
    return [_texto(v, nome, regex) for v in valor if isinstance(v, str) and v.strip()]


def validar_conexao(d: Dict[str, Any]) -> Conexao:
    """Valida os campos de conexão (impede injeção de atributos na connection string)."""
    encrypt = _texto(d.get("encrypt", "yes"), "encrypt").lower()
    trust = _texto(d.get("trust_server_certificate", "yes"), "trust_server_certificate").lower()
    if encrypt not in SIM_NAO or trust not in SIM_NAO:
        raise ConfiguracaoInvalida("encrypt/trust_server_certificate inválidos (use yes ou no).")
    return Conexao(
        servidor=_texto(d.get("servidor"), "servidor", SERVIDOR_VALIDO),
        banco=_texto(d.get("banco"), "banco", BANCO_VALIDO),
        usuario=_texto(d.get("usuario"), "usuario", USUARIO_SQL_VALIDO),
        senha_cifrada=_texto(d.get("senha_cifrada"), "senha_cifrada", maximo=8192),
        driver=_texto(d.get("driver", Conexao.driver), "driver", DRIVER_VALIDO),
        encrypt=encrypt,
        trust_server_certificate=trust,
        timeout_conexao=_inteiro(d.get("timeout_conexao", 10), "timeout_conexao", 1, 120),
    )


def _empresas(valor: Any) -> str:
    """Código da empresa, ou vários separados por vírgula, sem repetir (até MAX_EMPRESAS)."""
    texto = _texto(valor, "empresa", re.compile(r"^[\w\-]+(,[\w\-]+)*$"), maximo=400)
    codigos = texto.split(",")
    if len(codigos) > MAX_EMPRESAS or len(set(codigos)) != len(codigos):
        raise ConfiguracaoInvalida(f"Campo 'empresa' inválido: até {MAX_EMPRESAS} códigos, sem repetir.")
    return texto


def validar_sessao(d: Dict[str, Any]) -> Sessao:
    """Valida usuário do ERP e empresa."""
    exigir = d.get("exigir_gerente", True)
    if not isinstance(exigir, bool):
        raise ConfiguracaoInvalida("exigir_gerente deve ser true ou false.")
    return Sessao(
        usuario_erp=_texto(d.get("usuario_erp"), "usuario_erp"),
        codusuario=_inteiro(d.get("codusuario"), "codusuario", 0, 2**31 - 1),
        empresa=_empresas(d.get("empresa")),
        empresa_nome=_texto(d.get("empresa_nome", ""), "empresa_nome", maximo=2000, obrigatorio=False),
        usuario_windows=_texto(d.get("usuario_windows", ""), "usuario_windows", maximo=200, obrigatorio=False),
        configurado_em=_texto(d.get("configurado_em", ""), "configurado_em", maximo=40, obrigatorio=False),
        exigir_gerente=exigir,
    )


def validar_regras(d: Dict[str, Any]) -> Regras:
    """Valida as regras de consulta; ausentes ficam com o padrão do CSAgente."""
    padrao = Regras()
    modo = _texto(d.get("modo_empresa", padrao.modo_empresa), "modo_empresa").lower()
    if modo not in ("filtrar", "estrito"):
        raise ConfiguracaoInvalida("modo_empresa deve ser 'filtrar' ou 'estrito'.")
    mascarar = d.get("mascarar_conteudo", True)
    if not isinstance(mascarar, bool):
        raise ConfiguracaoInvalida("mascarar_conteudo deve ser true ou false.")
    return Regras(
        colunas_empresa=_lista(d.get("colunas_empresa", padrao.colunas_empresa), "colunas_empresa",
                               re.compile(r"^\w+$")),
        tabelas_bloqueadas=_lista(d.get("tabelas_bloqueadas", padrao.tabelas_bloqueadas), "tabelas_bloqueadas",
                                  NOME_OBJETO_VALIDO),
        modo_empresa=modo,
        tabelas_globais=_lista(d.get("tabelas_globais", padrao.tabelas_globais), "tabelas_globais",
                               NOME_OBJETO_VALIDO),
        colunas_sensiveis=_lista(d.get("colunas_sensiveis", padrao.colunas_sensiveis), "colunas_sensiveis",
                                 PADRAO_COLUNA_VALIDO),
        mascarar_conteudo=mascarar,
        max_linhas=_inteiro(d.get("max_linhas", padrao.max_linhas), "max_linhas", 1, 10000),
        timeout_segundos=_inteiro(d.get("timeout_segundos", padrao.timeout_segundos), "timeout_segundos", 1, 600),
        max_caracteres_resposta=_inteiro(d.get("max_caracteres_resposta", padrao.max_caracteres_resposta),
                                         "max_caracteres_resposta", 2000, 400000),
        max_caracteres_texto=_inteiro(d.get("max_caracteres_texto", padrao.max_caracteres_texto),
                                      "max_caracteres_texto", 50, 100000),
        limite_linhas_dia=_inteiro(d.get("limite_linhas_dia", padrao.limite_linhas_dia),
                                   "limite_linhas_dia", 0, 10_000_000),
        limite_consultas_minuto=_inteiro(d.get("limite_consultas_minuto", padrao.limite_consultas_minuto),
                                         "limite_consultas_minuto", 0, 1000),
        max_linhas_exportacao=_inteiro(d.get("max_linhas_exportacao", padrao.max_linhas_exportacao),
                                       "max_linhas_exportacao", 0, 1_048_575),
    )


# ------------------------------------------------------------------ leitura / gravação
def para_dict(cfg: Configuracao) -> Dict[str, Any]:
    """Forma gravada no arquivo, sem o selo."""
    return {"versao": VERSAO, "conexao": asdict(cfg.conexao), "sessao": asdict(cfg.sessao),
            "regras": asdict(cfg.regras)}


def de_dict(dados: Any) -> Configuracao:
    """Valida a estrutura e os campos (não confere o selo)."""
    if not isinstance(dados, dict) or dados.get("versao") != VERSAO:
        raise ConfiguracaoInvalida("Arquivo de configuração em formato desconhecido.")
    for chave in ("conexao", "sessao", "regras"):
        if not isinstance(dados.get(chave), dict):
            raise ConfiguracaoInvalida(f"Seção '{chave}' ausente na configuração.")
    return Configuracao(
        conexao=validar_conexao(dados["conexao"]),
        sessao=validar_sessao(dados["sessao"]),
        regras=validar_regras(dados["regras"]),
    )


def carregar(caminho: Optional[Path] = None) -> Configuracao:
    """Lê, valida e confere o selo. Levanta ConfiguracaoInvalida com a orientação para o usuário."""
    p = Path(caminho) if caminho else caminho_padrao()
    if not p.is_file():
        raise ConfiguracaoInvalida(
            f"Configuração não encontrada em {p}. Execute 'configurar.py' (ou o instalar.ps1) para fazer o "
            "login do ERP e escolher a empresa."
        )
    try:
        dados = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ConfiguracaoInvalida(f"Não foi possível ler a configuração ({p}): {e}") from e
    cfg = de_dict(dados)
    if not cofre.selo_confere(dados):
        raise ConfiguracaoInvalida(
            "A configuração foi alterada fora do configurar.py, ou foi gravada por outro usuário do Windows ou "
            "em outra máquina. Execute 'configurar.py' novamente."
        )
    return cfg


def gravar(cfg: Configuracao, caminho: Optional[Path] = None) -> Path:
    """Grava a configuração com o selo (arquivo temporário + troca, para não deixar arquivo pela metade)."""
    p = Path(caminho) if caminho else caminho_padrao()
    p.parent.mkdir(parents=True, exist_ok=True)
    dados = para_dict(cfg)
    de_dict(dados)  # nunca gravar algo que o servidor recusaria
    dados["selo"] = cofre.selar(dados)
    temporario = p.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporario, p)
    return p
