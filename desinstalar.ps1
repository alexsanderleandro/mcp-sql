<#
  Desinstalacao do MCP SQL Server (somente leitura).

  Remove, para o usuario do Windows atual:
    - o registro no Claude Code (claude mcp remove --scope user)
    - o registro no Claude Desktop (copia anterior em .bak) e, no final, encerra o Claude Desktop
    - o registro no OpenAI Codex (~/.codex/config.toml) e no Google Antigravity
      (~/.gemini/config/mcp_config.json), com copia anterior em .bak
    - a configuracao (%LOCALAPPDATA%\CEOSoftware\mcp-sql: senha cifrada e selo)
  E, da pasta de instalacao:
    - o ambiente .venv e o instalacao.json antigo (ou a pasta inteira, com -RemoverPasta)

  Logs de acesso sao MANTIDOS por padrao (auditoria): C:\CEOSoftware\mcp-ceosoftware\Logs\mcp-sql_<usuario>.log*
  e %LOCALAPPDATA%\CEOSoftware\mcp-sql\logs. Com -RemoverLogs sao apagados os do usuario (com
  -TodosUsuarios, os de todos). O historico Logs\instalacoes.log nunca e apagado: a desinstalacao
  acrescenta uma linha nele. O instalacao.json comum (C:\CEOSoftware\mcp-ceosoftware) so e apagado
  com -TodosUsuarios, porque os outros usuarios do TS usam o mesmo arquivo.

  NAO remove: o Python, o driver ODBC (podem ser usados por outros programas, como o ERP),
  nem os logins csagente_* do SQL Server (sao compartilhados com o CSAgente e as outras maquinas).
  Se o Python foi instalado pelo instalar.ps1, ele fica so no perfil do usuario e pode ser
  removido em Configuracoes > Aplicativos, sem administrador.

  Exemplos:
    .\desinstalar.ps1
    .\desinstalar.ps1 -RemoverLogs             # apaga tambem os logs de acesso do usuario
    .\desinstalar.ps1 -RemoverPasta            # apaga tambem a pasta de instalacao
    .\desinstalar.ps1 -TodosUsuarios -Forcar   # como administrador: apaga a configuracao de todos os usuarios
    .\desinstalar.ps1 -NaoFecharClaude         # nao encerra o Claude Desktop no final
    .\desinstalar.ps1 -Perfil matriz           # remove so o perfil matriz (o programa e os outros perfis ficam)

  Perfis: sem -Perfil, remove todos os perfis do usuario (config.json e config_<perfil>.json, e os registros
  "mcp-sql-ceosoftware" e "mcp-sql-ceosoftware-<perfil>" nos aplicativos). Com -Perfil, so aquele perfil:
  o .venv, a pasta do programa e os logs ficam (os outros perfis continuam usando).
#>
param(
    [switch]$RemoverLogs,
    [switch]$ManterLogs,   # versoes anteriores: hoje os logs ja sao mantidos por padrao
    [switch]$RemoverPasta,
    [switch]$TodosUsuarios,
    [switch]$Forcar,
    [switch]$NaoFecharClaude,
    [string]$Perfil = "",
    [string]$NomeServidorMcp = "mcp-sql-ceosoftware"
)

$ErrorActionPreference = "Stop"
# Perfil: mesma regra de mcpsql/configuracao.py (PERFIL_VALIDO)
$regexPerfil = '^[a-z0-9][a-z0-9_-]{0,23}$'
$Perfil = "$Perfil".Trim().ToLowerInvariant()
if ($Perfil -and $Perfil -cnotmatch $regexPerfil) {
    Write-Host "ERRO: -Perfil invalido (ex.: matriz)." -ForegroundColor Red
    exit 1
}
if ($Perfil -and ($RemoverPasta -or $RemoverLogs -or $TodosUsuarios)) {
    Write-Host "ERRO: -Perfil remove so um perfil; nao combina com -RemoverPasta, -RemoverLogs nem -TodosUsuarios." -ForegroundColor Red
    exit 1
}
$nomeBase = $NomeServidorMcp
if ($Perfil -and -not $PSBoundParameters.ContainsKey("NomeServidorMcp")) { $NomeServidorMcp = "$nomeBase-$Perfil" }
$pastaInstalacao = $PSScriptRoot
$venv = Join-Path $pastaInstalacao ".venv"
$usuarioWindows = "$env:USERDOMAIN\$env:USERNAME"
$problemas = 0
$pastaMcp = "C:\CEOSoftware\mcp-ceosoftware"
$pastaLogs = Join-Path $pastaMcp "Logs"
$arquivoInstalacaoComum = Join-Path $pastaMcp "instalacao.json"
$arquivoHistorico = Join-Path $pastaLogs "instalacoes.log"
if ($ManterLogs) { $RemoverLogs = $false }

