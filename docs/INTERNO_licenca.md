# Licença do mcp-sql: bloqueio comercial (uso interno da CEOSoftware)

Documento interno: fica no repositório e **não vai no pacote do cliente** (o zip leva só os arquivos listados em "Pacote de entrega" no README).

Para suspender um cliente por questão comercial ou financeira, mude a **validade** da licença direto no banco de licenças (Neon), sem gerar a licença de novo no CSLicenca. O token continua o mesmo; para desbloquear, basta voltar a validade, sem mandar `.key` novo ao cliente.

```sql
-- validade = hoje (horário de São Paulo): o cliente usa até a meia-noite e para no dia seguinte
UPDATE clientes
   SET validade = (now() AT TIME ZONE 'America/Sao_Paulo')::date
 WHERE tipo_licenca = 'Anthropic/OpenAI/Google'
   AND '<CNPJ só com números>' = ANY (string_to_array(replace(cnpj, ' ', ''), ','));

-- desbloquear: a validade combinada com o cliente
UPDATE clientes
   SET validade = DATE '2027-12-31'
 WHERE tipo_licenca = 'Anthropic/OpenAI/Google'
   AND '<CNPJ só com números>' = ANY (string_to_array(replace(cnpj, ' ', ''), ','));
```

- **Quando vale:** a CSAPI recusa só a validade anterior ao dia atual (horário de São Paulo). Com a validade de hoje, a primeira consulta depois da meia-noite recebe `licenca_expirada`, mesmo com o aplicativo aberto desde a véspera e mesmo sem internet (a tolerância sem conexão vale só no dia da última validação).
- **Bloquear antes:** com a validade de **ontem**, o bloqueio vale na próxima vez que o aplicativo abrir; quem já está com ele aberto continua até a meia-noite.
- **Use a data de São Paulo**, como no comando acima, e não `CURRENT_DATE`: o Neon trabalha em UTC, e depois das 21h o `CURRENT_DATE` já é o dia seguinte, o que adiaria o bloqueio em um dia.
- **Alcance:** vale para o registro inteiro (todos os CNPJs e usuários dessa licença) e também para o CSAgente desse cliente, que usa a mesma licença.
- **Gerar de novo no CSLicenca** (para incluir CNPJ ou usuário, por exemplo) troca o token, mas **não bloqueia**: com a `migration_csagente_v3.sql` aplicada, o token antigo fica guardado em `clientes_tokens_anteriores` e continua aceito por 180 dias. Na verificação seguinte, a CSAPI devolve o token novo e o mcp-sql regrava o `.key` do cliente sozinho. Não é preciso copiar o `.key` novo.
  - Com a `migration_csagente_v4.sql`, o token antigo aponta para o registro que o substituiu (`chave_atual`), e a CSAPI só devolve o token desse registro, mesmo que o CNPJ esteja em outra licença. Token guardado antes da v4 cuja lista de CNPJs mudou depois não é trocado: copie o `.key` novo.
  - Antes de regravar, o mcp-sql guarda uma cópia do `.key` em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\licencas_anteriores` (as 10 últimas de cada arquivo), e não grava um token que já está em outro `.key` da pasta.
- **Gerar de novo não serve para bloquear.** Para bloquear, use a validade (acima), desative a licença ou tire o usuário/CNPJ. Para invalidar também os tokens antigos de um cliente:

```sql
DELETE FROM clientes_tokens_anteriores WHERE cnpj LIKE '%<CNPJ só com números>%';
```

## Perguntas prontas

A lista de perguntas prontas do mcp-sql é publicada na aba **"Perguntas prontas"** do CSLicenca, depois de aplicada a `migration_csagente_v5.sql` no banco CSAgente (tabela `csagente_perguntas`).

- **Publicar:** "Publicar arquivo..." escolhe o `perguntas.json`, confere o formato (as mesmas regras do mcp-sql, com as áreas do dicionário do ERP), mostra as perguntas novas, alteradas e removidas e grava como versão nova. O ponto de partida é "Baixar versão publicada..." ou o `mcpsql/perguntas_padrao.json` do repositório.
- **Quando chega:** na verificação da licença de cada máquina (ao abrir o aplicativo de IA e na virada do dia). Só licenças válidas recebem a lista, no campo `perguntas_atualizadas` da resposta da CSAPI.
- **Voltar atrás:** publique de novo o arquivo anterior. Ele vira uma versão nova, e as máquinas o recebem como atualização. Apagar a última linha da tabela não volta as máquinas que já receberam a versão.
- **Pacote:** ao publicar uma versão nova, atualize também o `mcpsql/perguntas_padrao.json` com o mesmo conteúdo e a mesma versão, para as instalações novas já saírem com ela.
- **Áreas novas no dicionário do ERP:** atualize a lista `AREAS_ERP` do `perguntas_prontas.py` do CSLicenca, senão uma pergunta com a área nova é recusada na publicação.

## Segmento do cliente

Na aba "Licença CSAgente" do CSLicenca, marque até 3 segmentos do cliente. Eles vão no token assinado (campo `segmentos`), sem coluna nova no banco e sem migration. A CSAPI não muda: o `.key` atualizado leva os segmentos novos.

- **Chaves:** `SEGMENTOS_CSAGENTE` em `licenca.py` do CSLicenca (`auto_pecas`, `comercio_varejista` etc.). O nome na tela pode mudar; a chave não, porque é ela que liga a licença às perguntas.
- **Perguntas do segmento:** no `perguntas.json`, descreva o segmento no topo (`"segmentos": {"auto_pecas": {"nome": ..., "orientacao": ...}}`) e marque as perguntas com `"segmentos": ["auto_pecas"]`. A publicação recusa uma chave que não exista em `SEGMENTOS_CSAGENTE` ou uma pergunta com segmento não descrito no topo.
- **Orientação:** texto curto (até 1.200 caracteres) que entra nas instruções da IA dos clientes do segmento: onde estão os dados do ramo e como interpretá-los. Só cite views e colunas conferidas numa base real.
- **Segmento novo:** inclua a chave em `SEGMENTOS_CSAGENTE` (CSLicenca), depois a descrição e as perguntas no `perguntas.json`, e publique.
- **Segmento `ceosoftware`:** uso interno (analistas e diretoria). Vê as perguntas de todos os segmentos (`SEGMENTO_TODOS` em `mcpsql/perguntas.py`); as áreas bloqueadas no ERP continuam escondidas. A orientação dele pede à IA para conferir se o banco é de um cliente do ramo antes de usar uma pergunta de segmento.
- **Licença carregada do painel:** os segmentos vêm do token gravado no registro. Ao salvar de novo, eles são mantidos.

## Acessos do mcp-sql (versão instalada e último uso)

Na verificação da licença, o mcp-sql manda a versão do programa (`programa_versao`). Com a licença validada, a CSAPI grava na tabela `csagente_acessos` (criada pela `migration_csagente_v6.sql` no banco CSAgente) uma linha por usuário e CNPJ, com a versão e a data do último uso.

- **Onde ver:** CSLicenca, aba "Painel CSAgente" > "Licenças", colunas "Versão do MCP em uso" (as versões vistas na licença, da mais recente para a mais antiga) e "Último acesso ao MCP" (data e hora, horário de Brasília); o detalhe por usuário fica em "Acessos do mcp-sql", e por perfil em "Perfis do mcp-sql". "Dias sem uso" alto: o usuário parou de usar (bom momento para contato comercial). "Versão" antiga: o cliente precisa do pacote novo.
- **Quando atualiza:** uma vez por dia por usuário, ao abrir o aplicativo de IA e na virada do dia.
- **Sem a migration v6:** a CSAPI só deixa de registrar. A licença funciona igual.

## Perfis do mcp-sql (servidor e banco em uso)

Cada perfil instalado manda também o nome do perfil, o servidor SQL e o banco (`perfil`). Com a licença validada, a CSAPI grava na tabela `csagente_perfis` (criada pela `migration_csagente_v7.sql`) uma linha por servidor e banco de cada licença, com o último usuário, a versão e o último uso. Servidor e banco ficam em maiúsculas.

- **Onde ver:** CSLicenca, "Painel CSAgente" > "Licenças", coluna "Perfis em uso" (`perfil: SERVIDOR / BANCO`, separados por vírgula), e a aba "Perfis do mcp-sql", com o detalhe de cada um.
- **Servidor SQL e Banco de Dados da licença:** continuam sendo os digitados no CSLicenca. Os perfis em uso vêm das máquinas e mostram o que está instalado de verdade.
- **Perfil removido:** a linha continua na tabela, e "Dias sem uso" vai aumentando.
- **Quando atualiza:** uma vez por dia por perfil, ao abrir o aplicativo de IA e na virada do dia. Só aparece depois do pacote com esse envio (26.12.23 rev. 6) instalado.
- **Sem a migration v7:** a CSAPI só deixa de registrar, e a coluna fica vazia. A licença funciona igual.

## Aviso de vencimento

A partir de 15 dias antes da validade, a IA avisa o usuário uma vez por dia que a licença vai vencer e orienta pedir a renovação. Ao renovar no CSLicenca (nova validade), o `.key` da máquina é atualizado sozinho na próxima verificação.

## Usuário do ERP liberado para o MCP (conferido na instalação e a cada dia)

Além da licença (que lista os usuários), o usuário do ERP de cada perfil precisa estar **ativo** e ser **gerente** (`PDVGerenteSN` = 1) **ou usuário do MCP** (variável `UsrMCPCEOSoftware` com `Conteudo` = 1 na tabela `UsuariosConfiguracaoVariavel`, uma linha por usuário em `CodUsuario`).

- **Na instalação:** o `configurar.py` recusa o usuário que não atende à regra. `-NaoExigirGerente` desliga a regra para o perfil, e essa escolha fica gravada (selada) na configuração.
  - A variável é lida com a conta de login. Se ela não tiver permissão na `UsuariosConfiguracaoVariavel` (script anterior a 24/12/2026 na base), quem não é gerente fica pendente e é conferido com a conta de leitura, logo depois da senha dela. Assim o usuário só do MCP não depende do gerente, que vai deixar de existir no ERP.
- **No app:** a mesma regra é conferida na primeira pergunta de cada dia, pela procedure `dbo.mcpUsuarioAcesso`.
  - Usuário negado: as ferramentas de consulta respondem que o MCP está indisponível e orientam pedir a liberação ao supervisor. A conferência é refeita a cada 5 minutos, então a liberação no ERP vale sem reabrir o aplicativo.
  - Sem a procedure, ou com o banco fora do ar: o MCP continua liberado e avisa.
- **A procedure:** o `criar_logins_csagente.sql` cria a `dbo.mcpUsuarioAcesso` em cada base e dá EXECUTE à `csagente_leitura`.
  - O instalador confere as bases dos perfis no final de toda execução e cria a procedure onde faltar (`configurar.py --criar-procedure`, `mcpsql/procedure_acesso.py`). Usa o usuário do Windows, se for administrador do SQL Server, ou uma conta administradora digitada na hora, que não é gravada. Evento `procedure_criada` no log.
  - Ela roda como dono e devolve só `Inativo`, `Gerente` e `UsuarioMCP` do código pedido, então a conta de leitura continua sem ler a `Usuarios`.
  - `UsuarioMCP` vem NULL enquanto o ERP não tem o campo; nesse caso só o gerente passa.
  - O prefixo é `mcp`, e não `cssp`, porque a atualização do ERP apaga as procedures `cssp`.
  - Recomendação para o ERP: a própria atualização da versão pode criar a procedure, se ela não existir, e dar o EXECUTE à `csagente_leitura`, se a conta existir. Assim ela nunca falta.
- **Auditoria:** evento `acesso_erp` no log do MCP, gravado a cada mudança de resultado.
