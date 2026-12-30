# MCP SQL Server (somente leitura) para Claude, Codex e Antigravity

> Versão: 26.12.30 rev. 8

Servidor MCP instalado **na máquina do usuário** (pode estar em várias máquinas da rede). Ele deixa a IA do usuário consultar o banco do ERP, no aplicativo que ele preferir: Claude Code, Claude Desktop, OpenAI Codex ou Google Antigravity. Aplica as mesmas regras de segurança e sanitização do CSAgente: os módulos `mcpsql/sql_guard.py` e `mcpsql/sanitizador.py` são cópias dos de `CSAgente/common/`.

## Aplicativos de IA compatíveis

O servidor é o mesmo para todos: MCP local via stdio, com as mesmas barreiras de segurança. O instalador registra o servidor nos quatro aplicativos e o usuário conecta o provedor de sua preferência:

| Aplicativo | Onde o instalador registra | Como conferir |
|---|---|---|
| Claude Code | `claude mcp add --scope user` | `claude mcp list` ou `/mcp` numa sessão nova |
| Claude Desktop | `claude_desktop_config.json` | abrir de novo o Claude Desktop (o instalador o encerra) |
| OpenAI Codex (CLI, extensão de IDE e app) | `%USERPROFILE%\.codex\config.toml` (ou `%CODEX_HOME%`) | `codex mcp list` ou `/mcp` numa sessão nova |
| Google Antigravity (IDE, app e CLI `agy`) | `%USERPROFILE%\.gemini\config\mcp_config.json` | painel do agente > ... > MCP Servers > Manage MCP Servers |

- **Aplicativo ainda não instalado:** no Codex e no Antigravity o registro é gravado mesmo assim e vale quando o usuário instalar o aplicativo. O Claude Code e o Claude Desktop precisam estar instalados na hora; senão, o instalador mostra o comando para registrar depois.
- **Arquivos que o instalador altera:**
  - os outros servidores e configurações do usuário são mantidos;
  - antes de alterar um arquivo, o instalador grava uma cópia `.bak`;
  - um arquivo inválido (TOML ou JSON quebrado) não é alterado: o instalador avisa.
- **Arquivo de versões antigas do Antigravity:** se existir `.gemini\antigravity\mcp_config.json`, ele também é atualizado.
- **Codex:** o registro já sai com `startup_timeout_sec = 30` e `tool_timeout_sec = 120`. O padrão do Codex (10 s para iniciar) pode não bastar num TS carregado.
- **Só alguns aplicativos:** `.\instalar.cmd -SemCodex -SemAntigravity` (ou `-SemClaudeCode`, `-SemClaudeDesktop`).
- **Auditoria:** o log registra qual aplicativo fez cada chamada (campo `cliente`, com o nome que o próprio aplicativo informa ao conectar).

Para registrar à mão (ex.: o arquivo estava inválido), use o caminho do Python do `.venv` e do `servidor_sql.py` da instalação:

```toml
# %USERPROFILE%\.codex\config.toml
[mcp_servers.mcp-sql-ceosoftware]
command = "C:\\Users\\USUARIO\\CEOSoftware\\mcp-sql\\.venv\\Scripts\\python.exe"
args = ["C:\\Users\\USUARIO\\CEOSoftware\\mcp-sql\\servidor_sql.py"]
startup_timeout_sec = 30
tool_timeout_sec = 120
```

```json
// %USERPROFILE%\.gemini\config\mcp_config.json
{
  "mcpServers": {
    "mcp-sql-ceosoftware": {
      "command": "C:\\Users\\USUARIO\\CEOSoftware\\mcp-sql\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Users\\USUARIO\\CEOSoftware\\mcp-sql\\servidor_sql.py"]
    }
  }
}
```

## Licença

O MCP só fica disponível, em qualquer aplicativo de IA, com uma **licença do CSAgente do tipo `Anthropic/OpenAI/Google`**, gerada pelo CSLicenca (aba Licença CSAgente). A licença precisa estar **ativa e na validade**, incluir o **CNPJ de cada empresa configurada** e o **usuário do ERP** que fez o login no `configurar.py`.