# Nomes usados por versoes anteriores: removidos para nao ficar o mesmo servidor registrado duas vezes
$nomesAntigos = @("sqlserver-ceosoftware" | Where-Object { $_ -ne $NomeServidorMcp -and -not $Perfil })
$nomesRemover = @($NomeServidorMcp) + $nomesAntigos
# Sem -Perfil: tambem os perfis extras deste usuario (config_<perfil>.json na pasta da configuracao)
$perfisExtras = @()
if (-not $Perfil) {
    $perfisExtras = @(Get-ChildItem -LiteralPath (Join-Path $env:LOCALAPPDATA "CEOSoftware\mcp-sql") -Filter "config_*.json" -File -ErrorAction SilentlyContinue |
        ForEach-Object { $_.BaseName.Substring(7) } | Where-Object { $_ -cmatch $regexPerfil })
    $nomesRemover += @($perfisExtras | ForEach-Object { "$nomeBase-$_" })
}
# Arquivos da configuracao a remover: os do perfil, ou todos (config*.json, licenca*.json, a contagem de uso
# uso*.json com a trava .lock, os .tmp e a ultima versao das perguntas prontas avisada ao usuario)
$sufixoPerfil = $(if ($Perfil) { "_$Perfil" } else { "" })
$filtrosConfig = $(if ($Perfil) { @("config$sufixoPerfil.json", "config$sufixoPerfil.tmp", "licenca$sufixoPerfil.json", "licenca$sufixoPerfil.tmp", "licenca$sufixoPerfil.empresa*.json", "uso$sufixoPerfil.json", "uso$sufixoPerfil.tmp", "uso$sufixoPerfil.lock") }
                   else { @("config*.json", "config*.tmp", "licenca*.json", "licenca*.tmp", "uso*.json", "uso*.tmp", "uso*.lock", "perguntas_aviso.json", "aviso_vencimento.json") })

function Test-Administrador {
    <#
    .SYNOPSIS
    Indica se o PowerShell esta rodando como administrador (exigido por -TodosUsuarios).
    .OUTPUTS
    $true quando a sessao tem privilegio de administrador.
    #>
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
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

function Add-Historico([string]$resultado, [string]$detalhe = "") {
    <#
    .SYNOPSIS
    Acrescenta a desinstalacao ao historico (C:\CEOSoftware\mcp-ceosoftware\Logs\instalacoes.log).
    .DESCRIPTION
    Mesmo formato do instalar.ps1 ("data evento resultado {json}"). Abre o arquivo so para acrescentar
    (AppendData), que e o que os outros usuarios do TS podem fazer nele. Falha so gera aviso.
    .PARAMETER resultado
    concluida ou concluida_com_avisos.
    .PARAMETER detalhe
    Opcoes usadas e quantidade de avisos.
    #>
    try {
        $dados = [ordered]@{
            usuario    = $usuarioWindows
            computador = $env:COMPUTERNAME
            versao     = $versao
            pasta      = "$pastaInstalacao"
            detalhe    = $detalhe
        }
        $linha = "$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) desinstalacao $resultado $($dados | ConvertTo-Json -Compress)"
        # Nao cria a pasta: so o instalar.ps1 cria (com as permissoes certas). Sem pasta, nao ha historico.
        if (-not (Test-Path -LiteralPath $pastaLogs)) { return }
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
            # Mesmas permissoes do instalar.ps1: sem heranca; SYSTEM e Administradores com Controle total;
            # Usuarios (e o dono, via OWNER RIGHTS = S-1-3-4) so acrescentam linhas
            $ErrorActionPreference = "Continue"
            icacls $arquivoHistorico /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(AD,RA,S)" "*S-1-3-4:(RA,S)" *> $null
            $ErrorActionPreference = "Stop"
        }
    } catch {
        Write-Host "AVISO: nao foi possivel registrar no historico $arquivoHistorico ($($_.Exception.Message))." -ForegroundColor DarkGray
    }
}

