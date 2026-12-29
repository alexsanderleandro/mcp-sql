<#
  Instalacao do MCP SQL Server (somente leitura) para Claude Code, Claude Desktop, OpenAI Codex
  e Google Antigravity: o servidor e registrado nos quatro e o usuario usa o que preferir.

  Rode NA MAQUINA e COM O USUARIO DO WINDOWS que vai usar a IA:
  a senha da conta de leitura e cifrada com DPAPI e so abre para esse usuario.

  Parte de uma maquina SEM NENHUM requisito e NAO precisa de administrador. O que ja existir e
  aproveitado; o que faltar e resolvido so para o usuario:
    Python 3.10+    o existente; senao o instalador oficial (pasta instaladores\ ou download do
                    python.org, com a assinatura digital conferida), instalado so para o usuario
                    (3.13; em Windows Server 2012 R2 / 8.1, o 3.11)
    dependencias    .venv dentro desta pasta (PyPI, ou a pasta pacotes\ sem internet)
    driver ODBC     o melhor ja instalado; no minimo o "SQL Server", que vem com o Windows
  Fora do escopo: os proprios aplicativos de IA. O Claude Code e o Claude Desktop precisam estar
  instalados (o instalador avisa se nao encontrar); no Codex e no Antigravity o registro fica
  gravado no arquivo de configuracao de cada um e vale quando o usuario instalar o aplicativo.

  Em servidor de terminais (TS) sem administrador: cada usuario com a SUA copia desta pasta,
  dentro do proprio perfil (ex.: %USERPROFILE%\CEOSoftware\mcp-sql), porque o Python e o .venv
  ficam no perfil de quem instalou.

  Pastas opcionais, para maquinas sem internet ou sem Python:
    instaladores\python-3.13.*-amd64.exe   instalador oficial do Python, se nao houver acesso ao python.org
    pacotes\*.whl                          dependencias para instalar sem acesso ao PyPI

  O servidor SQL e o banco sao informados num formulario (gravados em
  C:\CEOSoftware\mcp-ceosoftware\instalacao.json, que pre-preenche o formulario dos proximos
  usuarios da maquina/TS). O login do ERP e as senhas das contas SQL continuam sendo pedidos
  no console, pelo configurar.py.

  Pasta comum C:\CEOSoftware\mcp-ceosoftware (criada sem administrador, se o usuario puder):
    instalacao.json            servidor e banco; so quem gravou e os administradores alteram
    perguntas.json             perguntas prontas da CEOSoftware (copiadas do pacote; a CSAPI manda as novas)
    *.key                      licenca do CSAgente (Anthropic/OpenAI/Google) gerada pelo CSLicenca; sem ela
                               o MCP fica indisponivel. -Licenca copia o arquivo com as permissoes certas
    Logs\mcp-sql_<usuario>.log logs de acesso, um por usuario
    Logs\instalacoes.log       historico de instalacoes/desinstalacoes (os usuarios so acrescentam)

  Exemplos:
    .\instalar.ps1                                                     # abre o formulario
    .\instalar.ps1 -Servidor "SERVIDOR\INSTANCIA" -Banco "CEOSOFTWARE" # sem formulario
    .\instalar.ps1 -SomenteConfigurar          # trocar empresa/base sem reinstalar
    .\instalar.ps1 -SemFormulario              # tudo no console (ex.: sessao remota sem tela)
    .\instalar.ps1 -NaoFecharClaude            # nao encerra o Claude Desktop no final
    .\instalar.ps1 -SemCodex -SemAntigravity    # registra so no Claude
    .\instalar.ps1 -VersaoPython 3.13.14       # versao do Python baixada quando a maquina nao tiver
    .\instalar.ps1 -Licenca "C:\CEOSoftware\Licenca_CSAgente_EMPRESA_Anthropic-OpenAI-Google.key"  # copia a licenca
    .\instalar.ps1 -SomenteConfigurar -Perfil matriz    # reconfigura (ou cria) o perfil "matriz"
    .\instalar.ps1 -SemProcedure               # nao confere nem cria a dbo.mcpUsuarioAcesso no final

  Perfis: cada perfil e uma base (servidor/banco) que o usuario do Windows consulta pela IA, com um nome dado
  na instalacao, mesmo quando e um so (ex.: matriz). Configuracao em config_<nome>.json, base do formulario
  em instalacao_<nome>.json e registro nos aplicativos como "mcp-sql-ceosoftware-<nome>". Rodar o instalador
  de novo mostra os perfis que ja existem e nao os altera: pergunta so quantos perfis NOVOS instalar (0 = so
  atualiza o programa). O programa (.venv) e o mesmo para todos; a licenca precisa incluir o CNPJ de cada base.
  Instalacoes anteriores a 26.12.16 rev. 2 podem ter o perfil sem nome ("mcp-sql-ceosoftware", config.json):
  ele continua valendo e e reconfigurado com -SomenteConfigurar sem -Perfil.