- **Onde fica:** o arquivo `.key` vai para `C:\CEOSoftware\mcp-ceosoftware`. Para copiar com as permissões certas, use o `-Licenca` já na instalação (passo 4 do "Passo a passo") ou, depois dela, `.\instalar.cmd -SomenteConfigurar -Licenca "<caminho do .key>"`: a licença fica legível e regravável por todos os usuários da máquina ou do TS (para a atualização automática, abaixo). O `instalar.ps1` libera essa gravação também nos `.key` que já estão na pasta, a cada execução.
- **Como é validada:** online, pela CSAPI (`POST /csagente/validar-licenca`). A requisição leva também a versão do programa e o perfil (nome, servidor SQL e banco), que a CSAPI registra para o painel do CSLicenca; eles nunca mudam o resultado da licença. A CSAPI confere no banco se a licença existe, se o token é o atual, se está ativa, se está na validade e se o usuário está na lista. O token é assinado com a `MASTER_KEY` do CSLicenca, e essa chave não vai para a máquina do cliente: quem tem a chave para conferir a assinatura também consegue gerar licenças.
- **Atualização automática do `.key`:** cada gravação da licença no CSLicenca gera um token novo. Quando o `.key` da máquina tem um token anterior da mesma licença (substituído há até 180 dias), a CSAPI valida a licença atual e devolve o token novo, e o mcp-sql regrava o `.key` sozinho com os dados atuais (CNPJs, usuários, validade). Um CNPJ incluído na licença também entra assim, sem copiar arquivo. Se o usuário do Windows não puder gravar o arquivo, o MCP funciona do mesmo jeito e avisa para rodar o `.\instalar.cmd` com quem copiou a licença. Requer a `migration_csagente_v3.sql` do CSLicenca no banco.
- **Quando:** cada vez que o aplicativo de IA abre (ele inicia o servidor MCP) e de novo quando o dia vira com o aplicativo aberto.
- **Sem internet ou com a CSAPI fora do ar:** vale a última validação bem-sucedida, se foi **no mesmo dia** e a validade não venceu. No dia seguinte, o MCP só volta depois de validar online de novo. O registro dessa validação fica em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\licenca.json`, selado com DPAPI e sem o token.
- **Com a licença recusada:** o aplicativo mostra só a ferramenta `situacao_licenca`, que informa o motivo (vencida, desativada, usuário fora da licença, token antigo, sem arquivo...) e o que fazer. Ela também verifica de novo na hora, por exemplo depois de copiar o `.key` novo. As ferramentas de consulta respondem "MCP indisponível" com o mesmo motivo.
- **Na virada do dia:** a próxima chamada confere a licença de novo. Se ela deixou de valer, a chamada é recusada e o servidor pede ao aplicativo para atualizar a lista de ferramentas. Aplicativos que não atendem a esse pedido continuam mostrando as ferramentas, mas elas respondem "MCP indisponível".
- **Conferir na linha de comando:** `configurar.py --testar` valida a licença online (código de saída 2 se ela não estiver liberada), e `configurar.py --mostrar` mostra os arquivos encontrados e a última validação. O `configurar.py` também valida a licença ao final da configuração, mas a grava mesmo sem licença.
- **Limite:** o mcp-sql é código Python na máquina do usuário. A verificação impede o uso sem licença por quem usa o aplicativo normalmente; quem altera o código-fonte consegue retirá-la.

Motivos de recusa e o que fazer. Eles aparecem no final do `instalar.ps1`, no `configurar.py --testar` e na ferramenta `situacao_licenca`:

| Motivo | O que significa | O que fazer |
|---|---|---|
| `licenca_expirada` | a validade venceu | pedir a renovação e copiar o `.key` novo com `.\instalar.cmd -SomenteConfigurar -Licenca "<arquivo .key>"` |
| `usuario_nao_autorizado` | o usuário do ERP não está na licença | pedir à CEOSoftware para incluir o usuário |
| `token_invalido` | `.key` antigo demais (token substituído há mais de 180 dias, ou licença recriada sem nenhum CNPJ em comum), alterado ou não cadastrado na CSAPI. Sem o API_TOKEN, a CSAPI não diz qual dos três, para não revelar quais CNPJs têm licença | pedir a licença atualizada e copiá-la |
| `licenca_desativada` | a licença foi desativada no CSLicenca | falar com a CEOSoftware |
| `cnpj_nao_licenciado` | o CNPJ de uma empresa configurada não está em nenhum `.key` da pasta comum | conferir a empresa escolhida ou pedir a licença dessa empresa |
| `sem_arquivo` | não há `.key` em `C:\CEOSoftware\mcp-ceosoftware` | copiar a licença com `-SomenteConfigurar -Licenca` |
| `sem_conexao` | a máquina não acessa a CSAPI, ou ela está fora do ar | liberar o acesso à internet. Até lá, vale a validação do mesmo dia |

## Instalação (em cada máquina, com o usuário que vai usar a IA)

A instalação parte de uma máquina **sem nenhum requisito** e **não precisa de administrador**. O que já existir é aproveitado; o que faltar é resolvido só para o usuário.

| Requisito | Se já existir | Se faltar |
|---|---|---|
| Python 3.10+ | usa o existente (prefere 3.13) | baixa o instalador oficial do python.org (ou usa o da pasta `instaladores\`), confere a assinatura digital da Python Software Foundation e instala **só para o usuário** (no Windows Server 2012 R2 / 8.1, o 3.11, último que roda neles) |
| Dependências | o `.venv` que já funciona é mantido | cria o `.venv` na pasta e baixa do PyPI (ou usa a pasta `pacotes\`) |
| Driver ODBC | usa o melhor instalado: 18, 17 ou Native Client | usa o "SQL Server", que vem com o Windows |

O download passa pelo proxy da empresa com a credencial do usuário do Windows; se o acesso direto falhar, tenta pelo BITS. Se a máquina não tiver acesso ao python.org, use a pasta `instaladores\` (ver "Máquinas sem internet"). Se uma política do Windows (GPO/AppLocker) bloquear instaladores no perfil, o instalador avisa e grava o log em `%TEMP%\mcp-sql-instalacao-python.log`.

Ficam fora do instalador os próprios **aplicativos de IA**. O Claude Code e o Claude Desktop precisam estar instalados e ter sido abertos uma vez com o usuário; sem isso, o instalador avisa que não os encontrou. No Codex e no Antigravity o registro fica pronto para quando o usuário instalar o aplicativo (ver "Aplicativos de IA compatíveis").

### Passo a passo

O mesmo roteiro vai no `Instalacao MCP SQL CEOSoftware.html`, dentro do pacote (ver "Pacote de entrega"), para o analista seguir na máquina do cliente.

**O que levar:**
- o pacote `mcp-sql-ceosoftware_<versão>.zip`;
- a licença do cliente, `Licenca_CSAgente_<EMPRESA>_Anthropic-OpenAI-Google.key`, gerada no CSLicenca;
- o `Instalacao MCP SQL CEOSoftware.html`.

**Antes de começar, confira:**
- [ ] Claude Code ou Claude Desktop instalado e aberto uma vez com o usuário. O Codex e o Antigravity ficam registrados mesmo se ainda não estiverem instalados.
- [ ] Nome do servidor SQL e do banco do ERP. Se o usuário vai consultar vários servidores ou bancos, ver "Vários servidores e bancos (perfis)".
- [ ] O DBA já rodou o `criar_logins_csagente.sql` como sysadmin. É feito uma vez por servidor SQL, com o mesmo script do CSAgente, e as contas são as mesmas.
- [ ] Senhas do `csagente_login` e do `csagente_leitura`.
- [ ] Usuário e senha do ERP: o usuário precisa estar ativo, ser gerente ou usuário do MCP (variável `UsrMCPCEOSoftware` com `Conteudo` = 1 na `UsuariosConfiguracaoVariavel`) e estar incluído na licença.
- [ ] Acesso ao SQL Server e à internet, para validar a licença e baixar o Python e as dependências. Sem internet, ver "Máquinas sem internet".

Faça tudo logado no Windows com o usuário que vai usar a IA, num PowerShell comum (sem administrador). Nos comandos, troque `C:\CEOSoftware\` e os nomes dos arquivos pelos reais.

Os comandos que começam com `.\` (como `.\instalar.cmd`, `.\desinstalar.cmd` e `.\.venv\Scripts\python.exe`) só funcionam com o PowerShell **dentro da pasta `...\mcp-sql`**: o `cd` do passo 2 leva até lá. Se você fechar e reabrir o PowerShell, rode o `cd` de novo antes. Se aparecer `O termo '.\instalar.cmd' não é reconhecido...`, é porque o PowerShell não está nessa pasta.

1. **Copiar** o zip e o `.key` para a máquina, na pasta `C:\CEOSoftware`.
2. **Extrair** o zip dentro do perfil do usuário, com os comandos abaixo ou pelo botão direito no zip > Extrair tudo. A pasta final deve ser `%USERPROFILE%\CEOSoftware\mcp-sql`, com o `instalar.ps1` dentro:

   ```powershell
   Expand-Archive "C:\CEOSoftware\mcp-sql-ceosoftware_<versão>.zip" "$env:USERPROFILE\CEOSoftware" -Force
   cd "$env:USERPROFILE\CEOSoftware\mcp-sql"
   ```
3. **Desbloquear** os arquivos. Os que vêm de outra máquina, de pendrive ou de download costumam vir bloqueados pelo Windows, e aí o PowerShell recusa os scripts:

   ```powershell
   Get-ChildItem -Recurse | Unblock-File
   ```
4. **Instalar**, já copiando a licença para a pasta comum:

   ```powershell
   .\instalar.cmd -Licenca "C:\CEOSoftware\Licenca_CSAgente_<EMPRESA>_Anthropic-OpenAI-Google.key"
   ```

   Num TS, a licença só precisa ser copiada uma vez por máquina. Os outros usuários fazem os passos 2 a 6 e rodam o instalador sem o `-Licenca`:

   ```powershell
   .\instalar.cmd
   ```
5. **Responder** quantos perfis serão instalados (Enter = 1; um por servidor/banco, ver "Vários servidores e bancos") e o nome de cada um (ex.: `matriz`), o formulário (servidor e banco) e as perguntas do console (senhas, usuário do ERP e empresa). No final aparece "Licença liberada". Com mais de um perfil, o formulário e as perguntas se repetem para cada um. Os detalhes estão em "O que o instalador faz".
6. **Conferir** a conexão, as permissões e a licença:

   ```powershell
   .\.venv\Scripts\python.exe configurar.py --testar
   ```

   Deve mostrar "OK: conexão feita..." e "Licença liberada: validade ...". Se a licença for recusada, o motivo e o que fazer estão na tabela da seção "Licença". Depois, abra o aplicativo de IA e confira se o servidor `mcp-sql-ceosoftware` aparece com as ferramentas.

### O que o instalador faz
1. abre um **formulário** onde o analista informa:
   - o **servidor SQL** e o **banco de dados**, com sugestões do `C:\CEOSoftware\CSLogin.xml`;
   - a confirmação de que o Windows está com o usuário que vai usar a IA.

   Os dados são gravados, sem senha, em `C:\CEOSoftware\mcp-ceosoftware\instalacao.json`, comum a todos os usuários da máquina ou do TS. Esse arquivo pré-preenche o formulário dos próximos usuários, então o analista digita o servidor e o banco uma vez só, e é a base padrão do `configurar.py` (ver "Pasta comum");
2. encontra ou instala o Python, só para o usuário (tabela acima);
3. cria um `.venv` próprio, sem instalar nada no Python global, e escolhe o driver ODBC;
4. informa se o usuário consegue gravar na pasta dos logs de acesso, `C:\CEOSoftware\mcp-ceosoftware\Logs`, criada antes do formulário, e se há licença (`.key`) na pasta comum (ver "Pasta comum" e "Licença"). Com `-Licenca`, a licença é copiada antes do formulário;
5. roda o `configurar.py` no console, já com o servidor e o banco do formulário:
   - senha de `csagente_login`, usada só para validar o login e **não gravada**;
   - **usuário e senha do ERP**, validados pela `csspValidaSenha` (usuário ativo e gerente ou usuário do MCP: `PDVGerenteSN` = 1 na `Usuarios`, ou a variável `UsrMCPCEOSoftware` com `Conteudo` = 1 na `UsuariosConfiguracaoVariavel`). Conta de login sem permissão nessa tabela (script SQL antigo), ou base sem ela: só gerentes passam, com aviso do motivo. A regra é conferida de novo no app na primeira pergunta de cada dia (ver "Login do ERP" na tabela de segurança);
   - escolha de uma, de várias ou de todas as empresas de `EmpresasAutorizado` do usuário (ver "Várias empresas na mesma base");
   - senha de `csagente_leitura`: a conexão é testada e as permissões conferidas no banco;
   - validação da licença na CSAPI (só avisa: a configuração é gravada mesmo sem licença);
6. registra o servidor no Claude Code (`claude mcp add --scope user mcp-sql-ceosoftware`) e no Claude Desktop, se ele estiver instalado;
7. registra o servidor no OpenAI Codex e no Google Antigravity (ver "Aplicativos de IA compatíveis").

   Nenhuma senha vai para esses arquivos de configuração. Se a máquina tiver o registro com o nome antigo (`sqlserver-ceosoftware`), ele é removido, para o servidor não aparecer duas vezes;
8. encerra o Claude Desktop, se estiver aberto, para ele carregar o servidor ao ser aberto de novo (ver abaixo). O Codex e o Antigravity não são encerrados: o servidor aparece nas próximas sessões, ou depois de atualizar a lista de servidores MCP no Antigravity.

Outros comandos:

| Para | Comando |
|---|---|
| Trocar empresa ou base de um perfil | `.\instalar.cmd -SomenteConfigurar -Perfil matriz` (abre o formulário de novo; sem `-Perfil`, pergunta qual) |
| Mais perfis, depois da instalação | `.\instalar.cmd` (mostra os perfis que já existem e pergunta quantos novos) ou `.\instalar.cmd -SomenteConfigurar -Perfil <nome novo>` (ver "Vários servidores e bancos") |
| Copiar a licença para a pasta comum | `.\instalar.cmd -SomenteConfigurar -Licenca "C:\CEOSoftware\Licenca_CSAgente_EMPRESA_Anthropic-OpenAI-Google.key"` |
| Instalar sem formulário (automatizado) | `.\instalar.cmd -Servidor "SRV\INST" -Banco "ERP"` |
| Tudo no console (ex.: sessão remota sem tela) | `.\instalar.cmd -SemFormulario` |
| Só criar a procedure da conferência diária onde faltar | `.\.venv\Scripts\python.exe configurar.py --criar-procedure` (o instalador já faz isto no final; `-SemProcedure` desliga) |
| Não encerrar o Claude Desktop no final | `.\instalar.cmd -NaoFecharClaude` (vale também no `desinstalar.ps1`) |
| Não registrar no Codex ou no Antigravity | `.\instalar.cmd -SemCodex` / `-SemAntigravity` |
| Ver a configuração de um perfil | `.\.venv\Scripts\python.exe configurar.py --mostrar --perfil matriz` |
| Testar conexão, permissões e licença | `.\.venv\Scripts\python.exe configurar.py --testar --perfil matriz` |
| Liberar quem atingiu o limite diário de consultas | `.\.venv\Scripts\python.exe configurar.py --zerar-limite --perfil matriz` (ver camada 7a em "Segurança em camadas") |
| Mudar o teto de uso | `.\.venv\Scripts\python.exe configurar.py --limites 50000 --perfil matriz` (`--limite-minuto N` para consultas por minuto; 0 = sem limite) |
| Mudar o limite da planilha do Excel | `.\.venv\Scripts\python.exe configurar.py --limite-exportacao 200000 --perfil matriz` (0 = sem planilha) |
| Aceitar usuários que não são gerentes nem usuários do MCP | `.\instalar.cmd -NaoExigirGerente` |
| Outra versão do Python a baixar, quando a máquina não tiver | `.\instalar.cmd -VersaoPython 3.13.14` |
| Regras das consultas (modo estrito, tabelas globais...) | `configurar.py --help` |

O atalho `.\instalar.cmd` evita o erro de política de execução do PowerShell (ele chama o `instalar.ps1` com `-ExecutionPolicy Bypass` e repassa os mesmos parâmetros). Se até o `.cmd` for recusado, rode direto: `powershell -ExecutionPolicy Bypass -File .\instalar.ps1`, com os mesmos parâmetros.

**Encerramento do Claude Desktop:** os dois scripts encerram só os processos do Claude Desktop (`...\WindowsApps\Claude_*\app\Claude.exe` ou `%LOCALAPPDATA%\AnthropicClaude\`), e só na sessão do Windows atual. Não usam `taskkill /IM claude.exe`, porque o Claude Code (CLI e extensão do VS Code) também se chama `claude.exe` e as sessões abertas seriam derrubadas. As sessões do Claude Code já abertas continuam rodando: o servidor aparece (ou some) nas próximas sessões.

### Várias empresas na mesma base

Na escolha da empresa, o `configurar.py` mostra só as empresas que estão em `Usuarios.EmpresasAutorizado` do usuário do ERP que fez o login. Quando o campo tem só vírgula (`,`), o padrão do ERP para "todas as empresas", aparecem todas as empresas da base; vazio ou NULL não libera nenhuma. Dá para escolher uma (`1`), várias (`1,3`) ou todas (`T`).

- **Consultas:** com várias empresas, o filtro passa a ser `CodEmpresa IN (...)` em toda tabela e view que tem a coluna de empresa. Quando a pergunta envolve tabela ou view com `CodEmpresa` e não diz quais empresas considerar, as instruções mandam a IA **perguntar ao usuário qual ou quais** (ou todas) antes de consultar, filtrar por `CodEmpresa` no SQL e manter a escolha nas próximas perguntas da conversa. Cadastros sem `CodEmpresa` não precisam da pergunta. Com mais de uma empresa escolhida, a IA agrupa por `CodEmpresa` quando a pergunta for por empresa.
- **Licença:** ela precisa incluir o CNPJ de **cada** empresa escolhida. Se uma delas não estiver liberada (fora do `.key`, vencida ou com o usuário fora da licença), o MCP recusa tudo e a mensagem cita a empresa. Para usar só as licenciadas, rode o `configurar.py` de novo e escolha só elas.
- **Registro da última validação:** um por CNPJ (`licenca.json` e `licenca.empresa<código>.json`), para a tolerância sem internet valer para todas no mesmo dia.
- **Empresas em bases diferentes:** aí são perfis (ver abaixo).

### Vários servidores e bancos (perfis)

Quando o usuário precisa consultar mais de uma base, por exemplo 3 servidores na rede, cada um com o seu banco, cada base vira um **perfil**. Todos os perfis ficam na mesma máquina e usam a mesma pasta do programa e o mesmo `.venv`. Cada um tem a sua configuração e aparece como um servidor MCP próprio em cada aplicativo de IA.

**Na instalação:** logo no início, o instalador pergunta quantos perfis serão instalados (Enter = 1) e o **nome de cada um**, mesmo quando é um só (até 24 letras minúsculas, números, `-` ou `_`, ex.: `matriz`, `filial-sp`). Cada perfil aparece nos aplicativos como `mcp-sql-ceosoftware-<nome>`.
- **Ordem:** o 1º é configurado primeiro. No final, o instalador configura os outros, um de cada vez, com o mesmo formulário (servidor e banco), o login do ERP, a empresa e a senha da conta de leitura daquele servidor.
- **Rodar de novo** (atualização ou mais perfis): o instalador mostra os perfis que já existem e **não os altera**. Ele pergunta quantos perfis **novos** instalar: 0 só atualiza o programa; com 2, por exemplo, pede os 2 nomes novos e configura só eles.
- **Reconfigurar um perfil** (trocar empresa, base, senha ou aplicar uma regra nova, como o limite de resposta): `.\instalar.cmd -SomenteConfigurar -Perfil <nome>`. Sem `-Perfil`, ele pergunta qual. Na escolha das empresas, Enter mantém as atuais do perfil; para incluir uma, digite as atuais e a nova. A licença de cada empresa escolhida é conferida na CSAPI antes de gravar: a que estiver fora da licença (ou com o usuário fora dela) não entra.

| | Perfil `matriz` |
|---|---|
| Nome nos aplicativos | `mcp-sql-ceosoftware-matriz` |
| Configuração | `%LOCALAPPDATA%\CEOSoftware\mcp-sql\config_matriz.json` |
| Última validação da licença | `licenca_matriz.json` |
| Servidor e banco do formulário | `C:\CEOSoftware\mcp-ceosoftware\instalacao_matriz.json` |

**Instalações anteriores à 26.12.16 rev. 2** podem ter um perfil sem nome: `mcp-sql-ceosoftware`, com `config.json`, `licenca.json` e `instalacao.json`. Ele continua funcionando e aparece na lista como "sem nome". Para reconfigurá-lo, use `.\instalar.cmd -SomenteConfigurar` sem `-Perfil`.

**Pontos a saber:**
- **Licença:** o `.key` precisa incluir o CNPJ da empresa escolhida em cada perfil. Pode ser um arquivo com vários CNPJs ou vários arquivos na pasta. O usuário do ERP precisa estar na licença e existir no banco de cada perfil.
- **Contas SQL:** o PASSO 0 (`criar_logins_csagente.sql`) precisa ter sido rodado em cada servidor SQL.
- **Como a IA escolhe:** as instruções de cada servidor MCP citam o perfil, o banco, o servidor e a empresa, e avisam que o usuário tem outros perfis. O mesmo `CodEmpresa` em bancos diferentes é outra empresa: se a pergunta não disser qual servidor/banco e qual empresa analisar, a IA **pergunta ao usuário** antes de consultar, mantém a escolha na conversa e não soma nem junta resultados de perfis diferentes sem o usuário pedir (ao comparar, mostra cada um com servidor, banco e empresa). Com mais de um perfil, cada resultado de `consultar_sql` e `exportar_consulta` traz o campo `origem` (servidor, banco e empresas). Uma consulta SQL não cruza perfis. Os outros perfis são lidos dos nomes dos arquivos de configuração ao abrir o aplicativo de IA: depois de incluir ou excluir um perfil, reabra o aplicativo.
- **Tokens:** as instruções e as descrições das ferramentas entram uma vez por perfil em cada conversa.
- **Auditoria:** o log de acesso é o mesmo arquivo do usuário. Cada linha traz o `banco`, e o `inicio` traz o `perfil`.
- **Atualização:** o programa é o mesmo para todos os perfis, então atualizá-lo vale para todos. As configurações não são refeitas: uma regra nova gravada na configuração (ex.: o limite de resposta) só vale num perfil depois de `-SomenteConfigurar -Perfil <nome>`.

### Servidor de terminais (TS) sem administrador

Cada usuário instala logado com o próprio usuário, na **própria cópia da pasta**, dentro do perfil (ex.: `%USERPROFILE%\CEOSoftware\mcp-sql`):
- **Por que cada um com a sua cópia:** sem administrador, o Python e o `.venv` ficam no perfil de quem instalou e não funcionam para os outros usuários.
- **Se a pasta for compartilhada:** quando o instalador encontra um `.venv` criado por outro usuário, ele para e explica como corrigir, em vez de quebrar a instalação do colega.
- **Local proibido:** a pasta do programa não pode ser `%LOCALAPPDATA%\CEOSoftware\mcp-sql`, que é a pasta da configuração. O instalador recusa esse local.
- **Encerramento do Claude Desktop:** só afeta a sessão de quem está instalando.

Depois da instalação, abra o aplicativo de IA do usuário e confira o servidor `mcp-sql-ceosoftware`. Quando o aplicativo inicia o servidor, o log do usuário recebe uma linha `inicio versao=...`.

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

A configuração fica em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\config.json`, separada por usuário: a senha cifrada e a empresa valem só para ele.