function Remove-Pasta([string]$caminho, [string]$descricao) {
    <#
    .SYNOPSIS
    Remove uma pasta e todo o seu conteudo, informando o resultado.
    .DESCRIPTION
    Pasta inexistente e ignorada. Em caso de falha (ex.: arquivo em uso), mostra aviso e soma em
    $problemas, para o script terminar com codigo 2 em vez de interromper as demais etapas.
    .PARAMETER caminho
    Pasta a remover (os chamadores ja conferem que e uma pasta do mcp-sql).
    .PARAMETER descricao
    Descricao usada nas mensagens.
    #>
    if (-not (Test-Path -LiteralPath $caminho)) { return }
    try {
        Remove-Item -LiteralPath $caminho -Recurse -Force -Confirm:$false
        Write-Host "Removido: $descricao ($caminho)" -ForegroundColor Green
    } catch {
        Write-Host "AVISO: nao foi possivel remover $descricao ($caminho): $($_.Exception.Message)" -ForegroundColor Yellow
        $script:problemas++
    }
}

# Pastas de configuracao a remover (sempre conferindo que terminam em CEOSoftware\mcp-sql)
$pastasConfig = @()
if ($TodosUsuarios) {
    if (-not (Test-Administrador)) {
        Write-Host "ERRO: -TodosUsuarios exige o PowerShell aberto como administrador." -ForegroundColor Red
        exit 1
    }
    $pastasConfig = Get-ChildItem "$env:SystemDrive\Users" -Directory -ErrorAction SilentlyContinue |
        ForEach-Object { Join-Path $_.FullName "AppData\Local\CEOSoftware\mcp-sql" } |
        Where-Object { Test-Path -LiteralPath $_ }
} else {
    $pastasConfig = @(Join-Path $env:LOCALAPPDATA "CEOSoftware\mcp-sql")
}
$pastasConfig = @($pastasConfig | Where-Object { $_ -match '\\CEOSoftware\\mcp-sql$' })

# Versao do mcp-sql (version.py), exibida no inicio
$versao = "?"
$arquivoVersao = Join-Path $PSScriptRoot "version.py"
if (Test-Path -LiteralPath $arquivoVersao) {
    $m = Select-String -LiteralPath $arquivoVersao -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1
    if ($m) { $versao = $m.Matches[0].Groups[1].Value }
}

Write-Host "=== Desinstalacao do MCP SQL Server - versao $versao ===" -ForegroundColor Cyan
Write-Host "Usuario:            $usuarioWindows"
Write-Host "Pasta de instalacao: $pastaInstalacao"
Write-Host "Perfil:             $(if ($Perfil) { "$Perfil (so este perfil; o programa e os outros perfis ficam)" } else { 'todos' })"
Write-Host "Servidor(es) MCP:   $($nomesRemover -join ', ')"
Write-Host "Configuracoes:      $(if ($pastasConfig) { $pastasConfig -join ', ' } else { '(nenhuma encontrada)' })"
Write-Host "Logs de acesso:     $(if ($RemoverLogs) { 'removidos' } else { 'mantidos (use -RemoverLogs para apagar)' }) ($pastaLogs e pasta da configuracao)"
Write-Host "Pasta inteira:      $(if ($RemoverPasta) { 'removida' } else { 'mantida (so o .venv sera removido)' })"
if (-not $Forcar) {
    $resposta = Read-Host "Confirma a desinstalacao? (S/N)"
    if ($resposta -notmatch '^[sS]') { Write-Host "Cancelado."; exit 0 }
}