#>
param(
    [string]$Servidor,
    [string]$Banco,
    [string]$Licenca,
    [switch]$NaoExigirGerente,
    [switch]$SomenteConfigurar,
    [switch]$SemFormulario,
    [switch]$SemClaudeCode,
    [switch]$SemClaudeDesktop,
    [switch]$NaoFecharClaude,
    [switch]$SemCodex,
    [switch]$SemAntigravity,
    [switch]$SemProcedure,
    [string]$Perfil = "",
    [string]$NomeServidorMcp = "mcp-sql-ceosoftware",
    [string]$VersaoPython = "3.13.14"
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if ($VersaoPython -notmatch '^3\.\d+\.\d+$') { Write-Host "ERRO: -VersaoPython invalida (ex.: 3.13.14)." -ForegroundColor Red; exit 1 }
# Perfil: mesma regra de mcpsql/configuracao.py (PERFIL_VALIDO)
$Perfil = "$Perfil".Trim().ToLowerInvariant()
if ($Perfil -and ($Perfil -cnotmatch '^[a-z0-9][a-z0-9_-]{0,23}$' -or $Perfil -eq "padrao")) {
    Write-Host "ERRO: -Perfil invalido. Use ate 24 letras minusculas, numeros, '-' ou '_' (ex.: matriz)." -ForegroundColor Red
    exit 1
}
$nomeMcpBase = $NomeServidorMcp                 # prefixo do nome nos aplicativos: <base>-<perfil>
$nomeMcpExplicito = $PSBoundParameters.ContainsKey("NomeServidorMcp") -and $Perfil
# Python 3.12+ exige Windows 10 / Server 2016. Em Windows 8.1 / Server 2012 R2 (TS antigos) usa o 3.11,
# ultima versao que roda neles e ainda atende as dependencias (mcp exige 3.10+)
if (-not $PSBoundParameters.ContainsKey("VersaoPython") -and [Environment]::OSVersion.Version.Major -lt 10) {
    $VersaoPython = "3.11.9"
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$scriptServidor = Join-Path $PSScriptRoot "servidor_sql.py"
# Pasta da configuracao deste usuario (config*.json): onde ficam os perfis ja configurados
$pastaConfig = Join-Path $env:LOCALAPPDATA "CEOSoftware\mcp-sql"
$cslogin = "C:\CEOSoftware\CSLogin.xml"
# Pasta da CEOSoftware para o mcp, comum a todos os usuarios da maquina/TS:
#   instalacao.json     servidor e banco informados pelo analista (sem senha), pre-preenche o formulario
#                       dos outros usuarios; so quem gravou (e administradores) altera, os demais so leem
#   Logs\mcp-sql_<usuario>.log   logs de acesso, um por usuario (mesmo caminho de mcpsql/servidor.py)
#   Logs\instalacoes.log         historico de instalacoes e desinstalacoes (os usuarios so acrescentam linhas)
$pastaMcp = "C:\CEOSoftware\mcp-ceosoftware"
$pastaLogs = Join-Path $pastaMcp "Logs"
$arquivoHistorico = Join-Path $pastaLogs "instalacoes.log"
# Historico: SYSTEM e Administradores com Controle total; Usuarios (e o dono, via OWNER RIGHTS) so acrescentam
$aclHistorico = @("*S-1-5-18:(F)", "*S-1-5-32-544:(F)", "*S-1-5-32-545:(AD,RA,S)", "*S-1-3-4:(RA,S)")
# Dados do historico, completados ao longo da instalacao
$script:aplicativos = @()
$script:avisos = 0
$script:driver = ""
$script:evento = $(if ($SomenteConfigurar) { "reconfiguracao" } else { "instalacao" })
$usuarioWindows = "$env:USERDOMAIN\$env:USERNAME"

function Set-Perfil([string]$p) {
    <#
    .SYNOPSIS
    Define o perfil desta execucao e as variaveis que dependem dele (nome nos aplicativos, arquivos, opcoes).
    .PARAMETER p
    Nome do perfil; vazio = perfil sem nome das instalacoes anteriores a 26.12.16 rev. 2 (config.json).
    #>
    $script:Perfil = $p
    $script:NomeServidorMcp = $(if ($p -and -not $nomeMcpExplicito) { "$nomeMcpBase-$p" } else { $nomeMcpBase })
    $script:sufixoPerfil = $(if ($p) { "_$p" } else { "" })
    $script:nomePerfil = $(if ($p) { $p } else { "padrao" })
    $script:opcaoPerfil = $(if ($p) { " -Perfil $p" } else { "" })        # para as mensagens com comandos
    $script:opcaoPerfilPy = $(if ($p) { " --perfil $p" } else { "" })     # idem, para o configurar.py
    # Argumentos do servidor nos aplicativos de IA: o perfil escolhe a configuracao (config_<perfil>.json)
    $script:argsServidor = @($scriptServidor) + $(if ($p) { @("--perfil", $p) } else { @() })
    $script:arquivoInstalacao = Join-Path $pastaMcp "instalacao$($script:sufixoPerfil).json"
    # Local usado ate a versao 26.12.14 rev. 1, e alternativa quando a pasta comum nao pode ser usada
    $script:arquivoInstalacaoLocal = Join-Path $PSScriptRoot "instalacao$($script:sufixoPerfil).json"
    # Nome usado pelo prototipo: removido para nao ficar o mesmo servidor registrado duas vezes
    $script:nomesAntigos = @("sqlserver-ceosoftware" | Where-Object { $_ -ne $script:NomeServidorMcp })
}

function Get-PerfisExistentes {
    <#
    .SYNOPSIS
    Perfis ja configurados por este usuario: nomes dos config_<nome>.json, e "" para o config.json sem nome.
    #>
    $lista = @()
    if (Test-Path -LiteralPath (Join-Path $pastaConfig "config.json")) { $lista += "" }
    $lista += @(Get-ChildItem -LiteralPath $pastaConfig -Filter "config_*.json" -File -ErrorAction SilentlyContinue |
        ForEach-Object { $_.BaseName.Substring(7) } | Where-Object { $_ -cmatch '^[a-z0-9][a-z0-9_-]{0,23}$' } |
        Sort-Object)
    return ,$lista
}

function Format-Perfil([string]$p) {
    <#
    .SYNOPSIS
    'nome (mcp-sql-ceosoftware-nome)' para as mensagens; o perfil sem nome aparece como 'sem nome'.
    #>
    if ($p) { return "$p ($nomeMcpBase-$p)" }
    return "sem nome ($nomeMcpBase)"
}

function Read-NomePerfil([string]$titulo, [string[]]$usados, [switch]$PermitirExistente) {
    <#
    .SYNOPSIS
    Pede o nome de um perfil no console ate ser valido.
    .PARAMETER usados
    Nomes que nao podem ser repetidos (perfis ja existentes e os ja digitados nesta instalacao).
    .PARAMETER PermitirExistente
    Aceita um nome de `usados` (reconfigurar um perfil que ja existe).
    #>
    do {
        $nome = (Read-Host $titulo).Trim().ToLowerInvariant()
        $erro = $null
        if ($nome -cnotmatch '^[a-z0-9][a-z0-9_-]{0,23}$') {
            $erro = "Nome invalido: ate 24 letras minusculas, numeros, '-' ou '_', comecando com letra ou numero (ex.: matriz)."
        } elseif ($nome -eq "padrao") { $erro = "'padrao' e reservado; escolha outro nome." }
        elseif (-not $PermitirExistente -and $usados -contains $nome) { $erro = "Ja existe um perfil com esse nome." }
        if ($erro) { Write-Host $erro -ForegroundColor Yellow }
    } while ($erro)
    Write-Host "  -> registrado nos aplicativos como '$nomeMcpBase-$nome'" -ForegroundColor DarkGray
    return $nome
}

Set-Perfil $Perfil

# Mesmas regras de mcpsql/configuracao.py (SERVIDOR_VALIDO e BANCO_VALIDO)
$regexServidor = '^[\w.\-()]+(\\[\w.\-$]+)?(,\d{1,5})?$'
$regexBanco = '^[\w\- ]+$'

function Test-Base([string]$servidor, [string]$banco) {
    <#
    .SYNOPSIS
    Valida o nome do servidor SQL e do banco com as mesmas regras do configurar.py.
    .DESCRIPTION
    Impede caracteres que permitiriam injetar atributos na connection string (';', '}', '=').
    .PARAMETER servidor
    Nome do servidor: SERVIDOR, SERVIDOR\INSTANCIA, IP ou IP,porta.
    .PARAMETER banco
    Nome do banco de dados do ERP.
    .OUTPUTS
    Mensagem de erro para o analista, ou $null quando os dois valores sao validos.
    #>
    if (-not $servidor) { return "Informe o nome do servidor SQL." }
    if ($servidor.Length -gt 128 -or $servidor -notmatch $regexServidor) {
        return "Nome do servidor inválido. Exemplos: SERVIDOR, SERVIDOR\INSTANCIA, 192.168.0.10,1433."
    }
    if (-not $banco) { return "Informe o nome do banco de dados." }
    if ($banco.Length -gt 128 -or $banco -notmatch $regexBanco) {
        return "Nome do banco inválido: use letras, números, _, - e espaço."
    }
    return $null
}

function Get-BasesCsLogin {
    <#
    .SYNOPSIS
    Le as bases SQL Server do CSLogin.xml do ERP para o autocompletar do formulario.
    .DESCRIPTION
    Ignora bases de outros tipos e nomes invalidos. Sem arquivo ou com XML invalido, devolve lista vazia.
    O XML e lido sem resolver entidades externas.
    .OUTPUTS
    Lista de objetos com as propriedades Servidor e Banco.
    #>
    $bases = @()
    if (Test-Path -LiteralPath $cslogin) {
        try {
            $xml = New-Object System.Xml.XmlDocument
            $xml.XmlResolver = $null
            $xml.Load($cslogin)
            foreach ($c in $xml.SelectNodes("//Configuracao")) {
                $tipo = "$($c.TipoBanco)".Trim().ToUpper()
                $s = "$($c.NomeServidor)".Trim()
                $b = "$($c.NomeBanco)".Trim()
                if (($tipo -eq "" -or $tipo -like "*SQL*" -or $tipo -eq "MSDE") -and -not (Test-Base $s $b)) {
                    $bases += [PSCustomObject]@{ Servidor = $s; Banco = $b }
                }
            }
        } catch { }
    }
    return $bases
}

function Find-ClaudeCode {
    <#
    .SYNOPSIS
    Acha o executavel do Claude Code: PATH, instalador nativo (~\.local\bin) ou o que vem dentro da
    extensao do VS Code (e do Insiders, Cursor e Windsurf), para quem usa o Claude Code so pelo editor.
    Todos gravam no mesmo ~\.claude.json, entao qualquer um deles serve para o "mcp add".
    #>
    $cmd = Get-Command claude -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd }
    if (Test-Path "$env:USERPROFILE\.local\bin\claude.exe") { return Get-Command "$env:USERPROFILE\.local\bin\claude.exe" }
    $extensao = foreach ($editor in ".vscode", ".vscode-insiders", ".cursor", ".windsurf") {
        Get-ChildItem "$env:USERPROFILE\$editor\extensions\anthropic.claude-code-*\resources\native-binary\claude.exe" -ErrorAction SilentlyContinue
    }
    $maisNovo = $extensao | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($maisNovo) { return Get-Command $maisNovo.FullName }
    return $null
}

function Protect-Item([string]$caminho, [string[]]$regras) {
    <#
    .SYNOPSIS
    Corta a heranca de permissoes de um arquivo ou pasta da pasta comum e aplica so as regras dadas.
    .DESCRIPTION
    Sem isso, quem tem Controle total em C:\CEOSoftware (comum em TS) herdaria Controle total sobre os logs
    de acesso e o historico de todos os usuarios. So age em item que ainda herda permissoes: item ja
    protegido (por este instalador ou ajustado pelo administrador) nao e alterado. Se nao for possivel
    ler as permissoes do item (sem direito de leitura), tambem nao mexe.
    .PARAMETER caminho
    Arquivo ou pasta.
    .PARAMETER regras
    Regras no formato do icacls /grant, com SIDs (funciona em Windows de qualquer idioma).
    .OUTPUTS
    $false so quando tentou aplicar e o icacls falhou.
    #>
    try {
        if ((Get-Acl -LiteralPath $caminho).AreAccessRulesProtected) { return $true }
    } catch {
        return $true
    }
    $ErrorActionPreference = "Continue"
    icacls $caminho /inheritance:r /grant:r @regras *> $null
    return ($LASTEXITCODE -eq 0)
}

function Protect-PastaComum {
    <#
    .SYNOPSIS
    Aplica as permissoes da pasta comum: C:\CEOSoftware\mcp-ceosoftware, Logs, instalacoes.log e logs de acesso.
    .DESCRIPTION
    SIDs: SYSTEM = S-1-5-18, Administradores = S-1-5-32-544, Usuarios = S-1-5-32-545,
    CREATOR OWNER = S-1-3-0, OWNER RIGHTS = S-1-3-4.
      mcp-ceosoftware  Usuarios: listar, criar arquivo e pasta (instalacao.json, licenca .key e Logs);
                       arquivos criados nela: Usuarios leem, quem criou tem Controle total.
      Logs             Usuarios: so criar arquivos; cada um tem Controle total so do arquivo que criou.
      instalacoes.log  Usuarios: so acrescentar linhas (nao leem, nao alteram, nao apagam).
      mcp-sql_*.log    o dono do arquivo, Administradores e SYSTEM.
    Em todos, SYSTEM e Administradores tem Controle total. OWNER RIGHTS limita o dono das pastas e do
    historico (quem rodou o instalador primeiro) aos mesmos direitos dos outros usuarios: sem ele, o dono
    poderia mudar as permissoes e apagar os logs dos colegas.
    Os arquivos sao protegidos ANTES das pastas: ao cortar a heranca de uma pasta, os arquivos que ainda
    herdam perdem o acesso herdado, inclusive o do proprio dono.
    .OUTPUTS
    Lista dos itens em que nao foi possivel aplicar as permissoes (vazia quando deu certo).
    #>
    $falhas = @()
    foreach ($log in @(Get-ChildItem -LiteralPath $pastaLogs -File -Filter "mcp-sql_*.log*" -ErrorAction SilentlyContinue)) {
        try {
            $dono = (Get-Acl -LiteralPath $log.FullName).GetOwner([Security.Principal.SecurityIdentifier]).Value
        } catch {
            continue  # log de outro usuario sem direito de leitura: ja estava protegido
        }
        if (-not (Protect-Item $log.FullName @("*S-1-5-18:(F)", "*S-1-5-32-544:(F)", "*${dono}:(F)"))) { $falhas += $log.FullName }
    }
    if ((Test-Path -LiteralPath $arquivoHistorico) -and -not (Protect-Item $arquivoHistorico $aclHistorico)) { $falhas += $arquivoHistorico }
    if (-not (Protect-Item $pastaLogs @("*S-1-5-18:(OI)(CI)(F)", "*S-1-5-32-544:(OI)(CI)(F)", "*S-1-5-32-545:(WD,AD,X,RA,S)",
            "*S-1-3-0:(OI)(IO)(F)", "*S-1-3-4:(WD,AD,X,RA,S)"))) { $falhas += $pastaLogs }
    # Arquivos criados na pasta (ex.: a licenca .key copiada pelo analista) ficam legiveis pelos Usuarios e
    # alteraveis so por quem os criou; instalacao.json e Logs recebem permissoes proprias, sem heranca.
    if (-not (Protect-Item $pastaMcp @("*S-1-5-18:(OI)(CI)(F)", "*S-1-5-32-544:(OI)(CI)(F)", "*S-1-5-32-545:(RX,WD,AD)",
            "*S-1-5-32-545:(OI)(IO)(RX)", "*S-1-3-0:(OI)(IO)(F)", "*S-1-3-4:(RX,WD,AD)"))) { $falhas += $pastaMcp }
    return ,$falhas
}

function Initialize-PastaLogs {
    <#
    .SYNOPSIS
    Cria C:\CEOSoftware\mcp-ceosoftware\Logs, aplica as permissoes (Protect-PastaComum) e confere se este
    usuario consegue gravar nela.
    .DESCRIPTION
    Nao precisa de administrador quando o usuario pode criar pastas em C:\CEOSoftware. Cada usuario do TS
    grava o proprio log de acesso, sem ler nem alterar o log dos colegas. Se as permissoes nao puderem ser
    aplicadas, avisa e mostra o comando para o administrador.
    .OUTPUTS
    $true quando a gravacao funciona; senao $false (o servidor usa a pasta da configuracao do usuario).
    #>
    try {
        New-Item -ItemType Directory -Force -Path $pastaLogs -ErrorAction Stop | Out-Null
    } catch {
        return $false
    }
    $falhas = Protect-PastaComum
    if ($falhas.Count -gt 0) {
        Write-Host "AVISO: nao foi possivel restringir as permissoes de: $($falhas -join ', ')." -ForegroundColor Yellow
        Write-Host "Quem tem Controle total em C:\CEOSoftware pode alterar esses logs. Peca ao administrador para aplicar" -ForegroundColor Yellow
        Write-Host "os comandos da secao 'Pasta comum' do README.md (uma vez, como administrador)." -ForegroundColor Yellow
        $script:avisos++
    }
    $teste = Join-Path $pastaLogs ("gravacao_" + [guid]::NewGuid().ToString("N") + ".tmp")
    try {
        [System.IO.File]::WriteAllText($teste, "teste")
        Remove-Item -LiteralPath $teste -Force -Confirm:$false
        return $true
    } catch {
        return $false
    }
}

function Copy-Licenca([string]$origem) {
    <#
    .SYNOPSIS
    Copia a licenca (.key do CSLicenca) para C:\CEOSoftware\mcp-ceosoftware, legivel por todos os usuarios.
    .DESCRIPTION
    Aceita so licenca do CSAgente do tipo Anthropic/OpenAI/Google (a que libera o MCP). Quando o arquivo e
    novo, corta a heranca: quem copiou, Administradores e SYSTEM tem Controle total; Usuarios leem e alteram
    o conteudo (o MCP de qualquer usuario regrava o .key com a licenca atualizada que a CSAPI devolve), sem
    apagar, renomear nem mudar permissoes. Sem isso, numa pasta comum criada por versao anterior, os outros
    usuarios do TS nao conseguiriam ler a licenca.
    A licenca so vale depois de validada na CSAPI (o servidor MCP e o configurar.py fazem isso).
    .PARAMETER origem
    Caminho do arquivo .key.
    .OUTPUTS
    $true se a licenca ficou na pasta comum.
    #>
    # Tira das pontas espacos e aspas que sobram ao copiar o comando (aspas curvas de Word/e-mail ou a
    # aspa que entra no caminho quando ele termina em \"). Caminho ainda invalido cai na mensagem abaixo.
    $origem = $origem.Trim().Trim([char[]]@('"', "'", [char]0x201C, [char]0x201D, [char]0x2018, [char]0x2019)).Trim()
    try {
        $existe = Test-Path -LiteralPath $origem -PathType Leaf -ErrorAction Stop
    } catch {
        $existe = $false
    }
    if (-not $existe -or [IO.Path]::GetExtension($origem) -ne ".key") {
        Write-Host "ERRO: licenca nao encontrada (informe o arquivo .key gerado pelo CSLicenca): $origem" -ForegroundColor Red
        return $false
    }
    try {
        $doc = Get-Content -LiteralPath $origem -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        $doc = $null
    }
    if (-not $doc -or $doc.aplicativo -ne "CSAgente" -or $doc.tipo_licenca -ne "Anthropic/OpenAI/Google" -or -not $doc.token) {
        Write-Host "ERRO: $origem nao e uma licenca do CSAgente do tipo Anthropic/OpenAI/Google (a que libera o MCP)." -ForegroundColor Red
        return $false
    }
    $destino = Join-Path $pastaMcp ([IO.Path]::GetFileName($origem))
    if ((Resolve-Path -LiteralPath $origem).Path -eq $destino) {
        Write-Host "Licenca ja esta na pasta comum: $destino" -ForegroundColor Green
        return $true
    }
    $existia = Test-Path -LiteralPath $destino
    try {
        New-Item -ItemType Directory -Force -Path $pastaMcp -ErrorAction Stop | Out-Null
        Copy-Item -LiteralPath $origem -Destination $destino -Force -ErrorAction Stop
    } catch {
        Write-Host "ERRO: nao foi possivel copiar a licenca para $destino ($($_.Exception.Message))." -ForegroundColor Red
        Write-Host "Se o arquivo ja existe e foi copiado por outro usuario, peca a ele ou ao administrador para substitui-lo." -ForegroundColor Yellow
        return $false
    }
    if (-not $existia) {
        $eu = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        $ErrorActionPreference = "Continue"
        icacls $destino /inheritance:r /grant:r "*${eu}:(F)" "*S-1-5-32-544:(F)" "*S-1-5-18:(F)" "*S-1-5-32-545:(R,W)" *> $null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "AVISO: nao foi possivel liberar a leitura da licenca para os outros usuarios (icacls codigo $LASTEXITCODE)." -ForegroundColor Yellow
            $script:avisos++
        }
        $ErrorActionPreference = "Stop"
    }
    Write-Host "Licenca copiada para $destino" -ForegroundColor Green
    return $true
}