### Pasta comum: C:\CEOSoftware\mcp-ceosoftware

O instalador cria esta pasta, sem precisar de administrador quando o usuário pode criar pastas em `C:\CEOSoftware`. Ela é comum a todos os usuários da máquina ou do TS:

| Arquivo | Conteúdo | Quem altera |
|---|---|---|
| `instalacao.json` | servidor SQL e banco informados no formulário (sem senha), com data e usuário que gravou | só quem gravou e os administradores; os outros usuários só leem |
| `*.key` | licença do CSAgente do tipo `Anthropic/OpenAI/Google` (ver "Licença") | só quem copiou e os administradores; os outros usuários só leem |
| `perguntas.json` | perguntas prontas da CEOSoftware (ver "Perguntas prontas") | os usuários alteram o conteúdo (o MCP regrava quando chega uma versão nova); não apagam nem mudam as permissões |
| `Logs\mcp-sql_<usuario>.log` | logs de acesso: um arquivo por usuário do Windows, que gira a cada 5 MB e guarda 5 cópias | cada usuário só o próprio; os administradores leem todos |
| `Logs\instalacoes.log` | histórico de instalações, reconfigurações e desinstalações | os usuários só acrescentam linhas; não apagam nem alteram o histórico |

**Permissões sem herança.** O instalador corta a herança de `C:\CEOSoftware` na pasta `mcp-ceosoftware`, na `Logs`, no histórico e nos logs de acesso. Sem isso, quem tem Controle total em `C:\CEOSoftware`, comum em TS, também teria Controle total sobre os logs e o histórico de todos. Ficam:

