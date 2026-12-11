<#
  Instalacao do MCP SQL Server (somente leitura) para Claude Code / Claude Desktop.

  Rode NA MAQUINA e COM O USUARIO DO WINDOWS que vai usar o Claude:
  a senha da conta de leitura e cifrada com DPAPI e so abre para esse usuario.

  Recomendado: copiar esta pasta para um local onde so administradores gravam
  (ex.: C:\CEOSoftware\mcp-sql), para que o codigo das validacoes nao possa ser alterado.

  O servidor SQL e o banco sao informados num formulario (gravados em instalacao.json,
  que pre-preenche o formulario na proxima vez). O login do ERP e as senhas das contas
  SQL continuam sendo pedidos no console, pelo configurar.py.

  Exemplos:
    .\instalar.ps1                                                     # abre o formulario
    .\instalar.ps1 -Servidor "SERVIDOR\INSTANCIA" -Banco "CEOSOFTWARE" # sem formulario
    .\instalar.ps1 -SomenteConfigurar          # trocar empresa/base sem reinstalar
    .\instalar.ps1 -SemFormulario              # tudo no console (ex.: sessao remota sem tela)
    .\instalar.ps1 -NaoFecharClaude            # nao encerra o Claude Desktop no final
#>
param(
    [string]$Servidor,
    [string]$Banco,
    [switch]$NaoExigirGerente,
    [switch]$SomenteConfigurar,
    [switch]$SemFormulario,
    [switch]$SemClaudeCode,
    [switch]$SemClaudeDesktop,
    [switch]$NaoFecharClaude,
    [string]$NomeServidorMcp = "mcp-sql-ceosoftware"
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$scriptServidor = Join-Path $PSScriptRoot "servidor_sql.py"
$arquivoInstalacao = Join-Path $PSScriptRoot "instalacao.json"
$cslogin = "C:\CEOSoftware\CSLogin.xml"
$usuarioWindows = "$env:USERDOMAIN\$env:USERNAME"

# Nomes usados por versoes anteriores: removidos para nao ficar o mesmo servidor registrado duas vezes
$nomesAntigos = @("sqlserver-ceosoftware" | Where-Object { $_ -ne $NomeServidorMcp })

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

function Read-BaseSalva {
    <#
    .SYNOPSIS
    Le o servidor e o banco gravados na instalacao anterior (instalacao.json).
    .DESCRIPTION
    Usado para pre-preencher o formulario. Arquivo ausente, invalido ou com valores fora das regras e ignorado.
    .OUTPUTS
    Objeto com servidor, banco, gravado_em e gravado_por, ou $null.
    #>
    if (-not (Test-Path -LiteralPath $arquivoInstalacao)) { return $null }
    try {
        $j = Get-Content -LiteralPath $arquivoInstalacao -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not (Test-Base "$($j.servidor)" "$($j.banco)")) { return $j }
    } catch { }
    return $null
}

function Save-Base([string]$servidor, [string]$banco) {
    <#
    .SYNOPSIS
    Grava o servidor e o banco informados pelo analista em instalacao.json, na pasta da instalacao.
    .DESCRIPTION
    Nao grava senha. O arquivo pre-preenche o formulario na proxima vez e e a base padrao do configurar.py.
    Uma falha de gravacao (ex.: pasta sem permissao) so gera aviso: a instalacao continua.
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
    try {
        [System.IO.File]::WriteAllText($arquivoInstalacao, ($dados | ConvertTo-Json), [System.Text.UTF8Encoding]::new($false))
        Write-Host "Servidor e banco gravados em $arquivoInstalacao" -ForegroundColor Green
    } catch {
        Write-Host "AVISO: nao foi possivel gravar $arquivoInstalacao ($($_.Exception.Message)). A instalacao continua." -ForegroundColor Yellow
    }
}