function Copy-PerguntasProntas {
    <#
    .SYNOPSIS
    Copia as perguntas prontas do pacote (mcpsql\perguntas_padrao.json) para a pasta comum (perguntas.json).
    .DESCRIPTION
    So copia quando o arquivo da pasta comum nao existe, e invalido ou tem versao menor que a do pacote (a CSAPI
    pode ja ter trazido uma lista mais nova). O grupo Usuarios recebe (R,W), como nos .key: o MCP de qualquer usuario
    regrava o arquivo quando a CEOSoftware publica uma lista nova (sem apagar, renomear ou mudar permissoes).
    #>
    $origem = Join-Path $PSScriptRoot "mcpsql\perguntas_padrao.json"
    $destino = Join-Path $pastaMcp "perguntas.json"
    if (-not (Test-Path -LiteralPath $origem)) { return }
    $versaoPacote = 0
    $versaoAtual = 0
    try { $versaoPacote = [int](Get-Content -LiteralPath $origem -Raw -Encoding UTF8 | ConvertFrom-Json).versao } catch { return }
    $existia = Test-Path -LiteralPath $destino
    if ($existia) {
        try { $versaoAtual = [int](Get-Content -LiteralPath $destino -Raw -Encoding UTF8 | ConvertFrom-Json).versao } catch { $versaoAtual = 0 }
    }
    if ($versaoAtual -ge $versaoPacote) {
        Write-Host "Perguntas prontas: versao $versaoAtual em $destino" -ForegroundColor Green
    } else {
        try {
            # WriteAllBytes troca o conteudo e mantem as permissoes do arquivo que ja existia
            [IO.File]::WriteAllBytes($destino, [IO.File]::ReadAllBytes($origem))
            Write-Host "Perguntas prontas: versao $versaoPacote copiada para $destino" -ForegroundColor Green
        } catch {
            Write-Host "AVISO: nao foi possivel copiar as perguntas prontas para $destino ($($_.Exception.Message)). Vale a lista do pacote." -ForegroundColor Yellow
            return
        }
    }
    if (-not $existia) {
        $eu = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        $ErrorActionPreference = "Continue"
        icacls $destino /inheritance:r /grant:r "*${eu}:(F)" "*S-1-5-32-544:(F)" "*S-1-5-18:(F)" "*S-1-5-32-545:(R,W)" *> $null
        $ErrorActionPreference = "Stop"
    } elseif (-not (Test-UsuariosAlteram $destino)) {
        $ErrorActionPreference = "Continue"
        icacls $destino /grant "*S-1-5-32-545:(R,W)" *> $null
        $ok = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = "Stop"
        if (-not $ok) {
            Write-Host "AVISO: as perguntas prontas nao se atualizam sozinhas para os outros usuarios desta maquina." -ForegroundColor Yellow
            Write-Host "Rode o instalador com o usuario que instalou primeiro (ou como administrador) para liberar." -ForegroundColor Yellow
            $script:avisos++
        }
    }
}

function Test-UsuariosAlteram([string]$caminho) {
    <#
    .SYNOPSIS
    Indica se o grupo Usuarios ja pode alterar o conteudo do arquivo (permissao de gravar dados).
    .OUTPUTS
    $true quando ha uma regra de permitir com WriteData para Usuarios (S-1-5-32-545); $true tambem quando nao
    e possivel ler as permissoes (nada a fazer).
    #>
    try {
        $regras = (Get-Acl -LiteralPath $caminho).Access
    } catch {
        return $true
    }
    foreach ($r in $regras) {
        try {
            $sid = $r.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
        } catch {
            continue
        }
        if ($sid -eq "S-1-5-32-545" -and $r.AccessControlType -eq "Allow" -and
            ($r.FileSystemRights -band [Security.AccessControl.FileSystemRights]::WriteData)) { return $true }
    }
    return $false
}

function Grant-AtualizacaoLicencas {
    <#
    .SYNOPSIS
    Libera a atualizacao automatica das licencas: Usuarios passam a alterar o conteudo dos .key da pasta comum.
    .DESCRIPTION
    Cada gravacao no CSLicenca gera um token novo; a CSAPI devolve o token atual a quem apresenta o anterior,
    e o MCP do usuario regrava o .key. Para isso o grupo Usuarios precisa gravar dados no arquivo (R,W: nao
    apaga, nao renomeia, nao muda permissoes). Licencas copiadas por versao anterior so davam leitura.
    So quem copiou a licenca ou um administrador consegue mudar a permissao; para os outros, so avisa.
    #>
    foreach ($k in @(Get-ChildItem -LiteralPath $pastaMcp -Filter "*.key" -File -ErrorAction SilentlyContinue)) {
        if (Test-UsuariosAlteram $k.FullName) { continue }
        $ErrorActionPreference = "Continue"
        icacls $k.FullName /grant "*S-1-5-32-545:(R,W)" *> $null
        $ok = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = "Stop"
        if ($ok) {
            Write-Host "Licenca $($k.Name): atualizacao automatica liberada para os usuarios." -ForegroundColor Green
        } else {
            Write-Host "AVISO: a licenca $($k.Name) nao se atualiza sozinha para os usuarios desta maquina." -ForegroundColor Yellow
            Write-Host "Rode o instalador com o usuario que copiou a licenca (ou como administrador) para liberar." -ForegroundColor Yellow
            $script:avisos++
        }
    }
}