- **SYSTEM e Administradores:** Controle total em tudo.
- **Usuários:** em `mcp-ceosoftware`, listam e criam arquivos e pastas, e leem os arquivos criados nela, como a licença; quem cria um arquivo tem Controle total sobre ele. Em `Logs`, só criam arquivos: não listam a pasta nem veem os logs dos colegas. No histórico, só acrescentam linhas.
- **Pasta criada pela versão 26.12.14 rev. 3:** ela não dá leitura aos usuários nos arquivos novos. Por isso, uma licença copiada à mão só pode ser lida por quem a copiou. Copie a licença com `-Licenca`, que aplica as permissões certas no arquivo, ou peça ao administrador para rodar o passo 4 dos comandos abaixo.
- **Dono de cada log de acesso:** Controle total só sobre o próprio arquivo.
- **Quem rodou o instalador primeiro:** é o dono das pastas e do histórico, e a entrada "Direitos do proprietário" (OWNER RIGHTS) o limita aos mesmos direitos dos outros usuários. Por isso, ele também não consegue ver as permissões da `Logs` nem as do histórico: para conferir, use um PowerShell de administrador.

O instalador só aplica as permissões em itens que ainda herdam permissões. Ajustes que o administrador fizer depois não são desfeitos.

- **`instalacao.json` protegido contra troca de servidor:** se qualquer usuário pudesse trocar o servidor do arquivo, o próximo analista digitaria as senhas do ERP e das contas SQL num servidor falso. Por isso, quando outro usuário roda o instalador com outro servidor ou banco, o arquivo comum é mantido (aviso) e a instalação dele usa os valores informados.
- **Histórico de instalações:** cada linha traz a data, o evento (`instalacao`, `reconfiguracao` ou `desinstalacao`) e o resultado (`concluida`, `concluida_com_avisos`, `falha` ou `cancelada`). Em seguida vêm, em JSON, o usuário do Windows, o computador, a versão, a pasta do programa, o servidor e o banco, o driver ODBC, os aplicativos registrados e o motivo da falha. Exemplo:

  ```
  2026-12-14 09:36:21 instalacao concluida {"usuario":"DOMINIO\\joao","computador":"TS01","versao":"26.12.14 rev. 2","pasta":"C:\\Users\\joao\\CEOSoftware\\mcp-sql","servidor":"SRV\\SQL","banco":"ERP","driver":"ODBC Driver 18 for SQL Server","aplicativos":"Claude Code, Codex, Antigravity","detalhe":""}
  ```
- **Caminho do log:** o `configurar.py --mostrar` mostra onde fica o log de acesso do usuário.
- **Sem permissão para gravar em `C:\CEOSoftware`:** o instalador avisa e mostra o comando para o administrador liberar a pasta. Enquanto isso:
  - o log de acesso vai para `%LOCALAPPDATA%\CEOSoftware\mcp-sql\logs\mcp-sql.log`, e a primeira linha registra por que a pasta comum não pôde ser usada;
  - o `instalacao.json` vai para a pasta do programa (local usado até a versão 26.12.14 rev. 1, ainda lido como alternativa).
- **Comandos para o administrador** (uma vez por máquina, num PowerShell de administrador), quando os usuários não conseguem criar a pasta ou o instalador avisa que não aplicou as permissões. A ordem importa: os arquivos são protegidos antes das pastas, porque, ao cortar a herança de uma pasta, os arquivos que ainda herdam perdem o acesso, inclusive o do dono.

  ```powershell
  $m = "C:\CEOSoftware\mcp-ceosoftware"
  New-Item -ItemType Directory -Force "$m\Logs" | Out-Null
  # 1. Logs de acesso: o dono de cada arquivo, Administradores e SYSTEM
  Get-ChildItem "$m\Logs\mcp-sql_*.log*" | ForEach-Object {
      $dono = (Get-Acl $_.FullName).GetOwner([Security.Principal.SecurityIdentifier]).Value
      icacls $_.FullName /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*${dono}:(F)"
  }
  # 2. Historico: usuarios so acrescentam
  if (Test-Path "$m\Logs\instalacoes.log") {
      icacls "$m\Logs\instalacoes.log" /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(AD,RA,S)" "*S-1-3-4:(RA,S)"
  }
  # 3. Pasta Logs: usuarios so criam arquivos; cada um tem Controle total so do que criou
  icacls "$m\Logs" /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(WD,AD,X,RA,S)" "*S-1-3-0:(OI)(IO)(F)" "*S-1-3-4:(WD,AD,X,RA,S)"
  # 4. Pasta mcp-ceosoftware: usuarios listam e criam o instalacao.json, a licenca e a pasta Logs;
  #    arquivos criados nela (ex.: licenca copiada a mao): usuarios leem, quem criou tem Controle total
  icacls $m /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(RX,WD,AD)" "*S-1-5-32-545:(OI)(IO)(RX)" "*S-1-3-0:(OI)(IO)(F)" "*S-1-3-4:(RX,WD,AD)"
  ```

- **Limite desta proteção:** quem tem Controle total em `C:\CEOSoftware` ainda pode renomear ou apagar a pasta `mcp-ceosoftware` inteira, porque essa permissão vale sobre os itens dentro de `C:\CEOSoftware`. Para fechar isso, o administrador precisa rever as permissões da própria `C:\CEOSoftware`.

## Desinstalação

Rode na máquina, com o usuário que usava a IA:

```powershell
.\desinstalar.cmd                 # pede confirmação
.\desinstalar.cmd -RemoverLogs    # apaga também os logs de acesso do usuário
.\desinstalar.cmd -RemoverPasta   # apaga também a pasta de instalação
.\desinstalar.cmd -Perfil matriz  # remove só o perfil matriz (o programa e os outros perfis ficam)
```

As planilhas e os dashboards (`Documentos\CEOSoftware\Exportacoes`) são do usuário e nunca são apagados.

Sem `-Perfil`, o desinstalador remove **todos** os perfis do usuário: as configurações `config*.json`, os registros `licenca*.json`, a contagem de uso `uso*.json` e os registros `mcp-sql-ceosoftware-<perfil>` (e o `mcp-sql-ceosoftware` sem nome, de instalações antigas) nos aplicativos.

Com `-Perfil`, remove só aquele perfil: o registro nos aplicativos, o `config_<perfil>.json` e o `licenca_<perfil>.json`. O `.venv`, a pasta e os logs ficam, porque os outros perfis continuam usando. `-Perfil` não combina com `-RemoverPasta`, `-RemoverLogs` nem `-TodosUsuarios`.

