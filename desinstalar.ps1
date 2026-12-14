<#
  Desinstalacao do MCP SQL Server (somente leitura).

  Remove, para o usuario do Windows atual:
    - o registro no Claude Code (claude mcp remove --scope user)
    - o registro no Claude Desktop (copia anterior em .bak) e, no final, encerra o Claude Desktop
    - o registro no OpenAI Codex (~/.codex/config.toml) e no Google Antigravity
      (~/.gemini/config/mcp_config.json), com copia anterior em .bak
    - a configuracao (%LOCALAPPDATA%\CEOSoftware\mcp-sql: senha cifrada e selo) e os logs
  E, da pasta de instalacao:
    - o ambiente .venv e o instalacao.json (ou a pasta inteira, com -RemoverPasta)

  NAO remove: o Python, o driver ODBC (podem ser usados por outros programas, como o ERP),
  nem os logins csagente_* do SQL Server (sao compartilhados com o CSAgente e as outras maquinas).
  Se o Python foi instalado pelo instalar.ps1, ele fica so no perfil do usuario e pode ser
  removido em Configuracoes > Aplicativos, sem administrador.

  Exemplos:
    .\desinstalar.ps1
    .\desinstalar.ps1 -ManterLogs              # guarda o log de auditoria
    .\desinstalar.ps1 -RemoverPasta            # apaga tambem a pasta de instalacao
    .\desinstalar.ps1 -TodosUsuarios -Forcar   # como administrador: apaga a configuracao de todos os usuarios
    .\desinstalar.ps1 -NaoFecharClaude         # nao encerra o Claude Desktop no final
#>
param(
    [switch]$ManterLogs,
    [switch]$RemoverPasta,
    [switch]$TodosUsuarios,
    [switch]$Forcar,
    [switch]$NaoFecharClaude,
    [string]$NomeServidorMcp = "mcp-sql-ceosoftware"
)

$ErrorActionPreference = "Stop"
$pastaInstalacao = $PSScriptRoot
$venv = Join-Path $pastaInstalacao ".venv"
$usuarioWindows = "$env:USERDOMAIN\$env:USERNAME"
$problemas = 0

# Nomes usados por versoes anteriores: removidos para nao ficar o mesmo servidor registrado duas vezes
$nomesAntigos = @("sqlserver-ceosoftware" | Where-Object { $_ -ne $NomeServidorMcp })
$nomesRemover = @($NomeServidorMcp) + $nomesAntigos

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
Write-Host "Servidor MCP:       $NomeServidorMcp"
Write-Host "Configuracoes:      $(if ($pastasConfig) { $pastasConfig -join ', ' } else { '(nenhuma encontrada)' })"
Write-Host "Logs:               $(if ($ManterLogs) { 'mantidos' } else { 'removidos' })"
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
    })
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
$claude = Get-Command claude -ErrorAction SilentlyContinue
if (-not $claude -and (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) {
    $claude = Get-Command "$env:USERPROFILE\.local\bin\claude.exe"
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

# 5. Configuracao (senha cifrada + selo) e logs
Write-Host "5. Removendo configuracao..." -ForegroundColor Cyan
foreach ($pasta in $pastasConfig) {
    if ($ManterLogs) {
        foreach ($arquivo in @("config.json", "config.tmp")) {
            $alvo = Join-Path $pasta $arquivo
            if (Test-Path -LiteralPath $alvo) {
                Remove-Item -LiteralPath $alvo -Force -Confirm:$false
                Write-Host "Removido: $alvo" -ForegroundColor Green
            }
        }
        Write-Host "Logs mantidos em: $(Join-Path $pasta 'logs')"
    } else {
        Remove-Pasta $pasta "configuracao e logs"
        $pai = Split-Path $pasta -Parent  # ...\CEOSoftware: so remove se ficou vazia
        if ((Test-Path -LiteralPath $pai) -and -not (Get-ChildItem -LiteralPath $pai -Force)) {
            Remove-Item -LiteralPath $pai -Force -Confirm:$false
        }
    }
}

# 6. Ambiente .venv / pasta de instalacao
Write-Host "6. Removendo arquivos do programa..." -ForegroundColor Cyan
if ($RemoverPasta) {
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
    $instalacaoJson = Join-Path $pastaInstalacao "instalacao.json"
    if (Test-Path -LiteralPath $instalacaoJson) {
        Remove-Item -LiteralPath $instalacaoJson -Force -Confirm:$false
        Write-Host "Removido: servidor e banco da instalacao ($instalacaoJson)" -ForegroundColor Green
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

if ($problemas -gt 0) {
    Write-Host "=== Desinstalacao concluida com $problemas aviso(s) acima ===" -ForegroundColor Yellow
    exit 2
}
Write-Host "=== Desinstalacao concluida ===" -ForegroundColor Green
Write-Host "Confira com: claude mcp list / codex mcp list (sessoes ja abertas precisam ser reiniciadas)."
