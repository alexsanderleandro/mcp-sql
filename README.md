# MCP SQL Server (somente leitura) para Claude Code

> Versão: 26.12.11 rev. 3

Servidor MCP instalado **na máquina do usuário** (pode estar em várias máquinas da rede). Ele deixa o Claude Code (e o Claude Desktop) consultar o banco do ERP. Aplica as mesmas regras de segurança e sanitização do CSAgente: os módulos `mcpsql/sql_guard.py` e `mcpsql/sanitizador.py` são cópias dos de `CSAgente/common/`.

## Instalação (em cada máquina, com o usuário que vai usar o Claude)

A instalação parte de uma máquina **sem nenhum requisito** e **não precisa de administrador**. O que já existir é aproveitado; o que faltar é resolvido só para o usuário.

| Requisito | Se já existir | Se faltar |
|---|---|---|
| Python 3.10+ | usa o existente (prefere 3.13) | baixa o instalador oficial do python.org (ou usa o da pasta `instaladores\`), confere a assinatura digital da Python Software Foundation e instala **só para o usuário** (no Windows Server 2012 R2 / 8.1, o 3.11, último que roda neles) |
| Dependências | o `.venv` que já funciona é mantido | cria o `.venv` na pasta e baixa do PyPI (ou usa a pasta `pacotes\`) |
| Driver ODBC | usa o melhor instalado: 18, 17 ou Native Client | usa o "SQL Server", que vem com o Windows |

O download passa pelo proxy da empresa com a credencial do usuário do Windows; se o acesso direto falhar, tenta pelo BITS. Se a máquina não tiver acesso ao python.org, use a pasta `instaladores\` (ver "Máquinas sem internet"). Se uma política do Windows (GPO/AppLocker) bloquear instaladores no perfil, o instalador avisa e grava o log em `%TEMP%\mcp-sql-instalacao-python.log`.

Fica fora do instalador o próprio **Claude Desktop ou Claude Code**: ele precisa estar instalado e ter sido aberto uma vez com o usuário antes. Sem isso, o instalador avisa que não o encontrou e não registra o servidor.

Pré-requisito do banco, uma vez por servidor SQL e feito pelo DBA: rodar `criar_logins_csagente.sql` como sysadmin. É o mesmo script do CSAgente, e as contas são as mesmas.

```powershell
# copie a pasta para dentro do perfil do usuário, ex.: %USERPROFILE%\CEOSoftware\mcp-sql
powershell -ExecutionPolicy Bypass -File .\instalar.ps1
```

Se a pasta veio de download ou da rede e o Windows bloquear os scripts, rode antes `Get-ChildItem -Recurse | Unblock-File` dentro dela.

O instalador:
1. abre um **formulário** onde o analista informa:
   - o **servidor SQL** e o **banco de dados**, com sugestões do `C:\CEOSoftware\CSLogin.xml`;
   - a confirmação de que o Windows está com o usuário que vai usar o Claude.

   Os dados são gravados em `instalacao.json`, na pasta da instalação, sem senha. Esse arquivo pré-preenche o formulário na próxima vez e é a base padrão do `configurar.py`;
2. encontra ou instala o Python, só para o usuário (tabela acima);
3. cria um `.venv` próprio, sem instalar nada no Python global, e escolhe o driver ODBC;
4. roda o `configurar.py` no console, já com o servidor e o banco do formulário:
   - senha de `csagente_login`, usada só para validar o login e **não gravada**;
   - **usuário e senha do ERP**, validados pela `csspValidaSenha` (usuário ativo e gerente);
   - escolha de uma das empresas de `EmpresasAutorizado`;
   - senha de `csagente_leitura`: a conexão é testada e as permissões conferidas no banco;
5. registra o servidor no Claude Code (`claude mcp add --scope user mcp-sql-ceosoftware`) e no Claude Desktop, se ele estiver instalado. Nenhuma senha vai para esses arquivos de configuração. Se a máquina tiver o registro com o nome antigo (`sqlserver-ceosoftware`), ele é removido, para o servidor não aparecer duas vezes;
6. encerra o Claude Desktop, se estiver aberto, para ele carregar o servidor ao ser aberto de novo (ver abaixo).

Outros comandos:

| Para | Comando |
|---|---|
| Trocar empresa ou base | `.\instalar.ps1 -SomenteConfigurar` (abre o formulário de novo) |
| Instalar sem formulário (automatizado) | `.\instalar.ps1 -Servidor "SRV\INST" -Banco "ERP"` |
| Tudo no console (ex.: sessão remota sem tela) | `.\instalar.ps1 -SemFormulario` |
| Não encerrar o Claude Desktop no final | `.\instalar.ps1 -NaoFecharClaude` (vale também no `desinstalar.ps1`) |
| Ver a configuração atual | `.\.venv\Scripts\python.exe configurar.py --mostrar` |
| Testar conexão e permissões | `.\.venv\Scripts\python.exe configurar.py --testar` |
| Aceitar usuários que não são gerentes | `.\instalar.ps1 -NaoExigirGerente` |
| Outra versão do Python a baixar, quando a máquina não tiver | `.\instalar.ps1 -VersaoPython 3.13.14` |
| Regras das consultas (modo estrito, tabelas globais...) | `configurar.py --help` |

**Encerramento do Claude Desktop:** os dois scripts encerram só os processos do Claude Desktop (`...\WindowsApps\Claude_*\app\Claude.exe` ou `%LOCALAPPDATA%\AnthropicClaude\`), e só na sessão do Windows atual. Não usam `taskkill /IM claude.exe`, porque o Claude Code (CLI e extensão do VS Code) também se chama `claude.exe` e as sessões abertas seriam derrubadas. As sessões do Claude Code já abertas continuam rodando: o servidor aparece (ou some) nas próximas sessões.

### Servidor de terminais (TS) sem administrador

Cada usuário instala logado com o próprio usuário, na **própria cópia da pasta**, dentro do perfil (ex.: `%USERPROFILE%\CEOSoftware\mcp-sql`):
- **Por que cada um com a sua cópia:** sem administrador, o Python e o `.venv` ficam no perfil de quem instalou e não funcionam para os outros usuários.
- **Se a pasta for compartilhada:** quando o instalador encontra um `.venv` criado por outro usuário, ele para e explica como corrigir, em vez de quebrar a instalação do colega.
- **Local proibido:** a pasta do programa não pode ser `%LOCALAPPDATA%\CEOSoftware\mcp-sql`, que é a pasta da configuração. O instalador recusa esse local.
- **Encerramento do Claude Desktop:** só afeta a sessão de quem está instalando.

Depois da instalação, abra o Claude Desktop e confira o servidor `mcp-sql-ceosoftware`. Quando o Claude inicia o servidor, o log do usuário recebe uma linha `inicio versao=...`.

Sem administrador, quem tem acesso à própria pasta pode alterar o código das validações. A barreira que o usuário não contorna continua sendo a conta `csagente_leitura` no SQL Server (ver "Diferenças em relação ao CSAgente").

### Máquinas sem internet

Prepare as pastas opcionais numa máquina com internet e copie junto com o programa:

```powershell
# instalador oficial do Python (a versão padrão do instalar.ps1 é a 3.13.14)
mkdir instaladores
Invoke-WebRequest https://www.python.org/ftp/python/3.13.14/python-3.13.14-amd64.exe -OutFile instaladores\python-3.13.14-amd64.exe

# dependências para Python 3.13 / Windows 64 bits
python -m pip download -r requirements.txt -d pacotes --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp
```

As dependências da pasta `pacotes\` precisam ser da mesma versão de Python que vai rodar na máquina. Se ela já tiver outro Python (ex.: 3.12), gere os pacotes também para essa versão.

### Configuração e log

A configuração fica em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\config.json` e o log de auditoria em `...\mcp-sql\logs\mcp-sql.log`.

## Desinstalação

Rode na máquina, com o usuário que usava o Claude:

```powershell
.\desinstalar.ps1                 # pede confirmação
.\desinstalar.ps1 -ManterLogs     # mantém o log de auditoria
.\desinstalar.ps1 -RemoverPasta   # apaga também a pasta de instalação
```

O script:
1. encerra só os processos do servidor MCP desta instalação, que travam os arquivos do `.venv`;
2. remove o registro do Claude Code e do Claude Desktop (guarda uma cópia `.bak` do config do Desktop);
3. apaga a configuração (senha cifrada e selo) e os logs;
4. apaga o `.venv` e o `instalacao.json`, ou a pasta inteira com `-RemoverPasta`;
5. encerra o Claude Desktop, se estiver aberto.

O script **não** remove:
- o Python e o driver ODBC, que podem ser usados por outros programas, como o ERP. Se o Python foi instalado pelo `instalar.ps1`, ele fica só no perfil do usuário e pode ser removido em Configurações > Aplicativos, sem administrador;
- os logins `csagente_*` do SQL Server, que são compartilhados com o CSAgente e com as outras máquinas.

Com o PowerShell como administrador, `.\desinstalar.ps1 -TodosUsuarios -Forcar` apaga a configuração de todos os usuários da máquina. O registro no Claude Code de cada outro usuário continua lá, mas sem configuração e sem `.venv` o servidor deixa de funcionar. Cada usuário pode limpar o próprio registro com `claude mcp remove mcp-sql-ceosoftware --scope user`. O desinstalador também remove o registro com o nome antigo (`sqlserver-ceosoftware`), se existir.

## Segurança em camadas

| # | Camada | Onde | O que garante |
|---|---|---|---|
| 1 | Login do ERP | `configurar.py`, `mcpsql/erp.py` | Só usuário ativo (e gerente) com a senha validada pela `csspValidaSenha`. A empresa sai de `EmpresasAutorizado`. |
| 2 | Configuração selada | `mcpsql/configuracao.py`, `mcpsql/cofre.py` | A senha de leitura fica cifrada com DPAPI e só abre para aquele usuário naquela máquina. Um selo DPAPI cobre a empresa, a base e as regras: editar o arquivo à mão faz o servidor recusar a configuração. As regras **não** vêm de variáveis de ambiente. |
| 3 | Conta somente leitura conferida | `mcpsql/conexao.py` | Antes da primeira ferramenta, o servidor confere no banco que a conta não é sysadmin, db_owner nem db_datawriter, não tem INSERT/UPDATE/DELETE/ALTER e **não lê `Usuarios`**. Se tiver qualquer uma dessas permissões, tudo fica bloqueado. Isso cobre o `DENY` perdido numa atualização do ERP (ver `reaplicar_permissoes_pos_atualizacao.sql`). |
| 4 | Validação do SQL | `mcpsql/sql_guard.py` | Igual ao CSAgente: um único SELECT/WITH, sem palavras proibidas, sem outro banco, sem `sys`, sem tabelas bloqueadas, sem colunas sensíveis nem `SELECT *`, e com filtro obrigatório por empresa. |
| 5 | Conexão | `mcpsql/conexao.py` | `ApplicationIntent=ReadOnly`, autocommit, timeout por consulta e connection string com todos os valores escapados. |
| 6 | Sanitizador | `mcpsql/sanitizador.py` | Coluna sensível sai mascarada pelo nome. CPF, CNPJ e e-mail saem mascarados no conteúdo e nas mensagens de erro. |
| 7 | Limites de resposta | `mcpsql/servidor.py` | Até 500 linhas, 2.000 caracteres por texto e 60.000 por resposta. Os textos são cortados **depois** do mascaramento, para um corte não deixar meio CPF sem máscara. |
| 8 | Dados não são instruções | instruções do servidor | O Claude é orientado a tratar o conteúdo do banco como dado e ignorar textos que peçam para executar comandos ou mexer em arquivos. |
| 9 | Auditoria | `logs/mcp-sql.log` | Registra usuário do ERP, usuário do Windows, empresa, ferramenta e SQL final, com mascaramento e sem os dados. |

### Diferenças em relação ao CSAgente

- **Não há servidor central.** O processo roda com a conta do próprio usuário, então o selo, o filtro de empresa e as regras impedem erros da IA e uso casual, mas não um usuário decidido a contorná-los na própria máquina. A barreira que ele **não** contorna é a conta `csagente_leitura` no SQL Server, e por isso o servidor confere essa conta e se recusa a trabalhar se ela tiver permissões demais.
- **Todo resultado vai para a Anthropic**, como no CSAgente. Por isso as colunas sensíveis e o mascaramento por conteúdo vêm ligados por padrão.
- **No Claude Code a IA tem outras ferramentas** (terminal, arquivos). Um texto malicioso gravado no banco pode tentar induzi-la a usá-las. As permissões do Claude Code continuam pedindo confirmação, e as instruções do servidor reforçam que dados não são ordens.

## Versionamento

A versão fica em `version.py` no formato `AA.MM.DD rev. N`. Antes de cada commit ou entrega, rode:

```powershell
.\.venv\Scripts\python.exe update_version.py
```

No mesmo dia ele incrementa a revisão; num dia novo volta para `rev. 1`. Ele também atualiza a linha `> Versão:` no topo deste README. A versão aparece:
- para o Claude, no campo `version` do servidor MCP;
- no log de auditoria, a cada início do servidor;
- no `configurar.py` e no `configurar.py --mostrar`;
- no início do `instalar.ps1` e do `desinstalar.ps1`.

## Desenvolvimento

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Qualquer correção em `sql_guard.py` ou `sanitizador.py` deve ser feita também no CSAgente, e vice-versa. Os testes `tests/test_sql_guard.py` e `tests/test_sanitizador.py` também vieram de lá.