# 1. Encerra apenas os processos do servidor MCP desta instalacao, que travam os arquivos do .venv.
#    O python.exe do .venv e um lancador que abre o Python base como filho: os dois sao reconhecidos
#    pelo executavel dentro do .venv ou pela linha de comando com o servidor_sql.py desta pasta.
Write-Host "1. Encerrando o servidor MCP, se estiver em execucao..." -ForegroundColor Cyan
$scriptServidor = Join-Path $pastaInstalacao "servidor_sql.py"
$processos = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object {
        ($_.ExecutablePath -and $_.ExecutablePath.StartsWith("$venv\", [StringComparison]::OrdinalIgnoreCase)) -or
        ($_.CommandLine -and $_.CommandLine.IndexOf($scriptServidor, [StringComparison]::OrdinalIgnoreCase) -ge 0)
    } |
    # Com -Perfil: so o servidor daquele perfil (o .venv continua em uso pelos outros)
    Where-Object { -not $Perfil -or ($_.CommandLine -and $_.CommandLine -match "--perfil\s+`"?$([regex]::Escape($Perfil))`"?(\s|$)") })
foreach ($p in $processos) {
    try {
        Stop-Process -Id $p.ProcessId -Force -Confirm:$false
        Write-Host "Encerrado o processo $($p.ProcessId) ($($p.ExecutablePath))"
    } catch {
        Write-Host "AVISO: nao foi possivel encerrar o processo $($p.ProcessId). Feche o aplicativo de IA (Claude, Codex ou Antigravity) e rode de novo." -ForegroundColor Yellow
        $problemas++
    }
}
if (-not $processos) { Write-Host "Nenhum em execucao." -ForegroundColor DarkGray }

# 2. Claude Code (escopo do usuario)
Write-Host "2. Removendo do Claude Code..." -ForegroundColor Cyan
# Mesma busca do instalar.ps1: PATH, instalador nativo ou o executavel da extensao do VS Code (Insiders, Cursor, Windsurf)
$claude = Get-Command claude -ErrorAction SilentlyContinue
if (-not $claude -and (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) {
    $claude = Get-Command "$env:USERPROFILE\.local\bin\claude.exe"
}
if (-not $claude) {
    $extensao = foreach ($editor in ".vscode", ".vscode-insiders", ".cursor", ".windsurf") {
        Get-ChildItem "$env:USERPROFILE\$editor\extensions\anthropic.claude-code-*\resources\native-binary\claude.exe" -ErrorAction SilentlyContinue
    }
    $maisNovo = $extensao | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($maisNovo) { $claude = Get-Command $maisNovo.FullName }
}
if ($claude) {
    $ErrorActionPreference = "Continue"  # no PS 5.1, stderr de comando nativo viraria excecao
    $removidoCode = @()
    foreach ($nome in $nomesRemover) {
        & $claude.Source mcp remove $nome --scope user *> $null
        if ($LASTEXITCODE -eq 0) { $removidoCode += $nome }
    }
    $ErrorActionPreference = "Stop"
    if ($removidoCode.Count -gt 0) {
        Write-Host "Removido do Claude Code: $($removidoCode -join ', ')." -ForegroundColor Green
    } else {
        Write-Host "Nao estava registrado no Claude Code deste usuario." -ForegroundColor DarkGray
    }
} else {
    Write-Host "Claude Code nao encontrado neste usuario." -ForegroundColor DarkGray
}
if ($TodosUsuarios) {
    Write-Host "Os registros no Claude Code dos OUTROS usuarios nao sao alterados; sem a configuracao e o .venv o" -ForegroundColor Yellow
    Write-Host "servidor deixa de funcionar. Cada usuario pode limpar com: claude mcp remove $NomeServidorMcp --scope user" -ForegroundColor Yellow
}

# 3. Claude Desktop
Write-Host "3. Removendo do Claude Desktop..." -ForegroundColor Cyan
$caminhosDesktop = @(
    Get-ChildItem "$env:LOCALAPPDATA\Claude-Data\*" -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
    "$env:APPDATA\Claude"
)
$removidoDesktop = $false
foreach ($pasta in $caminhosDesktop) {
    $configFile = Join-Path $pasta "claude_desktop_config.json"
    if (-not (Test-Path -LiteralPath $configFile)) { continue }
    try {
        $json = Get-Content -LiteralPath $configFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $presentes = @($nomesRemover | Where-Object { $json.mcpServers -and ($json.mcpServers.PSObject.Properties.Name -contains $_) })
        if ($presentes.Count -gt 0) {
            Copy-Item -LiteralPath $configFile "$configFile.bak" -Force
            foreach ($nome in $presentes) { $json.mcpServers.PSObject.Properties.Remove($nome) }
            [System.IO.File]::WriteAllText($configFile, ($json | ConvertTo-Json -Depth 20), [System.Text.UTF8Encoding]::new($false))
            Write-Host "Removido ($($presentes -join ', ')) de: $configFile (copia anterior em .bak)" -ForegroundColor Green
            $removidoDesktop = $true
        }
    } catch {
        Write-Host "AVISO: nao foi possivel alterar $configFile : $($_.Exception.Message)" -ForegroundColor Yellow
        $problemas++
    }
}
if (-not $removidoDesktop) { Write-Host "Nao estava registrado no Claude Desktop." -ForegroundColor DarkGray }

# 4. OpenAI Codex e Google Antigravity. Roda antes de apagar o .venv; sem ele, usa outro Python
#    do usuario (o mcpsql\clientes.py so usa a biblioteca padrao).
Write-Host "4. Removendo do OpenAI Codex e do Google Antigravity..." -ForegroundColor Cyan
$scriptClientes = Join-Path $pastaInstalacao "mcpsql\clientes.py"
$pythonRemover = $null
if (Test-Path -LiteralPath (Join-Path $venv "Scripts\python.exe")) {
    $pythonRemover = Join-Path $venv "Scripts\python.exe"
} else {
    $pythonRemover = Get-Command python, py -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notmatch '\\WindowsApps\\' } | Select-Object -First 1 -ExpandProperty Source
}
if ($pythonRemover -and (Test-Path -LiteralPath $scriptClientes)) {
    $ErrorActionPreference = "Continue"
    & $pythonRemover -I $scriptClientes remover --nomes ($nomesRemover -join ",")
    $codigo = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($codigo -ne 0) { $problemas++ }
} else {
    Write-Host "AVISO: Python nao encontrado; remova '$NomeServidorMcp' manualmente de:" -ForegroundColor Yellow
    Write-Host "  $env:USERPROFILE\.codex\config.toml  (bloco [mcp_servers.$NomeServidorMcp])"
    Write-Host "  $env:USERPROFILE\.gemini\config\mcp_config.json  (chave mcpServers.$NomeServidorMcp)"
    $problemas++
}
if ($TodosUsuarios) {
    Write-Host "Os registros no Codex e no Antigravity dos OUTROS usuarios nao sao alterados (sem a configuracao, o servidor so informa o erro)." -ForegroundColor Yellow
}

# 5. Configuracao (senha cifrada + selo) e, com -RemoverLogs, os logs
Write-Host "5. Removendo configuracao..." -ForegroundColor Cyan
foreach ($pasta in $pastasConfig) {
    if (-not $RemoverLogs) {
        # licenca.json/.tmp: registro da ultima validacao da licenca (mcpsql\licenca.py)
        foreach ($filtro in $filtrosConfig) {
            foreach ($arquivo in @(Get-ChildItem -LiteralPath $pasta -Filter $filtro -File -ErrorAction SilentlyContinue)) {
                Remove-Item -LiteralPath $arquivo.FullName -Force -Confirm:$false
                Write-Host "Removido: $($arquivo.FullName)" -ForegroundColor Green
            }
        }
        if (Test-Path -LiteralPath (Join-Path $pasta 'logs')) { Write-Host "Logs mantidos em: $(Join-Path $pasta 'logs')" }
    } else {
        Remove-Pasta $pasta "configuracao e logs"
        $pai = Split-Path $pasta -Parent  # ...\CEOSoftware: so remove se ficou vazia
        if ((Test-Path -LiteralPath $pai) -and -not (Get-ChildItem -LiteralPath $pai -Force)) {
            Remove-Item -LiteralPath $pai -Force -Confirm:$false
        }
    }
}

# Logs de acesso na pasta compartilhada (com -RemoverLogs): so os deste usuario (ou de todos, com -TodosUsuarios).
# O historico instalacoes.log nao entra no filtro e nunca e apagado.
if ($RemoverLogs -and (Test-Path -LiteralPath $pastaLogs)) {
    if ($TodosUsuarios) {
        # Administrador: pode listar a pasta
        $arquivos = @(Get-ChildItem -LiteralPath $pastaLogs -Filter "mcp-sql_*.log*" -File -ErrorAction SilentlyContinue)
    } else {
        # Usuario comum nao lista a pasta Logs (nao ve os logs dos colegas): procura pelos nomes exatos,
        # o log e as 5 copias da rotacao (RotatingFileHandler com backupCount=5 no mcpsql\servidor.py)
        $base = Join-Path $pastaLogs "mcp-sql_$($env:USERNAME -replace '[^\w.-]', '_').log"
        $arquivos = @(@("") + (1..5 | ForEach-Object { ".$_" }) | ForEach-Object { "$base$_" } |
            Where-Object { Test-Path -LiteralPath $_ } | ForEach-Object { Get-Item -LiteralPath $_ })
    }
    foreach ($a in $arquivos) {
        try {
            Remove-Item -LiteralPath $a.FullName -Force -Confirm:$false
            Write-Host "Removido: $($a.FullName)" -ForegroundColor Green
        } catch {
            Write-Host "AVISO: nao foi possivel remover $($a.FullName): $($_.Exception.Message)" -ForegroundColor Yellow
            $problemas++
        }
    }
} elseif (Test-Path -LiteralPath $pastaLogs) {
    Write-Host "Logs de acesso mantidos em: $pastaLogs"
}

# instalacao.json comum (e os instalacao_<perfil>.json): usados pelos outros usuarios do TS, so saem com
# -TodosUsuarios (administrador)
if ($TodosUsuarios) {
    foreach ($arquivo in @(Get-ChildItem -LiteralPath $pastaMcp -Filter "instalacao*.json" -File -ErrorAction SilentlyContinue)) {
        try {
            Remove-Item -LiteralPath $arquivo.FullName -Force -Confirm:$false
            Write-Host "Removido: servidor e banco comuns ($($arquivo.FullName))" -ForegroundColor Green
        } catch {
            Write-Host "AVISO: nao foi possivel remover $($arquivo.FullName) : $($_.Exception.Message)" -ForegroundColor Yellow
            $problemas++
        }
    }
}

# 6. Ambiente .venv / pasta de instalacao
Write-Host "6. Removendo arquivos do programa..." -ForegroundColor Cyan
if ($Perfil) {
    # So o perfil: o .venv e a pasta continuam (os outros perfis usam)
    $instalacaoJson = Join-Path $pastaInstalacao "instalacao$sufixoPerfil.json"
    if (Test-Path -LiteralPath $instalacaoJson) {
        Remove-Item -LiteralPath $instalacaoJson -Force -Confirm:$false
        Write-Host "Removido: $instalacaoJson" -ForegroundColor Green
    }
    Write-Host "Programa e .venv mantidos (perfil removido: $Perfil)." -ForegroundColor DarkGray
} elseif ($RemoverPasta) {
    # So apaga se for mesmo a pasta do mcp-sql
    $ehInstalacao = (Test-Path -LiteralPath (Join-Path $pastaInstalacao "servidor_sql.py")) -and
                    (Test-Path -LiteralPath (Join-Path $pastaInstalacao "mcpsql\sql_guard.py"))
    if ($ehInstalacao) {
        Set-Location -LiteralPath (Split-Path $pastaInstalacao -Parent)
        Remove-Pasta $pastaInstalacao "pasta de instalacao"
    } else {
        Write-Host "AVISO: $pastaInstalacao nao parece a pasta do mcp-sql; nada foi apagado nela." -ForegroundColor Yellow
        $problemas++
    }
} else {
    Remove-Pasta $venv "ambiente .venv"
    foreach ($arquivo in @(Get-ChildItem -LiteralPath $pastaInstalacao -Filter "instalacao*.json" -File -ErrorAction SilentlyContinue)) {
        Remove-Item -LiteralPath $arquivo.FullName -Force -Confirm:$false
        Write-Host "Removido: servidor e banco gravados na pasta do programa ($($arquivo.FullName))" -ForegroundColor Green
    }
    Write-Host "A pasta $pastaInstalacao foi mantida; pode ser apagada manualmente (ou use -RemoverPasta)."
}

# 7. Encerra o Claude Desktop para ele esquecer o servidor removido (o Claude Code nao e encerrado)
if (-not $NaoFecharClaude) {
    Write-Host "7. Encerrando o Claude Desktop..." -ForegroundColor Cyan
    $qtd = Stop-ClaudeDesktop
    if ($qtd -gt 0) {
        Write-Host "Claude Desktop encerrado ($qtd processo(s))." -ForegroundColor Yellow
    } else {
        Write-Host "Claude Desktop nao estava aberto." -ForegroundColor DarkGray
    }
}

$opcoes = @()
if ($Perfil) { $opcoes += "-Perfil $Perfil" }
if ($RemoverLogs) { $opcoes += "-RemoverLogs" }
if ($RemoverPasta) { $opcoes += "-RemoverPasta" }
if ($TodosUsuarios) { $opcoes += "-TodosUsuarios" }
$detalhe = "opcoes: $(if ($opcoes) { $opcoes -join ' ' } else { 'nenhuma' }); avisos: $problemas"
Add-Historico $(if ($problemas -gt 0) { "concluida_com_avisos" } else { "concluida" }) $detalhe

if ($problemas -gt 0) {
    Write-Host "=== Desinstalacao concluida com $problemas aviso(s) acima ===" -ForegroundColor Yellow
    exit 2
}
Write-Host "=== Desinstalacao concluida ===" -ForegroundColor Green
Write-Host "Confira com: claude mcp list / codex mcp list (sessoes ja abertas precisam ser reiniciadas)."