function Add-Historico([string]$evento, [string]$resultado, [string]$detalhe = "") {
    <#
    .SYNOPSIS
    Acrescenta uma linha ao historico de instalacoes (C:\CEOSoftware\mcp-ceosoftware\Logs\instalacoes.log).
    .DESCRIPTION
    Formato: "data evento resultado {json}", com usuario do Windows, computador, versao, pasta do
    programa, servidor/banco, driver ODBC, aplicativos registrados e detalhe (motivo da falha).
    Abre o arquivo so para ACRESCENTAR (FileSystemRights.AppendData). Quem cria o arquivo libera para o
    grupo Usuarios apenas acrescentar linhas: os outros usuarios do TS registram as instalacoes deles,
    mas nao apagam nem alteram o historico. Nunca interrompe a instalacao: falha so gera aviso.
    .PARAMETER evento
    "instalacao" ou "desinstalacao".
    .PARAMETER resultado
    Ex.: concluida, concluida_com_avisos, falha, cancelada.
    .PARAMETER detalhe
    Motivo da falha ou observacao.
    #>
    try {
        $dados = [ordered]@{
            usuario     = $usuarioWindows
            computador  = $env:COMPUTERNAME
            versao      = $versao
            pasta       = "$PSScriptRoot"
            perfil      = $nomePerfil
            servidor    = "$Servidor"
            banco       = "$Banco"
            driver      = $script:driver
            aplicativos = ($script:aplicativos -join ", ")
            detalhe     = $detalhe
        }
        $linha = "$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) $evento $resultado $($dados | ConvertTo-Json -Compress)"
        New-Item -ItemType Directory -Force -Path $pastaLogs -ErrorAction Stop | Out-Null
        $novo = -not (Test-Path -LiteralPath $arquivoHistorico)
        $fs = New-Object System.IO.FileStream($arquivoHistorico, [IO.FileMode]::Append,
            [Security.AccessControl.FileSystemRights]::AppendData, [IO.FileShare]::ReadWrite, 4096, [IO.FileOptions]::None)
        try {
            $bytes = [System.Text.UTF8Encoding]::new($false).GetBytes($linha + "`r`n")
            $fs.Write($bytes, 0, $bytes.Length)
        } finally {
            $fs.Dispose()
        }
        if ($novo) {
            [void](Protect-Item $arquivoHistorico $aclHistorico)  # Usuarios (inclusive quem criou): so acrescentar
        }
    } catch {
        Write-Host "AVISO: nao foi possivel registrar no historico $arquivoHistorico ($($_.Exception.Message))." -ForegroundColor DarkGray
    }
}

function Exit-Instalacao([string]$resultado, [string]$motivo) {
    <#
    .SYNOPSIS
    Registra no historico a instalacao interrompida e encerra o script com codigo 1.
    .PARAMETER resultado
    "falha" ou "cancelada".
    .PARAMETER motivo
    Motivo registrado no historico.
    #>
    Add-Historico $script:evento $resultado $motivo
    exit 1
}

function Read-BaseSalva {
    <#
    .SYNOPSIS
    Le o servidor e o banco gravados numa instalacao anterior (instalacao.json).
    .DESCRIPTION
    Usado para pre-preencher o formulario. Procura primeiro na pasta comum (C:\CEOSoftware\mcp-ceosoftware)
    e depois na pasta do programa. Arquivo ausente, invalido ou com valores fora das regras e ignorado.
    .OUTPUTS
    Objeto com servidor, banco, gravado_em e gravado_por, ou $null.
    #>
    foreach ($arquivo in @($arquivoInstalacao, $arquivoInstalacaoLocal)) {
        if (-not (Test-Path -LiteralPath $arquivo)) { continue }
        try {
            $j = Get-Content -LiteralPath $arquivo -Raw -Encoding UTF8 | ConvertFrom-Json
            if (-not (Test-Base "$($j.servidor)" "$($j.banco)")) { return $j }
        } catch { }
    }
    return $null
}

function Save-Base([string]$servidor, [string]$banco) {
    <#
    .SYNOPSIS
    Grava o servidor e o banco informados pelo analista em instalacao.json, na pasta comum.
    .DESCRIPTION
    Nao grava senha. O arquivo pre-preenche o formulario dos proximos usuarios e e a base padrao do
    configurar.py. Quando este instalador cria o arquivo, so o usuario atual, os administradores e o
    SYSTEM podem altera-lo; os demais usuarios so leem. Assim ninguem troca o servidor do arquivo para
    o analista digitar as senhas num servidor falso.
    Se o arquivo comum ja foi gravado por outro usuario, ele e mantido (aviso): esta instalacao usa o
    servidor e o banco informados agora. Se a pasta comum nao puder ser usada, grava na pasta do programa.
    Nenhuma falha de gravacao interrompe a instalacao.
    .PARAMETER servidor
    Nome do servidor SQL ja validado por Test-Base.
    .PARAMETER banco
    Nome do banco ja validado por Test-Base.
    #>
    $dados = [ordered]@{
        servidor     = $servidor
        banco        = $banco
        gravado_em   = (Get-Date).ToString("s")
        gravado_por  = $usuarioWindows
    }
    $json = $dados | ConvertTo-Json
    $existia = Test-Path -LiteralPath $arquivoInstalacao
    try {
        New-Item -ItemType Directory -Force -Path $pastaMcp -ErrorAction Stop | Out-Null
        [System.IO.File]::WriteAllText($arquivoInstalacao, $json, [System.Text.UTF8Encoding]::new($false))
        if (-not $existia) {
            # Sem heranca: usuario atual, Administradores e SYSTEM alteram; Usuarios so leem
            $eu = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
            $ErrorActionPreference = "Continue"
            icacls $arquivoInstalacao /inheritance:r /grant:r "*${eu}:(F)" "*S-1-5-32-544:(F)" "*S-1-5-18:(F)" "*S-1-5-32-545:(R)" *> $null
            if ($LASTEXITCODE -ne 0) {
                Write-Host "AVISO: nao foi possivel restringir a alteracao de $arquivoInstalacao (icacls codigo $LASTEXITCODE)." -ForegroundColor Yellow
                $script:avisos++
            }
            $ErrorActionPreference = "Stop"
        }
        Write-Host "Servidor e banco gravados em $arquivoInstalacao" -ForegroundColor Green
        return
    } catch {
        $motivo = $_.Exception.Message
    }
    if ($existia) {
        $atual = Read-BaseSalva
        $dono = if ($atual -and $atual.gravado_por) { " por $($atual.gravado_por)" } else { "" }
        Write-Host "AVISO: $arquivoInstalacao foi gravado$dono e so ele ou um administrador pode altera-lo." -ForegroundColor Yellow
        Write-Host "Esta instalacao usa normalmente $servidor - $banco; o arquivo comum foi mantido." -ForegroundColor Yellow
        return
    }
    try {
        [System.IO.File]::WriteAllText($arquivoInstalacaoLocal, $json, [System.Text.UTF8Encoding]::new($false))
        Write-Host "AVISO: sem permissao em $pastaMcp ($motivo); servidor e banco gravados em $arquivoInstalacaoLocal" -ForegroundColor Yellow
    } catch {
        Write-Host "AVISO: nao foi possivel gravar o servidor e o banco ($($_.Exception.Message)). A instalacao continua." -ForegroundColor Yellow
    }
}

function Show-FormularioBase([string]$servidorInicial, [string]$bancoInicial) {
    <#
    .SYNOPSIS
    Abre o formulario em que o analista informa o servidor SQL e o banco de dados.
    .DESCRIPTION
    Os campos tem autocompletar a partir do CSLogin.xml (bancos filtrados pelo servidor digitado).
    Exige confirmar que o Windows esta com o usuario que vai usar a IA, porque a senha
    cifrada (DPAPI) so abre para ele. Valida com Test-Base antes de fechar; com erro, o formulario continua aberto.
    .PARAMETER servidorInicial
    Valor inicial do campo Servidor SQL (instalacao anterior ou CSLogin.xml).
    .PARAMETER bancoInicial
    Valor inicial do campo Banco de dados.
    .OUTPUTS
    Objeto com Servidor e Banco (sem espacos nas pontas), ou $null se o analista cancelar.
    #>
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()
    $bases = @(Get-BasesCsLogin)

    $form = New-Object System.Windows.Forms.Form
    $form.Text = "MCP SQL Server - Instalação" + $(if ($Perfil) { " (perfil $Perfil)" } else { "" })
    $form.StartPosition = "CenterScreen"
    $form.FormBorderStyle = "FixedDialog"
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    $form.TopMost = $true
    $form.Font = New-Object System.Drawing.Font("Segoe UI", 9)
    $form.ClientSize = New-Object System.Drawing.Size(480, 330)

    $titulo = New-Object System.Windows.Forms.Label
    $titulo.Text = "Banco de dados do ERP que a IA vai consultar (somente leitura)"
    $titulo.Font = New-Object System.Drawing.Font("Segoe UI", 10, [System.Drawing.FontStyle]::Bold)
    $titulo.SetBounds(16, 14, 450, 22)
    $form.Controls.Add($titulo)

    $lblServidor = New-Object System.Windows.Forms.Label
    $lblServidor.Text = "Servidor SQL:"
    $lblServidor.SetBounds(16, 50, 450, 18)
    $form.Controls.Add($lblServidor)

    $txtServidor = New-Object System.Windows.Forms.TextBox
    $txtServidor.SetBounds(16, 70, 448, 24)
    $txtServidor.Text = $servidorInicial
    $txtServidor.AutoCompleteMode = "SuggestAppend"
    $txtServidor.AutoCompleteSource = "CustomSource"
    $listaServidores = New-Object System.Windows.Forms.AutoCompleteStringCollection
    $nomesServidores = @($bases | ForEach-Object { $_.Servidor } | Sort-Object -Unique)
    if ($nomesServidores.Count -gt 0) { $listaServidores.AddRange([string[]]$nomesServidores) }
    $txtServidor.AutoCompleteCustomSource = $listaServidores
    $form.Controls.Add($txtServidor)

    $dica = New-Object System.Windows.Forms.Label
    $dica.Text = "Ex.: SERVIDOR, SERVIDOR\INSTANCIA ou 192.168.0.10,1433"
    $dica.ForeColor = [System.Drawing.Color]::DimGray
    $dica.SetBounds(16, 96, 450, 18)
    $form.Controls.Add($dica)

    $lblBanco = New-Object System.Windows.Forms.Label
    $lblBanco.Text = "Banco de dados:"
    $lblBanco.SetBounds(16, 124, 450, 18)
    $form.Controls.Add($lblBanco)

    $txtBanco = New-Object System.Windows.Forms.TextBox
    $txtBanco.SetBounds(16, 144, 448, 24)
    $txtBanco.Text = $bancoInicial
    $txtBanco.AutoCompleteMode = "SuggestAppend"
    $txtBanco.AutoCompleteSource = "CustomSource"
    $form.Controls.Add($txtBanco)

    # Sugestoes de banco: as do servidor digitado (todas, se o servidor nao estiver no CSLogin.xml)
    $atualizarBancos = {
        $s = $txtServidor.Text.Trim()
        $doServidor = @($bases | Where-Object { $_.Servidor -ieq $s })
        if ($doServidor.Count -eq 0) { $doServidor = $bases }
        $lista = New-Object System.Windows.Forms.AutoCompleteStringCollection
        $nomes = @($doServidor | ForEach-Object { $_.Banco } | Sort-Object -Unique)
        if ($nomes.Count -gt 0) { $lista.AddRange([string[]]$nomes) }
        $txtBanco.AutoCompleteCustomSource = $lista
    }
    & $atualizarBancos
    $txtServidor.Add_TextChanged($atualizarBancos)

    $lblOrigem = New-Object System.Windows.Forms.Label
    $lblOrigem.ForeColor = [System.Drawing.Color]::DimGray
    $lblOrigem.SetBounds(16, 172, 450, 18)
    $lblOrigem.Text = $(if ($bases.Count -gt 0) { "Sugestões do CSLogin.xml do ERP: $($bases.Count) base(s)." } else { "CSLogin.xml do ERP não encontrado: digite os nomes." })
    $form.Controls.Add($lblOrigem)

    $chkUsuario = New-Object System.Windows.Forms.CheckBox
    $chkUsuario.Text = "Confirmo que o Windows está com o usuário que vai usar a IA (Claude, Codex ou Antigravity) nesta máquina: $usuarioWindows (a configuração e a senha cifrada valem só para ele)."
    $chkUsuario.SetBounds(16, 204, 448, 54)
    $form.Controls.Add($chkUsuario)

    $btnOk = New-Object System.Windows.Forms.Button
    $btnOk.Text = "Continuar"
    $btnOk.SetBounds(278, 284, 90, 30)
    $btnOk.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $form.Controls.Add($btnOk)
    $form.AcceptButton = $btnOk

    $btnCancelar = New-Object System.Windows.Forms.Button
    $btnCancelar.Text = "Cancelar"
    $btnCancelar.SetBounds(374, 284, 90, 30)
    $btnCancelar.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
    $form.Controls.Add($btnCancelar)
    $form.CancelButton = $btnCancelar

    # Valida antes de fechar; com erro, o formulario continua aberto
    $btnOk.Add_Click({
        $txtServidor.Text = $txtServidor.Text.Trim()
        $txtBanco.Text = $txtBanco.Text.Trim()
        $erro = Test-Base $txtServidor.Text $txtBanco.Text
        if (-not $erro -and -not $chkUsuario.Checked) {
            $erro = "Confirme o usuário do Windows. Se não for o usuário que vai usar a IA, cancele, entre no Windows com ele e rode o instalador de novo."
        }
        if ($erro) {
            [System.Windows.Forms.MessageBox]::Show($form, $erro, "Verifique os dados", "OK", "Warning") | Out-Null
            $form.DialogResult = [System.Windows.Forms.DialogResult]::None
        }
    })

    try {
        if ($form.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            return [PSCustomObject]@{ Servidor = $txtServidor.Text; Banco = $txtBanco.Text }
        }
        return $null
    } finally {
        $form.Dispose()
    }
}