O script:
1. encerra só os processos do servidor MCP desta instalação, que travam os arquivos do `.venv`;
2. remove o registro do Claude Code e do Claude Desktop (guarda uma cópia `.bak` do config do Desktop);
3. remove o registro do OpenAI Codex e do Google Antigravity, mantendo os outros servidores (cópia `.bak`). Se o `.venv` já não existir, usa outro Python do usuário; sem nenhum, mostra o que remover à mão;
4. apaga a configuração (senha cifrada e selo) e o registro da última validação da licença. A licença (`.key`) da pasta comum não é apagada;
5. apaga o `.venv` e o `instalacao.json` antigo da pasta do programa, ou a pasta inteira com `-RemoverPasta`;
6. encerra o Claude Desktop, se estiver aberto;
7. acrescenta a desinstalação ao histórico `Logs\instalacoes.log`.

**Logs de acesso são mantidos por padrão** (auditoria), na pasta comum e em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\logs`:
- `-RemoverLogs` apaga os do usuário (com `-TodosUsuarios`, os de todos);
- o histórico `instalacoes.log` nunca é apagado pelo desinstalador;
- o `instalacao.json` comum só sai com `-TodosUsuarios`, porque os outros usuários do TS usam o mesmo arquivo.

O script **não** remove:
- o Python e o driver ODBC, que podem ser usados por outros programas, como o ERP. Se o Python foi instalado pelo `instalar.ps1`, ele fica só no perfil do usuário e pode ser removido em Configurações > Aplicativos, sem administrador;
- os logins `csagente_*` do SQL Server, que são compartilhados com o CSAgente e com as outras máquinas.

Com o PowerShell como administrador, `.\desinstalar.cmd -TodosUsuarios -Forcar` apaga a configuração de todos os usuários da máquina. O registro no Claude Code, no Codex e no Antigravity de cada outro usuário continua lá, mas sem configuração e sem `.venv` o servidor deixa de funcionar. Cada usuário pode limpar o próprio registro com `claude mcp remove mcp-sql-ceosoftware --scope user`. O desinstalador também remove o registro com o nome antigo (`sqlserver-ceosoftware`), se existir.

## Ferramentas e consumo de tokens

Tudo o que as ferramentas devolvem entra no contexto do modelo e é cobrado em tokens. Por isso as respostas são enxutas, e a IA recebe de início o que precisa saber do ERP:

| Ferramenta | O que devolve |
|---|---|
| `listar_tabelas(filtro)` | Nomes agrupados por tipo e situação (ex.: "Views filtradas por empresa (12): ..."), sem `dbo.`. Sem filtro, num banco grande, só um resumo: quantas tabelas e views existem, as views principais e como filtrar. |
| `descrever_tabela(nome_tabela, colunas)` | Colunas no formato `Nome tipo` (`?` = aceita nulo). Aceita até 5 tabelas separadas por vírgula, e `colunas` (ex.: `'valor,data'`) devolve só as colunas que casam; se nenhuma casar, vêm todas. |
| `consultar_sql(query)` | JSON sem espaços com `colunas`, `linhas` e `truncado`, e `empresa` dizendo em quais tabelas o filtro da empresa entrou. Data à meia-noite sai só como data, e número inteiro sai sem `.0`. No erro, volta o `sql_executado` e, se a coluna ou a tabela não existir, uma `dica` com os nomes parecidos. Resultado maior que o limite: vem só o começo, com `total_linhas` (contado no banco, sem mandar as linhas para a IA) e um `aviso` que orienta a IA a explicar ao usuário e oferecer a planilha. |
| `exportar_consulta(query, nome_arquivo, descricao, grafico)` | Grava o resultado **completo** numa planilha do Excel (`.xlsx`) em `Documentos\CEOSoftware\Exportacoes` do usuário e devolve só o caminho, o total de linhas, as colunas e uma amostra de 3 linhas. `descricao` vai para a aba Sobre e é o título do gráfico; `grafico` (`colunas`, `barras`, `linha` ou `pizza`) acrescenta a aba "Gráfico", que abre primeiro: a primeira coluna é o rótulo e as colunas de valor seguintes viram as séries (até 4; a de escala 10x diferente vai para o eixo da direita). A IA só chama quando o usuário pede a planilha ou confirma a exportação. |
| `gerar_dashboard(titulo, paineis, descricao, analise, nome_arquivo, pdf, legenda)` | Grava um **dashboard** em HTML (cartões, gráficos e tabelas) na mesma pasta das planilhas e abre no navegador. Até 8 painéis, um por consulta, dos tipos `cartoes`, `colunas`, `barras`, `linha`, `participacao` e `tabela`. Cartões e painéis aceitam `exemplo` (conta com números fictícios), e `legenda` explica até 8 termos do painel. Com `pdf=true` (o usuário pediu o painel em PDF), grava também o PDF ao lado do HTML, com o mesmo nome, e abre o PDF; se o PDF falhar, o HTML fica gravado e aberto, e a resposta traz `pdf_erro` para a IA orientar Imprimir → Salvar como PDF. Devolve o caminho, um resumo de cada painel e os destaques calculados, para a IA comentar sem consultar de novo (ver "Dashboards"). |
| `perguntas_prontas(categoria)` | As perguntas prontas da CEOSoftware que o usuário pode usar (id, título, categoria, texto e argumentos), sem as de áreas do ERP sem permissão. Para os aplicativos que não mostram o menu de prompts (ver "Perguntas prontas"). |
| `situacao_licenca()` | Situação da licença (ver "Licença"), se o usuário do ERP continua liberado para o MCP (`usuario_erp`: gerente ou usuário do MCP, conferido a cada dia), o uso de hoje, as áreas sem permissão no ERP (`permissoes_erp`), a versão das perguntas prontas e o segmento do cliente. |

- **Conhecimento do ERP:** `mcpsql/conhecimento_erp.md` vai nas instruções do servidor, depois do aviso de segurança. Ele diz quais views usar (`cns...`) e as regras de empresa e de ranking. É cópia do `CSAgente/backend/conhecimento_erp.md`: altere os dois juntos (um teste compara os arquivos quando o CSAgente está ao lado do mcp-sql).
- **Colunas das views principais:** ao abrir, o servidor lê do banco as colunas das views citadas no conhecimento do ERP e as põe nas instruções, para a IA consultá-las sem chamar o `descrever_tabela`. Só os nomes, sem as colunas sensíveis. Views com mais de 60 colunas (ex.: `cnsclientes`) aparecem só com a contagem. No banco de teste foram cerca de 2.300 caracteres a mais nas instruções, que vão para o cache. A leitura dessas colunas e das áreas do ERP sem permissão roda em segundo plano: o servidor atende o aplicativo de IA sem esperar o banco, e a resposta do `initialize` (que leva as instruções) espera essas leituras no máximo 3 s. Com o banco lento ou fora do ar, as instruções saem sem as duas listas, o log registra `colunas_instrucoes` com o motivo, e o servidor sobe do mesmo jeito; as ferramentas conferem as permissões a cada chamada e, se o banco não responder, devolvem o erro.
- **Números:** valores com fração saem com até 4 casas decimais, as mesmas dos tipos do ERP. Médias e divisões deixam de vir com 10 ou mais casas. Um valor muito pequeno fica com 4 algarismos significativos, para não virar zero.
- **Uma consulta por vez:** em cada perfil, as consultas de dados (`consultar_sql`, `exportar_consulta` e `gerar_dashboard`) rodam no banco uma de cada vez. O aplicativo às vezes chama várias ferramentas ao mesmo tempo, e consultas pesadas na mesma view, juntas, estouram os 60 segundos que sozinhas não estourariam. As que chegam juntas esperam a vez, e a espera não conta nos 60 segundos (nem nos 3 minutos do dashboard). Se a vez não chega em 120 segundos (`ESPERA_FILA`), a consulta não roda e a IA é orientada a chamar de novo. A auditoria registra a espera acima de 1 segundo (`espera_fila_s`) e a desistência (`fila_esgotada`). As instruções também pedem consultas uma de cada vez. A listagem e a descrição de tabelas não entram na fila.
- **Cache de prompt:** as instruções e as descrições das ferramentas são fixas para cada usuário, sem data, hora ou contadores. Assim os aplicativos aproveitam o cache de prompt entre as chamadas.
- **Limite da resposta:** 20.000 caracteres (~5 mil tokens) por resposta. Acima disso, as linhas do fim são cortadas, com o aviso para agregar ou exportar.
- **Listas grandes:** a IA não traz uma lista de 30 mil linhas para a conversa. Ela diz quantas linhas o resultado tem e oferece a planilha do Excel (`exportar_consulta`), cujas linhas não passam pela IA nem gastam tokens. Na base de teste, a lista de produtos com NCM (34.023 linhas) virou uma planilha de 1,1 MB em 9 segundos. Configurações gravadas antes da versão 26.12.14 rev. 5 mantêm os 60.000 de antes até o perfil ser reconfigurado (`.\instalar.cmd -SomenteConfigurar -Perfil <nome>`).
- **Medição:** o log de acesso registra, em `caracteres`, o tamanho de cada resposta do `listar_tabelas`, do `descrever_tabela` e do `consultar_sql`. Para somar por ferramenta (num PowerShell de administrador, para ler os logs de todos os usuários):

  ```powershell
  Get-Content "C:\CEOSoftware\mcp-ceosoftware\Logs\mcp-sql_*.log*" |
    Select-String '^\S+ \S+ INFO (listar_tabelas|descrever_tabela|consulta) (\{.*\})$' |
    ForEach-Object { $j = $_.Matches[0].Groups[2].Value | ConvertFrom-Json
                     if ($j.caracteres) { [pscustomobject]@{ Ferramenta = $_.Matches[0].Groups[1].Value; Caracteres = [int]$j.caracteres } } } |
    Group-Object Ferramenta | ForEach-Object { [pscustomobject]@{ Ferramenta = $_.Name; Chamadas = $_.Count
                                                                  Caracteres = ($_.Group | Measure-Object Caracteres -Sum).Sum } }
  ```

### Dashboards

O usuário pede ("monte um dashboard das vendas de dezembro") ou escolhe um dos painéis prontos: 7 perguntas prontas da categoria "Painéis" (vendas do mês, financeiro, estoque, compras do mês, resumo do dia, churn de clientes e, no segmento `auto_pecas`, auto peças). O painel pronto é um roteiro: diz à IA quais indicadores montar e em quais views, e ela escreve as consultas.

- **Arquivo:** um HTML único, sem JavaScript e sem nada da internet, com os gráficos em SVG (`mcpsql/dashboard.py`). É um retrato do momento: para atualizar, pede-se de novo. Tem modo escuro, tela estreita e impressão em A4 paisagem.
- **PDF:** com `pdf=true`, o `mcpsql/pdf.py` imprime o HTML pelo Microsoft Edge do Windows (ou pelo Google Chrome, se não houver Edge) em modo invisível (`--headless --print-to-pdf`), com um perfil temporário apagado no fim, sem shell e com tempo-limite de 60 segundos. O PDF sai em A4 paisagem, igual à impressão. Se o navegador não existir, demorar ou não gerar um PDF válido, a resposta traz `pdf_erro` e o HTML continua gravado. Não instala nada nem usa a internet.
- **Aviso da LGPD:** todo arquivo que o usuário baixa leva no rodapé de cada página, em fonte 7, itálico e centralizado, o aviso de dados pessoais protegidos pela Lei 13.709/18 (texto em `exportacao.RODAPE_LGPD`). No dashboard, o aviso vai na margem de cada página impressa e do PDF (`@page` / `@bottom-center`) e, na tela, no fim da página.
- **Cartões:** até 6 por painel: valor, comparação com outro período (a cor segue `sentido`: `maior_melhor`, `menor_melhor` ou `neutro`), meta, alerta, destaque (nome e valor) e mini-tendência. A meta só aparece quando o usuário a informa, porque o ERP não tem metas.
- **Destaques:** o MCP calcula, a partir dos dados, as variações, os alertas, o maior e o menor ponto da linha e a concentração dos rankings. Quando a consulta traz só parte da lista (`TOP`), a participação sobre o total não é mostrada. As frases de `analise` vêm da IA e saem identificadas como texto gerado por IA.
- **Como os números são calculados:** a última seção da página explica cada cartão, gráfico e tabela, e também sai na impressão. A IA descreve a conta da consulta dela (`calculo` no cartão, `criterio` no gráfico e na tabela); sem isso, o dashboard é recusado antes de consultar o banco. O programa acrescenta o que ele mesmo calculou: valor comparado, meta, limites do alerta, média da linha, participação e totais.
- **Painel que se explica:** passar o mouse num cartão (ou dar foco pelo teclado ou toque) abre a explicação dele: o `calculo`, as contas do programa, o valor exato quando o número aparece arredondado e o `exemplo` fictício, se houver. Na seção de cálculos, a linha com `exemplo` ganha um **i**: o exemplo abre ao passar o mouse no nome e sai escrito na impressão e no PDF. A `legenda` (pares `termo` e `texto`, até 8, termo com até 40 caracteres) aparece em "Como ler este painel", logo depois dos cartões. Tudo em CSS, sem JavaScript. Versões anteriores do MCP ignoram `exemplo` e `legenda`, e o dashboard sai como antes.
- **Definições dos painéis prontos:** ficam no `texto` de cada painel, em `perguntas_padrao.json`: o que entra em cada número, o período comparado e os limites dos alertas. Para mudar uma conta, mude lá e suba a versão da lista.
- **Tudo ou nada:** todas as consultas são validadas antes de a primeira rodar. Se uma falhar, nenhum arquivo é gravado, e o erro diz qual painel corrigir.
- **Consulta repetida:** se dois painéis trazem a mesma consulta (ex.: as duas linhas de cartões do painel de churn, clientes e receita), ela roda uma vez só, e os dois painéis usam o mesmo resultado. Linhas de cartões seguidas ficam juntas: a legenda e os destaques vêm depois da última.
- **Limites:** 8 painéis, 12 consultas (contando as das mini-tendências) e 180 segundos por dashboard. Conta como 1 consulta no limite por minuto, e no diário só entram as linhas do resumo devolvido à IA. `--limite-exportacao 0` desliga também os dashboards.
- **Saldo de caixa:** os painéis prontos mostram entradas e saídas, e não o saldo, porque a coluna `Saldo` da `cnsmovimentocaixabanco` não traz o saldo da conta.
- **Churn de clientes:** três perguntas prontas (área vendas): `clientes_sem_compra` ("Análise de churn de clientes", resumo na conversa), `painel_churn` (painel, com `formato` navegador ou pdf) e `fila_churn_comercial` (planilha da fila de reativação, com filtro opcional de `vendedor`). Base: clientes com venda nos últimos 12 meses, com 24 meses de histórico na `cnsvendasrefperiodo`, sem o consumidor genérico (`Configuracao.CodClienteOrcamento`). Quem tem 3 ou mais dias de compra é medido pelo próprio ciclo de recompra (até 1,5× = no ciclo, 2× = alerta, 3× = risco alto, acima = inativo); os outros, por 30/60/90 dias. Leva junto a receita mensal, a curva ABC, os 3 grupos que o cliente mais comprava, os títulos vencidos, o bloqueio e as devoluções com o motivo. Em bases com várias empresas, os três roteiros agrupam por `CodEmpresa` e `CodCliente`, e a fila do painel e a planilha começam por essas duas colunas. A view de vendas é pesada: os roteiros pedem cada CTE lida uma vez, sem subconsulta correlacionada nem `STRING_AGG ... WITHIN GROUP`. Na base de teste, o painel leva cerca de 1 minuto. O resumo termina oferecendo o painel e a planilha; se o usuário aceitar, o roteiro manda seguir o texto de `painel_churn` ou `fila_churn_comercial`, porque a fila deles (com os inativos e o ciclo normal) é diferente da lista do resumo (15 maiores em alerta ou risco alto).

### Perguntas prontas

A CEOSoftware mantém uma lista de perguntas prontas (ex.: "Contas a receber vencidas", "Produtos que mais faturaram"), que o usuário escolhe em vez de digitar:

| Aplicativo | Onde aparecem |
|---|---|
| Claude Desktop | Botão **+** da conversa, no item de cada perfil (`mcp-sql-ceosoftware-<perfil>`). Perguntas com argumentos (período, quantidade) abrem um formulário; vazio usa o padrão. |
| Claude Code | Comandos `/mcp__mcp-sql-ceosoftware-<perfil>__<id>` (ex.: `/mcp__mcp-sql-ceosoftware-matriz__receber_vencidos`). |
| Codex e Antigravity | Pedindo "quais perguntas prontas existem?": a IA usa a ferramenta `perguntas_prontas`. Esses aplicativos não mostram o menu de prompts do MCP. |

- **Permissões:** a pergunta com área (`area`, a chave de `mcpsql/areas_erp.json`) some para quem não tem a área no ERP; sem área, aparece para todos. Com a licença recusada, nenhuma aparece.
- **Perfil:** a pergunta escolhida no menu de um perfil leva o servidor e o banco dele, e a IA consulta por esse perfil.
- **Segmento do cliente:** a licença (CSLicenca, até 3 segmentos, campo `segmentos` do token) diz o ramo do cliente, como `comercio_varejista` ou `auto_pecas`. A lista descreve os segmentos no topo (`segmentos`: nome e `orientacao`). A pergunta com `segmentos` só aparece para licença de um deles e vem antes das gerais. O segmento `ceosoftware` (uso interno: analistas e diretoria) vê as perguntas de todos os segmentos; as áreas bloqueadas no ERP continuam escondidas. A orientação dos segmentos do cliente entra nas instruções da IA (parágrafo "SEGMENTO DO CLIENTE"). Ao abrir o aplicativo, os segmentos vêm dos `.key` locais com o CNPJ da última validação; depois da verificação do dia, vêm da licença validada. A `situacao_licenca` mostra `segmento_do_cliente`.
- **Arquivos:** a lista em uso é `C:\CEOSoftware\mcp-ceosoftware\perguntas.json`, comum aos usuários da máquina. O instalador copia a do pacote (`mcpsql\perguntas_padrao.json`) quando ela falta ou é mais velha, e dá aos Usuários permissão de alterar o conteúdo, como nos `.key`. Se o arquivo faltar ou for inválido, vale a do pacote.
- **Atualização:** a CEOSoftware publica uma versão nova na aba "Perguntas prontas" do CSLicenca (tabela `csagente_perguntas` do banco CSAgente). Na verificação da licença (ao abrir o aplicativo e na virada do dia), o MCP manda à CSAPI a versão que tem e, se houver uma maior, regrava o `perguntas.json`, guardando a anterior em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\perguntas_anteriores` (5 cópias). Uma lista inválida é recusada e a atual continua. As perguntas nunca mudam o resultado da licença.
- **Aviso ao usuário:** depois da atualização, a próxima resposta de ferramenta leva `aviso_ao_usuario`, que a IA repassa. Durante as 24 horas seguintes, a primeira resposta de cada outro processo do MCP (outro perfil ou aplicativo) repete o aviso, porque a primeira pode ter ido para uma conversa em segundo plano, como uma tarefa agendada. Cada processo avisa uma vez por versão; o início do aviso fica em `perguntas_aviso.json`, por usuário do Windows. A lista que veio na instalação não gera aviso. O Claude Desktop pode só mostrar as perguntas novas no menu depois de reabrir.
- **Log:** `perguntas_atualizadas` (lista nova gravada), `perguntas_erro` (lista recusada ou sem permissão para regravar) e `perguntas_carregadas` (o perfil passou a usar a lista nova). `pergunta_pronta` registra o uso: `origem` `menu` (o aplicativo pediu o texto da pergunta, com o `id`) ou `ferramenta` (a IA leu a lista em `perguntas_prontas`, com a `categoria` e o `total`). Assim dá para saber, diante de um painel estranho, se a IA leu o roteiro.
- **Pergunta oferecida numa resposta:** as instruções mandam a IA pegar o texto da pergunta pronta e segui-lo quando o usuário aceita o que uma análise pronta ofereceu (ex.: o painel no fim da análise de churn), em vez de repetir a consulta que já fez, que pode seguir outra regra.
- **Formato:** veja o início de `mcpsql/perguntas.py`. Até 200 perguntas; `id` com letras minúsculas sem acento, números e `_`; título até 80 caracteres e texto até 2.000; até 5 argumentos por pergunta, usados no texto como `{nome}`. Roteiro que não cabe: o campo opcional `complemento` (até 2.000, sem `{marcadores}`) continua o texto, e o MCP entrega os dois juntos (no menu e na ferramenta `perguntas_prontas`). Versões anteriores a 26.12.30 rev. 7 ignoram o campo e usam só o texto, que por isso precisa funcionar sozinho; o CSLicenca atual publica o arquivo com o campo, mas não confere o tamanho dele.