function Show-FormularioBase([string]$servidorInicial, [string]$bancoInicial) {
    <#
    .SYNOPSIS
    Abre o formulario em que o analista informa o servidor SQL e o banco de dados.
    .DESCRIPTION
    Os campos tem autocompletar a partir do CSLogin.xml (bancos filtrados pelo servidor digitado).
    Exige confirmar que o Windows esta com o usuario que vai usar o Claude, porque a senha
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
    $form.Text = "MCP SQL Server - Instalação"
    $form.StartPosition = "CenterScreen"
    $form.FormBorderStyle = "FixedDialog"
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    $form.TopMost = $true
    $form.Font = New-Object System.Drawing.Font("Segoe UI", 9)
    $form.ClientSize = New-Object System.Drawing.Size(480, 330)

    $titulo = New-Object System.Windows.Forms.Label
    $titulo.Text = "Banco de dados do ERP que o Claude vai consultar (somente leitura)"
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
    $chkUsuario.Text = "Confirmo que o Windows está com o usuário que vai usar o Claude nesta máquina: $usuarioWindows (a configuração e a senha cifrada valem só para ele)."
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
            $erro = "Confirme o usuário do Windows. Se não for o usuário que vai usar o Claude, cancele, entre no Windows com ele e rode o instalador de novo."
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

# Servidor e banco: parametros, formulario ou (com -SemFormulario) escolha no console pelo configurar.py
if ($Servidor -or $Banco) {
    $erro = Test-Base $Servidor $Banco
    if ($erro) { Write-Host "ERRO: $erro" -ForegroundColor Red; exit 1 }
}
if (($Servidor -and $Banco) -or $SemFormulario) {
    $resposta = Read-Host "Este e o usuario que vai usar o Claude nesta maquina? (S/N)"
    if ($resposta -notmatch '^[sS]') {
        Write-Host "Entre no Windows com o usuario correto e rode o instalador novamente." -ForegroundColor Yellow
        exit 1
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
    if (-not $escolha) { Write-Host "Instalacao cancelada." -ForegroundColor Yellow; exit 1 }
    $Servidor = $escolha.Servidor
    $Banco = $escolha.Banco
}
if ($Servidor -and $Banco) {
    Write-Host "Base: $Servidor - $Banco" -ForegroundColor Green
    Save-Base $Servidor $Banco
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

if (-not $SomenteConfigurar) {
    # 1. Python
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        Write-Host "1. Python nao encontrado. Instalando Python 3.13 via winget..." -ForegroundColor Yellow
        Invoke-Nativo "instalar Python" { winget install -e --id Python.Python.3.13 --scope machine --silent --accept-package-agreements --accept-source-agreements }
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
    } else {
        Write-Host "1. Python ja esta instalado." -ForegroundColor Green
    }
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        Write-Host "ERRO: Python nao localizado apos a instalacao. Feche o PowerShell, abra de novo e rode este script outra vez." -ForegroundColor Red
        exit 1
    }

    # 2. Ambiente isolado (.venv) com as dependencias: nada e instalado no Python global
    Write-Host "2. Criando ambiente isolado e instalando dependencias..." -ForegroundColor Cyan
    if (-not (Test-Path $venvPython)) { Invoke-Nativo "criar .venv" { python -m venv .venv } }
    Invoke-Nativo "atualizar pip" { & $venvPython -m pip install --disable-pip-version-check -q --upgrade pip }
    Invoke-Nativo "instalar dependencias" { & $venvPython -m pip install --disable-pip-version-check -q -r requirements.txt }

    # 3. Driver ODBC
    Write-Host "3. Verificando driver ODBC do SQL Server..." -ForegroundColor Cyan
    $drivers = & $venvPython -c "import pyodbc; print('|'.join(pyodbc.drivers()))"
    if ($drivers -notmatch "ODBC Driver 1[78] for SQL Server") {
        Write-Host "Driver ODBC nao encontrado. Instalando Microsoft ODBC Driver 17 via winget..." -ForegroundColor Yellow
        Invoke-Nativo "instalar driver ODBC" { winget install -e --id Microsoft.msodbcsql.17 --silent --accept-package-agreements --accept-source-agreements }
    } else {
        Write-Host "Driver ODBC confirmado." -ForegroundColor Green
    }
}

if (-not (Test-Path $venvPython)) {
    Write-Host "ERRO: ambiente .venv nao encontrado. Rode o instalador sem -SomenteConfigurar." -ForegroundColor Red
    exit 1
}

# 4. Login do ERP, empresa e conta de leitura (gravados cifrados para este usuario)
Write-Host "4. Configuracao (login do ERP e empresa)..." -ForegroundColor Cyan
$argsConfig = @("configurar.py")
$drivers = & $venvPython -c "import pyodbc; print('|'.join(pyodbc.drivers()))"
if ($drivers -notmatch "ODBC Driver 17 for SQL Server" -and $drivers -match "ODBC Driver 18 for SQL Server") {
    $argsConfig += @("--driver", "ODBC Driver 18 for SQL Server")
}
if ($Servidor) { $argsConfig += @("--servidor", $Servidor) }
if ($Banco) { $argsConfig += @("--banco", $Banco) }
if ($NaoExigirGerente) { $argsConfig += "--nao-exigir-gerente" }
& $venvPython @argsConfig
if ($LASTEXITCODE -ne 0) {
    Write-Host "Configuracao nao concluida. Corrija o problema acima e rode: .\instalar.ps1 -SomenteConfigurar" -ForegroundColor Red
    exit 1
}

# 5. Claude Code (escopo do usuario: disponivel em qualquer pasta). Nenhuma senha vai para o ~/.claude.json.
if (-not $SemClaudeCode) {
    Write-Host "5. Registrando no Claude Code..." -ForegroundColor Cyan
    $claude = Get-Command claude -ErrorAction SilentlyContinue
    if (-not $claude -and (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) {
        $claude = Get-Command "$env:USERPROFILE\.local\bin\claude.exe"
    }
    if ($claude) {
        $ErrorActionPreference = "Continue"  # no PS 5.1, stderr de comando nativo viraria excecao
        foreach ($nome in @($NomeServidorMcp) + $nomesAntigos) {
            & $claude.Source mcp remove $nome --scope user *> $null  # ok se nao existia
        }
        & $claude.Source mcp add --scope user $NomeServidorMcp -- $venvPython $scriptServidor
        $codigo = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($codigo -eq 0) {
            Write-Host "Claude Code configurado (servidor '$NomeServidorMcp', escopo do usuario)." -ForegroundColor Green
        } else {
            Write-Host "AVISO: falha ao registrar no Claude Code. Rode manualmente:" -ForegroundColor Yellow
            Write-Host "  claude mcp add --scope user $NomeServidorMcp -- `"$venvPython`" `"$scriptServidor`""
        }
    } else {
        Write-Host "AVISO: Claude Code nao encontrado neste usuario. Depois de instala-lo, rode:" -ForegroundColor Yellow
        Write-Host "  claude mcp add --scope user $NomeServidorMcp -- `"$venvPython`" `"$scriptServidor`""
    }
}

# 6. Claude Desktop (se estiver instalado para este usuario)
if (-not $SemClaudeDesktop) {
    Write-Host "6. Verificando Claude Desktop..." -ForegroundColor Cyan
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
        $servidorMcp = [PSCustomObject]@{ command = $venvPython; args = @($scriptServidor) }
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
    }
    if (-not $configurado) {
        Write-Host "Claude Desktop nao encontrado para este usuario (ok se so usar o Claude Code)." -ForegroundColor DarkGray
    }
}

# 7. Encerra o Claude Desktop para ele carregar o servidor ao abrir (o Claude Code nao e encerrado)
if (-not $SemClaudeDesktop -and -not $NaoFecharClaude) {
    Write-Host "7. Encerrando o Claude Desktop..." -ForegroundColor Cyan
    $qtd = Stop-ClaudeDesktop
    if ($qtd -gt 0) {
        Write-Host "Claude Desktop encerrado ($qtd processo(s)). Abra-o de novo para carregar o servidor." -ForegroundColor Yellow
    } else {
        Write-Host "Claude Desktop nao estava aberto." -ForegroundColor DarkGray
    }
}

Write-Host "=== Instalacao concluida ===" -ForegroundColor Green
Write-Host "No Claude Code, confira com: claude mcp list   (ou /mcp dentro de uma sessao)"
Write-Host "Sessoes do Claude Code ja abertas nao foram encerradas: o servidor aparece nas proximas sessoes."
Write-Host "Trocar empresa/base:   .\instalar.ps1 -SomenteConfigurar"
Write-Host "Ver configuracao:      .\.venv\Scripts\python.exe configurar.py --mostrar"
Write-Host "Desinstalar:           .\desinstalar.ps1"