# Versao do mcp-sql (version.py), exibida no inicio
$versao = "?"
$arquivoVersao = Join-Path $PSScriptRoot "version.py"
if (Test-Path -LiteralPath $arquivoVersao) {
    $m = Select-String -LiteralPath $arquivoVersao -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1
    if ($m) { $versao = $m.Matches[0].Groups[1].Value }
}

Write-Host "=== Instalacao do MCP SQL Server (somente leitura) - versao $versao ===" -ForegroundColor Cyan
Write-Host "Pasta:   $PSScriptRoot"
Write-Host "Usuario: $usuarioWindows (a configuracao vale so para este usuario do Windows)"

# Pasta comum (C:\CEOSoftware\mcp-ceosoftware): antes do formulario, que grava nela o instalacao.json
$logsCentral = Initialize-PastaLogs

# Erro nao tratado em qualquer passo: registra no historico e interrompe
trap {
    Add-Historico $script:evento "falha" "$($_.Exception.Message)"
    break
}

# Licenca informada com -Licenca: copiada antes do formulario, para um erro no arquivo aparecer logo
if ($Licenca -and -not (Copy-Licenca $Licenca)) {
    Exit-Instalacao "falha" "licenca nao copiada ($Licenca)"
}

# Perfis: todo perfil novo recebe um nome (mesmo quando e um so), e o nome nos aplicativos e
# "mcp-sql-ceosoftware-<nome>". Os perfis que ja existem nao sao alterados: o instalador pergunta so quantos
# perfis NOVOS instalar (0 = so atualiza o programa). O 1o novo e configurado agora; os demais no final, um de
# cada vez, pelo proprio instalador com -SomenteConfigurar -Perfil <nome>.
$perfisExtras = @()
$somentePrograma = $false
$existentes = Get-PerfisExistentes
if (-not $Perfil -and -not $SomenteConfigurar) {
    Write-Host ""
    Write-Host "Perfis: cada perfil e um servidor/banco do ERP que este usuario vai consultar pela IA, com um nome" -ForegroundColor Cyan
    Write-Host "dado agora (ex.: matriz). Ex.: 3 servidores na rede, cada um com o seu banco = 3 perfis."
    if ($existentes.Count -gt 0) {
        Write-Host "Perfis ja configurados (nao serao alterados): $(($existentes | ForEach-Object { Format-Perfil $_ }) -join ', ')."
        Write-Host "Para reconfigurar um deles: .\instalar.ps1 -SomenteConfigurar -Perfil <nome>" -ForegroundColor DarkGray
        $pergunta, $padrao, $minimo = "Quantos perfis NOVOS serao instalados? [0 = so atualizar o programa]", 0, 0
    } else {
        $pergunta, $padrao, $minimo = "Quantos perfis serao instalados? [1]", 1, 1
    }
    do {
        $resposta = (Read-Host $pergunta).Trim()
        $qtdPerfis = $padrao
        $valido = (-not $resposta) -or ([int]::TryParse($resposta, [ref]$qtdPerfis) -and $qtdPerfis -ge $minimo -and $qtdPerfis -le 10)
        if (-not $valido) { Write-Host "Informe um numero de $minimo a 10." -ForegroundColor Yellow }
    } while (-not $valido)
    if ($qtdPerfis -eq 0) {
        $somentePrograma = $true
        $nomePerfil = "nenhum (so o programa)"   # para o historico de instalacoes
        Write-Host "Nenhum perfil novo: so o programa sera atualizado." -ForegroundColor Green
    } else {
        Write-Host "Nome de cada perfil: ate 24 letras minusculas, numeros, '-' ou '_' (ex.: matriz, filial-sp)."
        $novos = @()
        for ($i = 1; $i -le $qtdPerfis; $i++) {
            $novos += Read-NomePerfil "Nome do perfil $i" (@($existentes) + $novos)
        }
        Set-Perfil $novos[0]
        $perfisExtras = @($novos | Select-Object -Skip 1)
        if ($perfisExtras.Count -gt 0) {
            Write-Host "Perfis novos: $($novos -join ', '). Agora o '$($novos[0])'; os outros no final." -ForegroundColor Green
        }
    }
} elseif (-not $Perfil -and -not ($existentes -contains "")) {
    # -SomenteConfigurar sem -Perfil e sem o perfil sem nome antigo: pergunta qual perfil configurar
    Write-Host ""
    if ($existentes.Count -gt 0) {
        Write-Host "Perfis deste usuario: $(($existentes | ForEach-Object { Format-Perfil $_ }) -join ', ')." -ForegroundColor Cyan
        Write-Host "Informe um deles para reconfigurar, ou um nome novo para criar outro perfil."
    }
    Set-Perfil (Read-NomePerfil "Nome do perfil" $existentes -PermitirExistente)
}
if ($somentePrograma) {
    Write-Host "Perfil:  nenhum novo (perfis mantidos: $(($existentes | ForEach-Object { Format-Perfil $_ }) -join ', '))"
} else {
    Write-Host "Perfil:  $(if ($Perfil) { $Perfil } else { 'sem nome' }) (servidor '$NomeServidorMcp' nos aplicativos de IA)"
}

# So atualizando o programa (nenhum perfil novo): sem formulario
if (-not $somentePrograma) {
    # Servidor e banco: parametros, formulario ou (com -SemFormulario) escolha no console pelo configurar.py
    if ($Servidor -or $Banco) {
        $erro = Test-Base $Servidor $Banco
        if ($erro) { Write-Host "ERRO: $erro" -ForegroundColor Red; Exit-Instalacao "falha" "servidor/banco invalidos" }
    }
    if (($Servidor -and $Banco) -or $SemFormulario) {
        $resposta = Read-Host "Este e o usuario que vai usar a IA nesta maquina? (S/N)"
        if ($resposta -notmatch '^[sS]') {
            Write-Host "Entre no Windows com o usuario correto e rode o instalador novamente." -ForegroundColor Yellow
            Exit-Instalacao "cancelada" "usuario do Windows nao confirmado"
        }
    } else {
        $salva = Read-BaseSalva
        $iniServidor = $(if ($Servidor) { $Servidor } elseif ($salva) { $salva.servidor } else { "" })
        $iniBanco = $(if ($Banco) { $Banco } elseif ($salva) { $salva.banco } else { "" })
        if (-not $salva -and -not $iniServidor) {
            $basesCsLogin = @(Get-BasesCsLogin)
            if ($basesCsLogin.Count -eq 1) { $iniServidor = $basesCsLogin[0].Servidor; $iniBanco = $basesCsLogin[0].Banco }
        }
        $escolha = Show-FormularioBase $iniServidor $iniBanco
        if (-not $escolha) { Write-Host "Instalacao cancelada." -ForegroundColor Yellow; Exit-Instalacao "cancelada" "formulario cancelado" }
        $Servidor = $escolha.Servidor
        $Banco = $escolha.Banco
    }
    if ($Servidor -and $Banco) {
        Write-Host "Base: $Servidor - $Banco" -ForegroundColor Green
        Save-Base $Servidor $Banco
    }
}

function Stop-ClaudeDesktop {
    <#
    .SYNOPSIS
    Encerra o Claude Desktop do usuario atual, para ele recarregar a lista de servidores MCP ao abrir.
    .DESCRIPTION
    Encerra so os processos cujo executavel e o do Claude Desktop: versao da Microsoft Store
    (...\WindowsApps\Claude_*\app\Claude.exe) ou do instalador tradicional (%LOCALAPPDATA%\AnthropicClaude\).
    NAO usa "taskkill /IM claude.exe": o Claude Code (CLI e extensao do VS Code) tambem se chama claude.exe
    e seria encerrado junto, derrubando as sessoes abertas. Tambem so age na sessao do Windows atual,
    sem tocar no Claude Desktop de outros usuarios conectados na mesma maquina.
    .OUTPUTS
    Quantidade de processos encerrados.
    #>
    $sessao = (Get-Process -Id $PID).SessionId
    $processos = @(Get-CimInstance Win32_Process -Filter "Name = 'claude.exe'" -ErrorAction SilentlyContinue |
        Where-Object {
            $_.SessionId -eq $sessao -and $_.ExecutablePath -and (
                $_.ExecutablePath -match '\\WindowsApps\\Claude_[^\\]+\\app\\Claude\.exe$' -or
                $_.ExecutablePath -match '\\AnthropicClaude\\')
        })
    $encerrados = 0
    foreach ($p in $processos) {
        try {
            Stop-Process -Id $p.ProcessId -Force -Confirm:$false -ErrorAction Stop
            $encerrados++
        } catch {
            # processo filho que ja terminou junto com o principal
        }
    }
    return $encerrados
}