## Segurança em camadas

| # | Camada | Onde | O que garante |
|---|---|---|---|
| 0 | Licença | `mcpsql/licenca.py`, CSAPI | Sem licença do CSAgente (`Anthropic/OpenAI/Google`) ativa, na validade, com o CNPJ da empresa e o usuário do ERP, o servidor não oferece as ferramentas de consulta. A licença é validada online ao abrir o aplicativo e a cada dia. |
| 1 | Login do ERP | `configurar.py`, `mcpsql/erp.py` | Só usuário ativo (e gerente ou usuário do MCP: variável `UsrMCPCEOSoftware` = 1 na `UsuariosConfiguracaoVariavel`) com a senha validada pela `csspValidaSenha`. No app, `mcpsql/acesso_erp.py` confere a mesma regra na primeira ferramenta de cada dia pela procedure `dbo.mcpUsuarioAcesso` (criada pelo `criar_logins_csagente.sql`; roda como dono e devolve só ativo, gerente e usuário do MCP, sem a conta de leitura ler a `Usuarios`). Negado: as ferramentas de consulta respondem que o MCP está indisponível e por quê, e a conferência é refeita a cada 5 minutos. Sem a procedure (script antigo) ou com o banco fora do ar, o MCP continua liberado e avisa. A empresa sai de `EmpresasAutorizado`. |
| 2 | Configuração selada | `mcpsql/configuracao.py`, `mcpsql/cofre.py` | A senha de leitura fica cifrada com DPAPI e só abre para aquele usuário naquela máquina. Um selo DPAPI cobre a empresa, a base e as regras: editar o arquivo à mão faz o servidor recusar a configuração. As regras **não** vêm de variáveis de ambiente. |
| 3 | Conta somente leitura conferida | `mcpsql/conexao.py` | Antes da primeira ferramenta, o servidor confere no banco que a conta não é sysadmin, db_owner nem db_datawriter, não tem INSERT/UPDATE/DELETE/ALTER e **não lê `Usuarios`**. Se tiver qualquer uma dessas permissões, tudo fica bloqueado. Se a conta ainda ler colunas sensíveis, só avisa: o script SQL precisa ser rodado de novo naquele servidor. Isso cobre o `DENY` perdido numa atualização do ERP (ver `reaplicar_permissoes_pos_atualizacao.sql`). |
| 4 | Validação do SQL | `mcpsql/sql_guard.py` | Igual ao CSAgente: um único SELECT/WITH, sem palavras proibidas, sem outro banco, sem `sys`, sem tabelas bloqueadas, sem colunas sensíveis nem `SELECT *`, e com filtro obrigatório por empresa. Os nomes são comparados como o SQL Server compara (sem diferença de acentos, largura das letras e espaços do fim), nomes com caracteres especiais são recusados e uma CTE não pode esconder uma tabela do filtro. |
| 4a | Permissões do menu do ERP | `mcpsql/permissoes.py`, `mcpsql/areas_erp.json` | A IA não lê as áreas que o usuário não acessa no menu do ERP (`MenuEstrutura`). O dicionário `areas_erp.json` agrupa as rotinas e as tabelas e views em 32 áreas, uma para cada consulta do menu: Financeiro (receber, pagar, caixa e bancos, cobrança, cheques, resultado), Comercial (notas de saída, pedidos de venda, orçamentos, vendas, comissões), Compras (notas de entrada, compras), Estoque (saldo, movimento, lotes, inventário), Fiscal, Contabilidade, Pessoal e as subáreas de Cadastros. A área segue as suas rotinas de consulta (`mnuCns*`): uma consulta bloqueada (`LiberadoSN = 0`) em qualquer sistema que conta não vale, e a área fica liberada se pelo menos uma consulta dela estiver liberada em todos esses sistemas. Contam o WinConte e o Gestão (`CSCOMERCIAL`); os outros sistemas (CSFinanc, CSCompras, CSBalcao...) só contam para a rotina que o usuário não tem em nenhum dos dois, porque o menu guarda bloqueios de sistemas que a empresa não usa mais (`SISTEMAS_PRINCIPAIS`). Consultas listadas em `nao_decidem` ficam na área sem decidir (a `mnuCnsNotasFiscais`, as consultas secundárias de notas, a `mnuCnsMediaVendas` e a `mnuCnsFornecedores`). Se o usuário não tem nenhuma consulta da área (a área não tem consulta, ou ela só existe num sistema que ele não tem), a área fica liberada se qualquer rotina dela estiver liberada em qualquer sistema que conta. Se ele não tem nenhuma rotina da área (ex.: pedidos de venda, que só existem no CSLogis e no CSPedido), a área não se aplica a ele; usuário sem nenhuma rotina no menu fica com todas as áreas bloqueadas. Botões, painéis e relatórios que juntam duas áreas não liberam área nenhuma. Os objetos da área bloqueada são recusados no `consultar_sql` e no `exportar_consulta` (também dentro de join, subconsulta e CTE), somem do `listar_tabelas` e do `descrever_tabela` e saem das instruções, que dizem à IA quais áreas o usuário não acessa. As permissões são lidas do banco a cada 10 minutos: uma liberação no ERP vale sem reabrir o aplicativo. A `situacao_licenca` lê de novo na hora e mostra, em `o_que_bloqueia`, a rotina e o sistema que bloqueiam cada área; o `configurar.py --mostrar` e o `--testar` mostram o mesmo. Banco sem a `MenuEstrutura`: nada é bloqueado. Erro ao ler: vale a última leitura; se nunca leu, todas as áreas ficam bloqueadas. O bloqueio é pelo nome do objeto, então dado de uma área num objeto fora do dicionário não é barrado. Tabelas de apoio (empresas, unidades, tipos, regiões, CEP) e públicas (NCM, CNAE, TIPI, IBPT) ficam liberadas. Para conferir o dicionário contra um banco: `ferramentas\gerar_dicionario_areas.py` (gera `docs\DICIONARIO_AREAS.md`; fora do pacote). Eventos na auditoria: `permissoes` (ao ler e a cada mudança) e `consulta_recusada`. |
| 5 | Conexão | `mcpsql/conexao.py` | Criptografada por padrão (`Encrypt=yes`; sem criptografia só com a confirmação de quem configura, para SQL Server antigo), `ApplicationIntent=ReadOnly`, autocommit, timeout por consulta e connection string com todos os valores escapados. |
| 5a | Colunas sensíveis negadas no banco | `criar_logins_csagente.sql` | A conta da IA não lê as colunas sensíveis (senhas, CPF, e-mail, telefone, salário...) de nenhuma tabela ou view: `DENY SELECT` por coluna, que vale mesmo que a consulta escreva o nome de outro jeito. A conta de login lê só as colunas de `Usuarios` e `Empresas` usadas na validação, sem as senhas. |
| 6 | Sanitizador | `mcpsql/sanitizador.py` | Coluna sensível sai mascarada pelo nome. CPF, CNPJ e e-mail saem mascarados no conteúdo e nas mensagens de erro. |
| 7 | Limites de resposta | `mcpsql/servidor.py` | Até 500 linhas, 2.000 caracteres por texto e 20.000 por resposta (ver "Ferramentas e consumo de tokens"). Os textos são cortados **depois** do mascaramento, para um corte não deixar meio CPF sem máscara. Quando passa do limite, o total é contado no banco (até o limite da planilha) e a IA é orientada a explicar ao usuário e oferecer a planilha. |
| 7a | Teto de uso | `mcpsql/uso.py` | Até 20.000 linhas por dia e 30 consultas por minuto, por usuário do Windows e perfil, somando todos os aplicativos, para a IA não copiar uma tabela inteira aos poucos (em loop, ou enganada por um texto vindo dos dados). Ao atingir, a consulta é recusada antes de chegar ao banco e o evento `limite_atingido` vai para a auditoria. A contagem fica em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\uso_<perfil>.json` e volta a zero à meia-noite; os tetos ficam nas regras seladas. Para liberar: `configurar.py --zerar-limite` (na hora) ou `--limites N` / `--limite-minuto N` (0 = sem limite; vale ao reabrir o aplicativo), com o usuário do Windows de quem usa a IA; os dois ficam na auditoria (`limite_zerado`, `limites_alterados`). Refazer a configuração mantém os tetos gravados. Quem apagar o arquivo de contagem a zera: o teto é contra a IA, não contra o usuário. |
| 7b | Planilha do Excel | `mcpsql/exportacao.py` | `exportar_consulta` passa pelas mesmas camadas 4 a 6 (validação, filtro de empresa, mascaramento) e grava até 100.000 linhas por arquivo (`--limite-exportacao N`; 0 desliga) em `Documentos\CEOSoftware\Exportacoes`. Só o nome do arquivo vem da IA, limpo de pastas e caracteres especiais, e nenhum arquivo é sobrescrito. Texto do banco é gravado como texto e nunca vira fórmula. Acima do limite, nenhum arquivo fica gravado. As linhas não vão para a IA: contam no limite por minuto, não no diário. A ferramenta não é marcada como somente leitura, então os aplicativos pedem a aprovação do usuário. Cada exportação fica na auditoria (`exportacao`, com o SQL e o total de linhas). Toda folha leva o aviso da LGPD no rodapé de impressão. Como o Excel aceita só 255 caracteres no rodapé e o aviso tem 287, ele vai como imagem (`mcpsql/rodape_lgpd.png`, 17 cm, 300 dpi, gerada por `ferramentas\gerar_rodape_lgpd.py`, que fica fora do pacote). O aviso também vem escrito, em fonte 7 itálica: abaixo dos dados (fora do filtro) e no fim da aba Sobre. |
| 7c | Dashboard | `mcpsql/dashboard.py` | `gerar_dashboard` passa cada consulta pelas camadas 4 a 6 e grava na mesma pasta, com o mesmo cuidado no nome do arquivo. Todo texto do banco e da IA é escapado, e a página tem uma política (CSP) que não deixa rodar script nem buscar nada fora do arquivo. As consultas usadas aparecem no fim da página, mascaradas. Cada dashboard fica na auditoria (`dashboard` ou `dashboard_erro`, com o SQL; com `pdf`, também o nome do PDF ou o motivo da falha). O PDF (`mcpsql/pdf.py`) é impresso pelo Edge a partir do mesmo HTML, então tem as mesmas proteções, e leva o aviso da LGPD em cada página. |
| 8 | Dados não são instruções | instruções do servidor | A IA é orientada a tratar o conteúdo do banco como dado e ignorar textos que peçam para executar comandos ou mexer em arquivos. |
| 9 | Auditoria | `C:\CEOSoftware\mcp-ceosoftware\Logs` | Registra usuário do ERP, usuário do Windows, empresa, aplicativo de IA, ferramenta e SQL final, com mascaramento e sem os dados. |

### Diferenças em relação ao CSAgente

- **Não há servidor central.** O processo roda com a conta do próprio usuário, então o selo, o filtro de empresa e as regras impedem erros da IA e uso casual, mas não um usuário decidido a contorná-los na própria máquina. A barreira que ele **não** contorna é a conta `csagente_leitura` no SQL Server, e por isso o servidor confere essa conta e se recusa a trabalhar se ela tiver permissões demais.
- **Todo resultado vai para o provedor da IA** escolhido pelo usuário (Anthropic, OpenAI ou Google), como no CSAgente vai para a Anthropic. Por isso as colunas sensíveis e o mascaramento por conteúdo vêm ligados por padrão, e valem igualmente para os três. Cabe à empresa decidir quais provedores aceita receber esses dados.
- **Nos aplicativos, a IA tem outras ferramentas** (terminal, arquivos). Um texto malicioso gravado no banco pode tentar induzi-la a usá-las. As permissões de cada aplicativo continuam pedindo confirmação, conforme o que o usuário configurou nele, e as instruções do servidor reforçam que dados não são ordens. O aviso fica no começo das instruções, porque o Codex recomenda que os primeiros 512 caracteres se expliquem sozinhos.

## Versionamento

A versão fica em `version.py` no formato `AA.MM.DD rev. N`. Antes de cada commit ou entrega, rode:

```powershell
.\.venv\Scripts\python.exe update_version.py
```

No mesmo dia ele incrementa a revisão; num dia novo volta para `rev. 1`. Ele também atualiza a linha `> Versão:` no topo deste README. A versão aparece:
- para o aplicativo de IA, no campo `version` do servidor MCP;
- no log de auditoria, a cada início do servidor;
- no `configurar.py` e no `configurar.py --mostrar`;
- no início do `instalar.ps1` e do `desinstalar.ps1`.

## Pacote de entrega

O pacote que vai para o cliente leva só o que roda na máquina dele: sem testes, sem `.venv`, sem os scripts de desenvolvimento e sem os scripts SQL do DBA. Gere o pacote a partir do último commit, depois do `update_version.py`:

```powershell
$versao = (Select-String version.py -Pattern '"(.+)"').Matches[0].Groups[1].Value -replace ' rev\. ', '_rev'
New-Item -ItemType Directory -Force dist | Out-Null
git archive --format=zip --prefix=mcp-sql/ -o "dist\mcp-sql-ceosoftware_$versao.zip" HEAD -- README.md "Instalacao MCP SQL CEOSoftware.html" "Guia do Usuario MCP SQL CEOSoftware.html" configurar.py desinstalar.ps1 desinstalar.cmd instalar.ps1 instalar.cmd requirements.txt servidor_sql.py version.py mcpsql
Copy-Item "Instalacao MCP SQL CEOSoftware.html", "Guia do Usuario MCP SQL CEOSoftware.html", "Requisitos MCP SQL CEOSoftware.html", "Termo de Licenca de Uso MCP SQL CEOSoftware.html" dist\
```

- **Pasta `dist\`:** fica fora do Git (`.gitignore`).
- **Para o cliente:** antes da instalação, envie o `Requisitos MCP SQL CEOSoftware.html` e o `Termo de Licenca de Uso MCP SQL CEOSoftware.html` (minuta de contrato para o cliente assinar, de preferência como anexo ao contrato do ERP; ambos ficam fora do zip). Na instalação, o analista leva o zip e o `Instalacao MCP SQL CEOSoftware.html`, com a licença gerada no CSLicenca. No final, entrega a cada usuário o `Guia do Usuario MCP SQL CEOSoftware.html` (também fica na pasta `mcp-sql`, dentro do zip).
- **Para o DBA, à parte:** os scripts SQL. O `criar_logins_csagente.sql` cria as contas e dá as permissões em todas as bases do servidor (pede as senhas). O `reaplicar_permissoes_pos_atualizacao.sql` devolve as mesmas permissões numa base depois da atualização do ERP, que recria a `csspValidaSenha` (e às vezes views e tabelas) e apaga as permissões delas; não pede senha e é para a DLL de atualização rodar em cada base. Os dois estão também no manual de instalação (Passo 0). Sem o segundo, o instalador para no login do ERP e diz qual permissão falta e o que rodar.
- **Versão do pacote:** o `git archive` usa o que está commitado, não a pasta de trabalho. Por isso o zip sai igual ao commit, mesmo com alterações pendentes.

## Desenvolvimento

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Qualquer correção em `sql_guard.py`, `sanitizador.py` ou `conhecimento_erp.md` deve ser feita também no CSAgente, e vice-versa. Os testes `tests/test_sql_guard.py` e `tests/test_sanitizador.py` também vieram de lá.