function Test-PythonUsavel([string]$exe) {
    <#
    .SYNOPSIS
    Indica se o executavel e um Python 3.10 ou mais novo que funciona.
    .DESCRIPTION
    Recusa o atalho da Microsoft Store (...\WindowsApps\python.exe), que abre a loja em vez de executar.
    .PARAMETER exe
    Caminho do python.exe a testar.
    .OUTPUTS
    $true quando o Python roda e tem a versao minima.
    #>
    if (-not $exe -or -not (Test-Path -LiteralPath $exe) -or $exe -match '\\WindowsApps\\') { return $false }
    $ErrorActionPreference = "Continue"
    $saida = & $exe -c "import sys; print(1 if sys.version_info >= (3, 10) else 0)" 2>$null
    $ErrorActionPreference = "Stop"
    return ($LASTEXITCODE -eq 0 -and "$saida".Trim() -eq "1")
}

function Find-Python {
    <#
    .SYNOPSIS
    Procura um Python 3.10+ utilizavel: lancador py (preferindo 3.13, 3.12, 3.11 e 3.10), PATH e
    instalacoes do proprio usuario.
    .OUTPUTS
    Caminho do python.exe, ou $null se nenhum servir.
    #>
    $candidatos = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        # Preferencia pelas versoes testadas com as dependencias; depois qualquer 3.x que o lancador tiver
        $ErrorActionPreference = "Continue"
        foreach ($v in @("-3.13", "-3.12", "-3.11", "-3.10", "-3")) {
            $candidatos += "$(& py $v -c "import sys; print(sys.executable)" 2>$null)".Trim()
        }
        $ErrorActionPreference = "Stop"
    }
    $candidatos += @(Get-Command python -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    $candidatos += @(Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
    # Registro das instalacoes oficiais (PEP 514): acha o Python instalado fora da pasta padrao
    foreach ($raiz in @("HKCU:\Software\Python\PythonCore", "HKLM:\Software\Python\PythonCore")) {
        $candidatos += @(Get-ChildItem $raiz -ErrorAction SilentlyContinue | Sort-Object PSChildName -Descending |
            ForEach-Object {
                $ip = Get-ItemProperty (Join-Path $_.PSPath "InstallPath") -ErrorAction SilentlyContinue
                if ($ip -and $ip.ExecutablePath) { $ip.ExecutablePath }
                elseif ($ip -and $ip.'(default)') { Join-Path $ip.'(default)' "python.exe" }
            })
    }
    foreach ($c in $candidatos) {
        if (Test-PythonUsavel $c) { return $c }
    }
    return $null
}

function Test-AssinaturaPython([string]$arquivo) {
    <#
    .SYNOPSIS
    Confere se o instalador tem assinatura digital valida da Python Software Foundation.
    .PARAMETER arquivo
    Caminho do instalador .exe.
    .OUTPUTS
    $true quando a assinatura e valida e o assinante e a Python Software Foundation.
    #>
    $assinatura = Get-AuthenticodeSignature -LiteralPath $arquivo
    return ($assinatura.Status -eq "Valid" -and $assinatura.SignerCertificate.Subject -match "Python Software Foundation")
}

function Invoke-InstaladorPython([string]$arquivo) {
    <#
    .SYNOPSIS
    Executa o instalador oficial do Python em modo silencioso, so para o usuario atual (sem administrador).
    .DESCRIPTION
    Grava o log da instalacao em %TEMP%\mcp-sql-instalacao-python.log e, ao final, recarrega o PATH
    desta sessao a partir do registro, para os proximos passos enxergarem o Python novo.
    .PARAMETER arquivo
    Caminho do instalador, ja com a assinatura conferida.
    #>
    $log = Join-Path $env:TEMP "mcp-sql-instalacao-python.log"
    $proc = Start-Process -FilePath $arquivo -Wait -PassThru -ArgumentList @(
        "/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_test=0", "Include_launcher=0",
        "Shortcuts=0", "AssociateFiles=0", "/log", "`"$log`"")
    if ($proc.ExitCode -ne 0) {
        $motivo = switch ($proc.ExitCode) {
            1602 { "instalacao cancelada" }
            1618 { "outra instalacao em andamento; aguarde e rode de novo" }
            1625 { "bloqueada por politica do Windows (GPO/AppLocker): peca ao administrador do TS para liberar" }
            default { "codigo $($proc.ExitCode)" }
        }
        throw "o instalador do Python falhou ($motivo). Log: $log"
    }
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
}

function Save-Download([string]$url, [string]$destino) {
    <#
    .SYNOPSIS
    Baixa um arquivo por HTTPS, passando pelo proxy da empresa com a credencial do usuario do Windows.
    .DESCRIPTION
    Tenta Invoke-WebRequest e, se falhar, o BITS (Start-BitsTransfer), que costuma atravessar proxies
    autenticados onde o primeiro nao passa.
    .PARAMETER url
    Endereco do arquivo.
    .PARAMETER destino
    Caminho onde gravar o arquivo.
    #>
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $proxy = [Net.WebRequest]::DefaultWebProxy
    if ($proxy) { $proxy.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials }
    $progresso = $ProgressPreference; $ProgressPreference = "SilentlyContinue"  # a barra deixa o download lento no PS 5.1
    try {
        Invoke-WebRequest -Uri $url -OutFile $destino -UseBasicParsing
    } catch {
        Write-Host "  download direto falhou ($($_.Exception.Message)); tentando via BITS..." -ForegroundColor Yellow
        Start-BitsTransfer -Source $url -Destination $destino -ErrorAction Stop
    } finally {
        $ProgressPreference = $progresso
    }
}

function Install-PythonUsuario {
    <#
    .SYNOPSIS
    Instala o Python so para o usuario atual, partindo de uma maquina sem nada (sem administrador).
    .DESCRIPTION
    Tenta, nesta ordem:
    1) instalador oficial colocado em instaladores\python-3*-amd64.exe (maquina sem internet);
    2) download do instalador oficial do python.org (versao de -VersaoPython);
    3) winget com --scope user, se existir (em geral nao existe no Windows Server).
    O instalador so e executado se a assinatura digital for valida e da Python Software Foundation.
    #>
    $local = Get-ChildItem (Join-Path $PSScriptRoot "instaladores\python-3*-amd64.exe") -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($local) {
        if (-not (Test-AssinaturaPython $local.FullName)) {
            throw "O instalador $($local.Name) nao tem assinatura valida da Python Software Foundation. Baixe-o de novo em python.org."
        }
        Write-Host "Instalando $($local.Name) so para este usuario (assinatura conferida)..." -ForegroundColor Yellow
        Invoke-InstaladorPython $local.FullName
        return
    }

    $url = "https://www.python.org/ftp/python/$VersaoPython/python-$VersaoPython-amd64.exe"
    $baixado = Join-Path $env:TEMP "mcp-sql-python-$VersaoPython-amd64.exe"
    try {
        Write-Host "Baixando o Python $VersaoPython de python.org (cerca de 27 MB)..." -ForegroundColor Yellow
        Save-Download $url $baixado
        if (-not (Test-AssinaturaPython $baixado)) {
            throw "o arquivo baixado nao tem assinatura valida da Python Software Foundation"
        }
        Write-Host "Instalando o Python $VersaoPython so para este usuario (assinatura conferida)..." -ForegroundColor Yellow
        Invoke-InstaladorPython $baixado
        return
    } catch {
        Write-Host "AVISO: nao foi possivel baixar/instalar do python.org: $($_.Exception.Message)" -ForegroundColor Yellow
    } finally {
        Remove-Item -LiteralPath $baixado -Force -ErrorAction SilentlyContinue
    }

    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Instalando Python 3.13 so para este usuario via winget..." -ForegroundColor Yellow
        Invoke-Nativo "instalar Python" { winget install -e --id Python.Python.3.13 --scope user --silent --accept-package-agreements --accept-source-agreements }
        return
    }
    Write-Host "ERRO: nao foi possivel instalar o Python automaticamente (sem acesso ao python.org e sem winget)." -ForegroundColor Red
    Write-Host "Baixe em outra maquina o instalador: $url" -ForegroundColor Yellow
    Write-Host "e coloque o arquivo em: $(Join-Path $PSScriptRoot 'instaladores')  - depois rode o instalador de novo." -ForegroundColor Yellow
    Exit-Instalacao "falha" "Python nao instalado (sem acesso ao python.org e sem winget)"
}

function Test-Dependencias {
    <#
    .SYNOPSIS
    Indica se o .venv existe e ja consegue importar as dependencias do servidor.
    .OUTPUTS
    $true quando pyodbc, mcp, sqlglot e xlsxwriter importam sem erro.
    #>
    if (-not (Test-Path -LiteralPath $venvPython)) { return $false }
    $ErrorActionPreference = "Continue"
    & $venvPython -c "import pyodbc, mcp, sqlglot, xlsxwriter" *> $null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = "Stop"
    return $ok
}

function Get-VenvDeOutroUsuario {
    <#
    .SYNOPSIS
    Detecta um .venv criado com o Python do perfil de outro usuario (pasta compartilhada no TS).
    .OUTPUTS
    Pasta do Python base do .venv quando ela fica no perfil de outro usuario; senao $null.
    #>
    $cfg = Join-Path $PSScriptRoot ".venv\pyvenv.cfg"
    if (-not (Test-Path -LiteralPath $cfg)) { return $null }
    $linha = Get-Content -LiteralPath $cfg | Where-Object { $_ -match '^\s*home\s*=' } | Select-Object -First 1
    if (-not $linha) { return $null }
    $base = ($linha -split '=', 2)[1].Trim()
    $perfis = Split-Path $env:USERPROFILE -Parent
    if ($base.StartsWith("$perfis\", [StringComparison]::OrdinalIgnoreCase) -and
        -not $base.StartsWith("$env:USERPROFILE\", [StringComparison]::OrdinalIgnoreCase)) {
        return $base
    }
    return $null
}

function Select-DriverOdbc {
    <#
    .SYNOPSIS
    Escolhe o melhor driver ODBC do SQL Server ja instalado (nao instala nada).
    .DESCRIPTION
    Ordem: ODBC Driver 18, ODBC Driver 17, SQL Server Native Client 11.0 e, por ultimo, "SQL Server",
    que vem com o Windows e dispensa instalacao (mais antigo e um pouco mais lento, mas atende consultas).
    .OUTPUTS
    Nome do driver, ou $null se nenhum driver do SQL Server existir.
    #>
    $ErrorActionPreference = "Continue"
    $instalados = @(& $venvPython -c "import pyodbc; print('\n'.join(pyodbc.drivers()))" 2>$null)
    $ErrorActionPreference = "Stop"
    foreach ($d in @("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server",
                     "SQL Server Native Client 11.0", "SQL Server")) {
        if ($instalados -contains $d) { return $d }
    }
    return $null
}

function Invoke-Nativo([string]$descricao, [scriptblock]$comando) {
    <#
    .SYNOPSIS
    Executa um comando externo (winget, python, pip) e interrompe a instalacao se ele falhar.
    .PARAMETER descricao
    Descricao do passo, usada na mensagem de erro.
    .PARAMETER comando
    Bloco com o comando a executar.
    #>
    & $comando
    if ($LASTEXITCODE -ne 0) { throw "Falha em: $descricao (codigo $LASTEXITCODE)" }
}

# A pasta do programa nao pode ser a pasta de configuracao: a desinstalacao apagaria o programa junto
$aqui = $PSScriptRoot.TrimEnd('\')
if ($aqui -ieq $pastaConfig -or $aqui.StartsWith("$pastaConfig\", [StringComparison]::OrdinalIgnoreCase)) {
    Write-Host "ERRO: a pasta do programa nao pode ficar em $pastaConfig (e a pasta da configuracao)." -ForegroundColor Red
    Write-Host "Copie-a para outro lugar, ex.: $env:USERPROFILE\CEOSoftware\mcp-sql" -ForegroundColor Yellow
    Exit-Instalacao "falha" "pasta do programa e a pasta da configuracao"
}

# .venv criado com o Python do perfil de outro usuario (pasta compartilhada): nao funciona para este
$baseOutro = Get-VenvDeOutroUsuario
if ($baseOutro) {
    Write-Host "ERRO: o .venv desta pasta foi criado por outro usuario (Python em $baseOutro)." -ForegroundColor Red
    Write-Host "Sem administrador, cada usuario precisa da propria copia da pasta, dentro do seu perfil:" -ForegroundColor Yellow
    Write-Host "  copie a pasta (sem o .venv) para $env:USERPROFILE\CEOSoftware\mcp-sql e rode o instalador de la." -ForegroundColor Yellow
    Exit-Instalacao "falha" ".venv criado por outro usuario ($baseOutro)"
}

if (-not $SomenteConfigurar -or -not (Test-Dependencias)) {
    # 1. Python (o existente ou instalado so para este usuario)
    $python = Find-Python
    if ($python) {
        Write-Host "1. Python encontrado: $python" -ForegroundColor Green
    } else {
        Write-Host "1. Python 3.10+ nao encontrado." -ForegroundColor Yellow
        Install-PythonUsuario
        $python = Find-Python
        if (-not $python) {
            Write-Host "ERRO: Python nao localizado apos a instalacao. Feche o PowerShell, abra de novo e rode este script outra vez." -ForegroundColor Red
            Exit-Instalacao "falha" "Python nao localizado apos a instalacao"
        }
        Write-Host "Python instalado: $python" -ForegroundColor Green
    }

    # 2. Ambiente isolado (.venv) com as dependencias: nada e instalado no Python global
    Write-Host "2. Ambiente isolado e dependencias..." -ForegroundColor Cyan
    if (Test-Dependencias) {
        Write-Host "Dependencias ja instaladas." -ForegroundColor Green
    } else {
        # Atualizacao: o .venv funciona e so falta uma dependencia nova (ex.: xlsxwriter). Instala nele mesmo,
        # sem recriar o ambiente; se nao resolver, recria como antes.
        if (Test-Path -LiteralPath $venvPython) {
            $ErrorActionPreference = "Continue"
            & $venvPython -c "import sys" *> $null
            $venvVivo = ($LASTEXITCODE -eq 0)
            $ErrorActionPreference = "Stop"
            if ($venvVivo) {
                Write-Host "Atualizando as dependencias do .venv..." -ForegroundColor Cyan
                $pacotesAtualizar = Join-Path $PSScriptRoot "pacotes"
                $ErrorActionPreference = "Continue"
                if (Get-ChildItem (Join-Path $pacotesAtualizar "*.whl") -ErrorAction SilentlyContinue) {
                    & $venvPython -m pip install --disable-pip-version-check -q --no-index --find-links $pacotesAtualizar -r requirements.txt
                } else {
                    & $venvPython -m pip install --disable-pip-version-check -q -r requirements.txt
                }
                $ErrorActionPreference = "Stop"
                if (Test-Dependencias) { Write-Host "Dependencias atualizadas." -ForegroundColor Green }
            }
        }
    }
    if (-not (Test-Dependencias)) {
        if (Test-Path -LiteralPath (Join-Path $PSScriptRoot ".venv")) {
            Write-Host "Recriando o .venv, que nao funciona com o Python atual..." -ForegroundColor Yellow
            Remove-Item -LiteralPath (Join-Path $PSScriptRoot ".venv") -Recurse -Force -Confirm:$false
        }
        Invoke-Nativo "criar .venv" { & $python -m venv .venv }
        $pacotes = Join-Path $PSScriptRoot "pacotes"
        if (Get-ChildItem (Join-Path $pacotes "*.whl") -ErrorAction SilentlyContinue) {
            Write-Host "Instalando dependencias da pasta 'pacotes' (sem internet)..." -ForegroundColor Cyan
            Invoke-Nativo "instalar dependencias" { & $venvPython -m pip install --disable-pip-version-check -q --no-index --find-links $pacotes -r requirements.txt }
        } else {
            Invoke-Nativo "instalar dependencias" { & $venvPython -m pip install --disable-pip-version-check -q -r requirements.txt }
        }
        if (-not (Test-Dependencias)) {
            Write-Host "ERRO: as dependencias nao funcionam no .venv. Veja as mensagens acima." -ForegroundColor Red
            Exit-Instalacao "falha" "dependencias nao funcionam no .venv"
        }
    }
}

# 3. Driver ODBC: o melhor ja instalado (no minimo o "SQL Server" do Windows; nada e instalado)
Write-Host "3. Driver ODBC do SQL Server..." -ForegroundColor Cyan
$driver = Select-DriverOdbc
if (-not $driver) {
    Write-Host "ERRO: nenhum driver ODBC do SQL Server encontrado. Peca a TI para instalar o 'ODBC Driver 17 for SQL Server'." -ForegroundColor Red
    Exit-Instalacao "falha" "nenhum driver ODBC do SQL Server"
}
$script:driver = $driver
Write-Host "Usando: $driver" -ForegroundColor Green
if ($driver -eq "SQL Server") {
    Write-Host "(driver antigo que vem com o Windows: atende as consultas, mas abre a conexao mais devagar)" -ForegroundColor DarkGray
}

# 4. Pasta dos logs de acesso (C:\CEOSoftware\mcp-ceosoftware\Logs)
Write-Host "4. Pasta comum (logs de acesso e licenca)..." -ForegroundColor Cyan
if ($logsCentral) {
    Write-Host "Logs de acesso em: $pastaLogs (arquivo mcp-sql_$env:USERNAME.log)" -ForegroundColor Green
} else {
    $alternativa = Join-Path $env:LOCALAPPDATA "CEOSoftware\mcp-sql\logs"
    Write-Host "AVISO: sem permissao para gravar em $pastaLogs." -ForegroundColor Yellow
    $script:avisos++
    Write-Host "Os logs deste usuario ficarao em $alternativa." -ForegroundColor Yellow
    Write-Host "Para centralizar, peca ao administrador da maquina para aplicar (uma vez, como administrador) os" -ForegroundColor Yellow
    Write-Host "comandos da secao 'Pasta comum' do README.md, que criam a pasta com as permissoes certas." -ForegroundColor Yellow
}
# Licenca: sem ela o MCP fica indisponivel (a validacao na CSAPI e feita pelo configurar.py, no passo 5)
$keys = @(Get-ChildItem -LiteralPath $pastaMcp -Filter "*.key" -File -ErrorAction SilentlyContinue)
if ($keys.Count -gt 0) {
    Write-Host "Licenca(s) em $pastaMcp : $(($keys | ForEach-Object Name) -join ', ')" -ForegroundColor Green
    Grant-AtualizacaoLicencas
} else {
    Write-Host "AVISO: nenhuma licenca (.key) em $pastaMcp. O MCP ficara indisponivel nos aplicativos de IA" -ForegroundColor Yellow
    Write-Host "ate a licenca ser copiada. Quando chegar, copie e cole o .key nessa pasta (ou rode" -ForegroundColor Yellow
    Write-Host ".\instalar.cmd -SomenteConfigurar -Licenca <arquivo .key do CSLicenca>) e reabra o aplicativo de IA." -ForegroundColor Yellow
    $script:avisos++
}
# Perguntas prontas (lista da CEOSoftware, atualizada depois pela CSAPI)
if (Test-Path -LiteralPath $pastaMcp) { Copy-PerguntasProntas }

# Passos 5 a 8 so para o perfil desta execucao (nenhum quando so atualiza o programa)
if (-not $somentePrograma) {
    # 5. Login do ERP, empresa e conta de leitura (gravados cifrados para este usuario)
    Write-Host "5. Configuracao (login do ERP e empresa)..." -ForegroundColor Cyan
    $argsConfig = @("configurar.py", "--driver", $driver)
    if ($Perfil) { $argsConfig += @("--perfil", $Perfil) }
    if ($Servidor) { $argsConfig += @("--servidor", $Servidor) }
    if ($Banco) { $argsConfig += @("--banco", $Banco) }
    if ($NaoExigirGerente) { $argsConfig += "--nao-exigir-gerente" }
    # Senha errada ou outra falha: repete so a configuracao deste perfil, sem refazer a instalacao.
    while ($true) {
        & $venvPython @argsConfig
        if ($LASTEXITCODE -eq 0) { break }
        Write-Host "Configuracao nao concluida (veja a mensagem acima)." -ForegroundColor Red
        $resposta = (Read-Host "Tentar a configuracao deste perfil de novo? (S/N)").Trim().ToUpperInvariant()
        if ($resposta -ne "S") {
            Write-Host "Para configurar depois, rode: .\instalar.ps1 -SomenteConfigurar$opcaoPerfil" -ForegroundColor Red
            Exit-Instalacao "falha" "configurar.py nao concluido (login do ERP, empresa ou conta de leitura)"
        }
    }

    # 6. Claude Code (escopo do usuario: disponivel em qualquer pasta). Nenhuma senha vai para o ~/.claude.json.
    if (-not $SemClaudeCode) {
        Write-Host "6. Registrando no Claude Code..." -ForegroundColor Cyan
        $claude = Find-ClaudeCode
        if ($claude) {
            Write-Host "Claude Code: $($claude.Source)"
            $ErrorActionPreference = "Continue"  # no PS 5.1, stderr de comando nativo viraria excecao
            foreach ($nome in @($NomeServidorMcp) + $nomesAntigos) {
                & $claude.Source mcp remove $nome --scope user *> $null  # ok se nao existia
            }
            & $claude.Source mcp add --scope user $NomeServidorMcp -- $venvPython @argsServidor
            $codigo = $LASTEXITCODE
            $ErrorActionPreference = "Stop"
            if ($codigo -eq 0) {
                Write-Host "Claude Code configurado (servidor '$NomeServidorMcp', escopo do usuario)." -ForegroundColor Green
                $script:aplicativos += "Claude Code"
            } else {
                Write-Host "AVISO: falha ao registrar no Claude Code. Rode manualmente:" -ForegroundColor Yellow
                $script:avisos++
                Write-Host "  claude mcp add --scope user $NomeServidorMcp -- `"$venvPython`" `"$scriptServidor`"$opcaoPerfilPy"
            }
        } else {
            Write-Host "AVISO: Claude Code nao encontrado neste usuario. Depois de instala-lo, rode:" -ForegroundColor Yellow
            Write-Host "  claude mcp add --scope user $NomeServidorMcp -- `"$venvPython`" `"$scriptServidor`"$opcaoPerfilPy"
        }
    }

    # 7. Claude Desktop (se estiver instalado para este usuario)
    if (-not $SemClaudeDesktop) {
        Write-Host "7. Verificando Claude Desktop..." -ForegroundColor Cyan
        $caminhosPossiveis = @(
            Get-ChildItem "$env:LOCALAPPDATA\Claude-Data\*" -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
            "$env:APPDATA\Claude"
        )
        $configurado = $false
        foreach ($pasta in $caminhosPossiveis) {
            if (-not (Test-Path $pasta)) { continue }
            $configFile = Join-Path $pasta "claude_desktop_config.json"
            if (Test-Path $configFile) {
                Copy-Item $configFile "$configFile.bak" -Force
                $json = Get-Content $configFile -Raw -Encoding UTF8 | ConvertFrom-Json
            } else {
                $json = [PSCustomObject]@{}
            }
            $servidorMcp = [PSCustomObject]@{ command = $venvPython; args = @($argsServidor) }
            if (-not ($json.PSObject.Properties.Name -contains "mcpServers")) {
                $json | Add-Member -MemberType NoteProperty -Name "mcpServers" -Value ([PSCustomObject]@{}) -Force
            }
            foreach ($nome in $nomesAntigos) {
                if ($json.mcpServers.PSObject.Properties.Name -contains $nome) {
                    $json.mcpServers.PSObject.Properties.Remove($nome)
                    Write-Host "Registro antigo '$nome' removido do Claude Desktop." -ForegroundColor DarkGray
                }
            }
            $json.mcpServers | Add-Member -MemberType NoteProperty -Name $NomeServidorMcp -Value $servidorMcp -Force
            [System.IO.File]::WriteAllText($configFile, ($json | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false))
            Write-Host "Claude Desktop configurado em: $configFile (copia anterior em .bak)" -ForegroundColor Green
            $configurado = $true
            if ($script:aplicativos -notcontains "Claude Desktop") { $script:aplicativos += "Claude Desktop" }
        }
        if (-not $configurado) {
            Write-Host "Claude Desktop nao encontrado para este usuario (ok se so usar o Claude Code)." -ForegroundColor DarkGray
        }
    }

    # 8. OpenAI Codex (CLI, extensao de IDE e app: ~/.codex/config.toml) e Google Antigravity
    #    (~/.gemini/config/mcp_config.json). O registro e gravado mesmo sem o aplicativo instalado: fica
    #    pronto para quando o usuario conectar o provedor de sua preferencia. Nenhuma senha vai nesses arquivos.
    if (-not ($SemCodex -and $SemAntigravity)) {
        Write-Host "8. Registrando no OpenAI Codex e no Google Antigravity..." -ForegroundColor Cyan
        $argsClientes = @("-I", (Join-Path $PSScriptRoot "mcpsql\clientes.py"), "registrar",
                          "--nome", $NomeServidorMcp, "--python", $venvPython, "--script", $scriptServidor)
        if ($Perfil) { $argsClientes += @("--perfil", $Perfil) }
        # PS 5.1 descarta argumento vazio de comando nativo: --antigos so vai quando houver nome antigo
        if ($nomesAntigos.Count -gt 0) { $argsClientes += @("--antigos", ($nomesAntigos -join ",")) }
        if ($SemCodex) { $argsClientes += "--sem-codex" }
        if ($SemAntigravity) { $argsClientes += "--sem-antigravity" }
        $ErrorActionPreference = "Continue"
        & $venvPython @argsClientes
        $codigo = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($codigo -ne 0) {
            Write-Host "AVISO: algum arquivo nao foi alterado (veja acima). Corrija-o e rode: .\instalar.ps1 -SomenteConfigurar$opcaoPerfil" -ForegroundColor Yellow
            $script:avisos++
        }
        if (-not $SemCodex) { $script:aplicativos += "Codex" }
        if (-not $SemAntigravity) { $script:aplicativos += "Antigravity" }
    }
}

# Perfis extras escolhidos no inicio: o proprio instalador, um de cada vez (formulario, login do ERP, empresa e
# registro nos aplicativos). Falha num perfil nao desfaz os outros: o comando para refazer e mostrado.
if ($perfisExtras.Count -gt 0) {
    $powershell = (Get-Process -Id $PID).Path
    $n = 1
    foreach ($p in $perfisExtras) {
        $n++
        Write-Host ""
        Write-Host "=== Perfil $p ($n de $($perfisExtras.Count + 1)) ===" -ForegroundColor Cyan
        $argsFilho = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $PSCommandPath,
                       "-SomenteConfigurar", "-Perfil", $p, "-NaoFecharClaude", "-SemProcedure")  # a procedure e conferida uma vez, no fim
        foreach ($opcao in @("NaoExigirGerente", "SemFormulario", "SemClaudeCode", "SemClaudeDesktop", "SemCodex", "SemAntigravity")) {
            if ((Get-Variable $opcao -ValueOnly)) { $argsFilho += "-$opcao" }
        }
        $ErrorActionPreference = "Continue"
        & $powershell @argsFilho
        $codigo = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($codigo -ne 0) {
            Write-Host "AVISO: o perfil '$p' nao foi concluido. Para refazer: .\instalar.ps1 -SomenteConfigurar -Perfil $p" -ForegroundColor Yellow
            $script:avisos++
        }
    }
}

# Procedure dbo.mcpUsuarioAcesso (conferencia diaria do usuario do ERP): conferida nas bases de todos os perfis deste
# usuario, tambem quando so atualiza o programa, e criada onde faltar. As contas do MCP nao podem criar nada: usa o
# usuario do Windows ou uma conta administradora digitada na hora (nao gravada).
if (-not $SemProcedure -and (Get-PerfisExistentes).Count -gt 0) {
    Write-Host "Conferindo a procedure da conferencia diaria do usuario do ERP..." -ForegroundColor Cyan
    $ErrorActionPreference = "Continue"
    & $venvPython "configurar.py" "--criar-procedure"
    $codigo = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($codigo -ne 0) {
        Write-Host "AVISO: a conferencia diaria do usuario do ERP nao esta ativa em todas as bases (veja acima). Para tentar" -ForegroundColor Yellow
        Write-Host "de novo:  .\.venv\Scripts\python.exe configurar.py --criar-procedure" -ForegroundColor Yellow
        $script:avisos++
    }
}

# 9. Encerra o Claude Desktop para ele carregar o servidor ao abrir (o Claude Code nao e encerrado)
if (-not $SemClaudeDesktop -and -not $NaoFecharClaude) {
    Write-Host "9. Encerrando o Claude Desktop..." -ForegroundColor Cyan
    $qtd = Stop-ClaudeDesktop
    if ($qtd -gt 0) {
        Write-Host "Claude Desktop encerrado ($qtd processo(s)). Abra-o de novo para carregar o servidor." -ForegroundColor Yellow
    } else {
        Write-Host "Claude Desktop nao estava aberto." -ForegroundColor DarkGray
    }
}

Add-Historico $script:evento $(if ($script:avisos -gt 0) { "concluida_com_avisos" } else { "concluida" })
Write-Host "=== Instalacao concluida ===" -ForegroundColor Green
# Perfis desta execucao (o desta execucao e os extras) e os que ja existiam (nao alterados)
$destaVez = @($(if (-not $somentePrograma) { $Perfil }) + $perfisExtras)
$todos = Get-PerfisExistentes
$outros = @($todos | Where-Object { $destaVez -notcontains $_ })
if ($destaVez.Count -gt 0) {
    Write-Host "Perfis configurados agora: $(($destaVez | ForEach-Object { Format-Perfil $_ }) -join ', ')."
}
if ($outros.Count -gt 0) {
    Write-Host "Perfis que ja existiam (nao alterados): $(($outros | ForEach-Object { Format-Perfil $_ }) -join ', ')." -ForegroundColor DarkGray
}
Write-Host "Conferir os servidores em cada aplicativo:"
Write-Host "  Claude Code:     claude mcp list   (ou /mcp numa sessao nova)"
Write-Host "  Claude Desktop:  abra de novo e confira os servidores na lista de conectores"
Write-Host "  OpenAI Codex:    codex mcp list    (ou /mcp numa sessao nova; no app, reabra)"
Write-Host "  Antigravity:     painel do agente > ... > MCP Servers > Manage MCP Servers (atualize ou reabra o app)"
Write-Host "Sessoes ja abertas nao foram encerradas: os servidores aparecem nas proximas."
Write-Host "Logs de acesso:        $pastaLogs (ou %LOCALAPPDATA%\CEOSoftware\mcp-sql\logs, se a pasta nao puder ser usada)"
Write-Host "Trocar empresa/base:   .\instalar.ps1 -SomenteConfigurar -Perfil <nome>"
Write-Host "Ver configuracao:      .\.venv\Scripts\python.exe configurar.py --mostrar --perfil <nome>"
Write-Host "Mais um perfil:        .\instalar.ps1   (informe quantos perfis novos)  ou  .\instalar.ps1 -SomenteConfigurar -Perfil <nome novo>"
Write-Host "Desinstalar:           .\desinstalar.ps1   (todos os perfis; so um: .\desinstalar.ps1 -Perfil <nome>)"
