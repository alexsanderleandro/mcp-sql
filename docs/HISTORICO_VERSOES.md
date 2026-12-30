# Histórico de versões do MCP SQL CEOSoftware

O que foi incluído, modificado e corrigido em cada versão, da mais nova para a mais antiga.
A versão segue o formato `AA.MM.DD rev. N` (`version.py`) e sobe com o `update_version.py` antes de cada commit.

---

## 26.12.30 rev. 8 — 30/12/2026

### Incluído
- Fila de consultas: em cada perfil, as consultas de dados (`consultar_sql`, `exportar_consulta` e `gerar_dashboard`) rodam no banco uma de cada vez. Quando o aplicativo chama várias juntas, elas esperam a vez, e a espera não conta nos 60 segundos da consulta nem nos 3 minutos do dashboard. Se a vez não chega em 120 segundos (`ESPERA_FILA`), a consulta não roda e a IA é orientada a chamar de novo. A auditoria registra `espera_fila_s` (acima de 1 segundo) e `fila_esgotada`.
- Instruções do MCP: rodar as consultas de dados uma de cada vez, sem chamadas em paralelo.

### Modificado
- Perguntas prontas, versão 13 (`atualizado_em` 2026-12-30 16:46), nos três roteiros de churn (no complemento):
  - Receita líquida: receita mensal, faturamento, base e curva ABC descontam as devoluções dos 24 meses (antes, valor bruto).
  - Compra única (1 dia de compra em 24 meses): fica fora da receita mensal total, em risco e perdida e do churn de receita, porque contar a compra inteira como receita de todo mês inflava as somas (no teste, 36% da receita perdida). O painel ganha o 5º cartão "Compra única" (clientes e valor comprado); a análise mostra uma linha à parte e a fila marca "compra única". Esses clientes continuam nos estágios, no churn de clientes e na fila.
  - Consultas uma de cada vez, nunca em paralelo (a view de vendas é pesada).

### Documentação
- Guia do Usuário: receita sem devoluções, compra única e a fila de consultas na tabela de limites.
- Manual de instalação e README: a fila de consultas.

### Testes
- Consultas simultâneas rodam uma por vez e todas respondem; fila esgotada não roda a consulta nem o dashboard e fica na auditoria; espera na auditoria só acima de 1 segundo; instrução de uma consulta por vez; roteiros de churn com receita líquida, compra única e consultas uma de cada vez.

A versão 13 das perguntas deve ser publicada no Neon pelo CSLicenca.

---

## 26.12.30 rev. 7 — 30/12/2026

### Incluído
- Perguntas prontas: campo opcional `complemento` (até 2.000 caracteres, sem `{marcadores}`), que continua o `texto` quando o roteiro não cabe nos 2.000. O MCP entrega os dois juntos, no menu do aplicativo e na ferramenta `perguntas_prontas`. Versões anteriores a esta ignoram o campo e usam só o texto, que continua funcionando sozinho.

### Modificado
- Perguntas prontas, versão 12 (`atualizado_em` 2026-12-30 16:24):
  - "Painel de churn de clientes": o complemento explica a receita com o período, com o mesmo texto na legenda e nos cartões. Toda receita é a média mensal dos últimos 24 meses de cada cliente, não a venda de um mês, e os 12 meses só escolhem quem entra. Receita mensal total, em risco, perdida e churn de receita ganham definição e exemplo fictício coerentes com essa regra (antes, a legenda falava em 24 meses, o cartão em 12, e o exemplo não usava janela nenhuma).
  - "Análise de churn de clientes" e "Fila de reativação para o comercial": a mesma explicação da receita, no complemento.

### Documentação
- Guia do Usuário: receita mensal (média dos últimos 24 meses, com exemplo), receita mensal total, em risco, perdida e churn de receita.
- README: o campo `complemento` no formato das perguntas prontas.

### Testes
- Complemento: junta ao texto no `montar`, a pergunta sem ele não muda, e são recusados o complemento longo demais, com marcador ou que não é texto. Roteiro do painel de churn com a explicação da receita e o período.

A versão 12 das perguntas deve ser publicada no Neon pelo CSLicenca. Quem ainda está numa versão anterior do MCP recebe a lista sem erro, mas só vê a explicação nova da receita depois de instalar esta versão.

---

## 26.12.30 rev. 6 — 30/12/2026

### Modificado
- Perguntas prontas, versão 11 (`atualizado_em` 2026-12-30 15:34):
  - "Painel de churn de clientes": duas linhas de cartões com a mesma consulta. A linha Clientes mostra os que compraram em 12 meses e quantos estão no ciclo, em alerta, em risco alto e inativos, e a soma dos quatro estágios fecha com o total (antes, os clientes no ciclo não tinham cartão, e 2 + 3 + 38 não davam os 51). A linha Receita mensal mostra o total, a em risco, a perdida (inativos) e o churn de receita.
  - Fila de contato do painel e planilha "Fila de reativação para o comercial": começam por `CodEmpresa` e `CodCliente`, para bases com várias empresas.
  - Os três roteiros de churn agrupam por empresa e cliente, para os números baterem entre si quando a análise pega mais de uma empresa.
  - Para caber em 2000 caracteres, o roteiro do painel deixou de orientar quem ainda não tem `gerar_dashboard` (versões anteriores aos dashboards).
- `gerar_dashboard`: a mesma consulta em dois painéis roda uma vez só, e os dois usam o resultado (sem demora a mais nas duas linhas de cartões).
- Dashboard: linhas de cartões seguidas ficam juntas; a legenda e os destaques vêm depois da última.

### Documentação
- Guia do Usuário: as duas linhas de cartões do painel de churn e as colunas de empresa e cliente na fila e na planilha.
- README: a consulta repetida entre painéis e o agrupamento por empresa e cliente no churn.

### Testes
- Consulta repetida em dois painéis roda uma vez; duas linhas de cartões com a legenda depois; roteiros de churn com as duas linhas de cartões, as colunas de empresa e cliente e o agrupamento por empresa.

A versão 11 das perguntas deve ser publicada no Neon pelo CSLicenca.

---

## 26.12.30 rev. 5 — 30/12/2026

### Corrigido
- Painel de churn pedido como continuação da "Análise de churn de clientes" (ou digitado na conversa): a IA reaproveitava a consulta do resumo (15 maiores em alerta ou risco alto) e a fila do painel saía sem os inativos e sem o ciclo normal. Agora:
  - as instruções do MCP mandam a IA pegar o texto da pergunta pronta em `perguntas_prontas` e segui-lo quando o usuário pedir o que uma delas faz (ex.: o painel oferecido no fim de uma análise pronta), em vez de repetir a consulta anterior;
  - o roteiro da "Análise de churn de clientes" termina dizendo para seguir o texto de `painel_churn` ou `fila_churn_comercial` se o usuário aceitar o painel ou a planilha (perguntas prontas versão 9, `atualizado_em` 2026-12-30 14:25).

### Incluído
- Log: evento `pergunta_pronta`, com `origem` `menu` (o aplicativo pediu o texto da pergunta, com o `id`) ou `ferramenta` (a IA leu a lista em `perguntas_prontas`, com a `categoria` e o `total`). Mostra se a IA leu o roteiro antes de montar um painel.

### Documentação
- Guia do Usuário: aceitar o painel ou a planilha no fim da análise de churn, e o que fazer se o painel vier sem os inativos e sem o ciclo normal.
- README: o evento `pergunta_pronta` e a regra de seguir o texto da pergunta pronta oferecida numa resposta.

### Testes
- As instruções pedem para seguir o texto da pergunta pronta; o uso das perguntas fica no log; o roteiro do resumo leva ao do painel e ao da planilha.

A versão 9 das perguntas deve ser publicada no Neon pelo CSLicenca.

---

## 26.12.30 rev. 4 — 30/12/2026

### Modificado
- Perguntas prontas, versão 8 (`atualizado_em` 2026-12-30 14:06): no "Painel de churn de clientes", a fila de contato ganha a coluna do ciclo normal de cada cliente, em dias, ao lado dos dias sem compra, para mostrar por que ele está naquele estágio. Quem tem menos de 3 dias de compra em 24 meses não tem ciclo próprio e aparece como "faixa fixa" (régua de 30/60/90 dias). O texto continua com até 2000 caracteres.

### Documentação
- Guia do Usuário: a coluna do ciclo normal na fila do painel de churn.

### Testes
- Roteiro do painel de churn: a coluna do ciclo normal.

O programa (servidor MCP) é o mesmo da rev. 3; mudaram só a lista de perguntas e o Guia. A versão 8 das perguntas deve ser publicada no Neon pelo CSLicenca.

---

## 26.12.30 rev. 3 — 30/12/2026

### Incluído
- Dashboard que se explica: passar o mouse num cartão (ou tocar nele, ou dar foco pelo teclado) abre um quadro com o que o número significa (`calculo`), as contas do programa, o valor exato quando o número aparece arredondado e um exemplo com números fictícios. Um **i** ao lado do rótulo mostra que há explicação. Vale para todo dashboard.
- `gerar_dashboard`: campo `exemplo` nos cartões e nos painéis (conta com números fictícios, até 300 caracteres). Na seção "Como os números são calculados", a linha com exemplo ganha um **i**: o exemplo abre ao passar o mouse no nome e sai escrito na impressão e no PDF.
- `gerar_dashboard`: parâmetro `legenda` (até 8 pares `termo` e `texto`), mostrado em "Como ler este painel", logo depois dos cartões. Sem cartões, a legenda vai para o topo.
- Tudo feito só com CSS, sem JavaScript. Versões anteriores do MCP ignoram `exemplo` e `legenda`, e o dashboard sai como antes.

### Modificado
- Perguntas prontas, versão 7 (`atualizado_em` 2026-12-30 12:07):
  - "Painel de churn de clientes": a fila de contato passa a trazer também os inativos, em até 50 clientes, na ordem risco alto, alerta e inativo; em cada estágio, curva A e maior receita primeiro. Antes eram só alerta e risco alto (na base Local, 5 clientes).
  - O primeiro cartão passa a se chamar "Clientes que compraram em 12 meses" (antes, "Clientes na base"). Cada parte do painel traz um exemplo fictício, e a legenda explica cada estágio, com a regra, e a curva ABC.
  - O texto continua com até 2000 caracteres, para as versões já instaladas aceitarem a lista.
- Descrição da ferramenta `gerar_dashboard`: pede rótulos que se entendam sozinhos, um exemplo fictício quando a conta não for óbvia e a legenda dos termos do painel.

### Documentação
- Guia do Usuário: o quadro ao passar o mouse nos cartões, o **i** com o exemplo fictício, a legenda "Como ler este painel" e a nova ordem da fila de contato do churn.
- README: `exemplo` e `legenda` no `gerar_dashboard` e o item "Painel que se explica".

### Testes
- Quadro do cartão (exemplo, valor exato e escape do texto), exemplo na seção de cálculos (tela e impressão, com a dica do **i** só na tela), linha sem exemplo, posição da legenda com e sem cartões, validação da legenda e passagem de `legenda` e `exemplo` pela ferramenta.
- Roteiro do painel de churn: a nova ordem da fila, o rótulo do primeiro cartão, o exemplo fictício e a legenda.

O MCP precisa ser atualizado para os quadros, os exemplos e a legenda aparecerem. A versão 7 das perguntas deve ser publicada no Neon pelo CSLicenca.

---

## 26.12.30 rev. 2 — 30/12/2026

### Corrigido
- `reaplicar_permissoes_pos_atualizacao.sql` (para a DLL de atualização do ERP) estava desatualizado desde a primeira versão: dava à `csagente_login` leitura da tabela `Usuarios` inteira, com as colunas de senha. Agora dá as mesmas permissões do `criar_logins_csagente.sql`, numa base só e sem senhas: EXECUTE na `csspValidaSenha`, só as colunas da validação em `Usuarios`, `Empresas` e `UsuariosConfiguracaoVariavel`, EXECUTE na `mcpUsuarioAcesso` para a `csagente_leitura` e o bloqueio das colunas sensíveis em todas as tabelas e views. Mostra `OK: <base>` no fim.

### Modificado
- Instalador: a falta de permissão da conta de login (erro 229 ou 230, como a `csspValidaSenha` recriada por uma atualização do ERP) é explicada com o objeto, a causa e o SQL que devolve as permissões, em vez de "Falha ao validar a senha (permissão da conta de login ou procedure ausente)". A base sem a `csspValidaSenha` (erro 2812) tem explicação própria. O erro original vai no fim, como detalhe técnico. Vale também para a falha ao listar as empresas.

### Documentação
- Manual de instalação: no Passo 0, o bloco "Depois de cada atualização do ERP: reaplicar as permissões (sem senhas)", com o SQL; o aviso do Passo 0 manda reaplicar depois de cada atualização; e, em "Se algo der errado", o erro "não tem permissão para executar a dbo.csspValidaSenha".
- README: para que serve cada script SQL.

### Testes
- A mensagem do instalador em inglês e em português, a procedure ausente, e o script de reaplicar igual ao completo (colunas da conta de login, colunas sensíveis, sem senhas nem criação de objetos) e igual à cópia do manual.

O programa (servidor MCP) e as perguntas são os mesmos da rev. 1; mudaram o instalador, o script SQL e os manuais.

---

## 26.12.30 rev. 1 — 30/12/2026

### Incluído
- Perguntas prontas: análise de churn de clientes (versão 6 da lista, 49 perguntas). O churn é medido pelo tempo sem compra comparado com o ciclo de recompra de cada cliente (até 1,5× = no ciclo, 2× = alerta, 3× = risco alto, acima = inativo); quem tem menos de 3 dias de compra em 24 meses usa 30/60/90 dias. Traz receita mensal, curva ABC, os 3 grupos que o cliente mais comprava, títulos vencidos, bloqueio e devoluções com o motivo.
  - `clientes_sem_compra` passa a ser "Análise de churn de clientes" (resumo na conversa, com os 15 maiores em risco e o motivo provável).
  - Nova `painel_churn` ("Painel de churn de clientes", categoria Painéis): cartões, 2 gráficos e a fila de contato; argumento `formato` (navegador ou pdf).
  - Nova `fila_churn_comercial` ("Fila de reativação para o comercial"): planilha com todos os clientes em alerta, risco alto ou inativos; argumento opcional `vendedor`.
- Dashboard em PDF: `gerar_dashboard` com `pdf=true` grava também o PDF ao lado do HTML e abre o PDF. A impressão é feita pelo Microsoft Edge do Windows (ou Google Chrome), em modo invisível, sem instalar nada (`mcpsql/pdf.py`). Se falhar, o HTML fica gravado e a IA orienta Imprimir → Salvar como PDF.
- Aviso da LGPD em todo arquivo baixável (fonte 7, itálico, centralizado): no rodapé de cada página impressa do dashboard e do PDF, no fim da página na tela, e na planilha do Excel no rodapé de impressão de todas as abas (imagem `mcpsql/rodape_lgpd.png`, porque o Excel aceita só 255 caracteres no rodapé) e escrito abaixo dos dados e na aba Sobre.
- `ferramentas/gerar_rodape_lgpd.py` (fora do pacote): gera a imagem do rodapé pelo Edge.

### Documentação
- Guia do Usuário: seção "Churn de clientes", dashboard em PDF e o aviso da LGPD nos arquivos.
- Manual de instalação e requisitos: Edge para o PDF, as perguntas de churn e o aviso da LGPD.
- README: parâmetro `pdf` do `gerar_dashboard`, churn e aviso da LGPD.

### Testes
- `tests/test_pdf.py` (navegador ausente, tempo esgotado, arquivo vazio ou que não é PDF, sem shell, perfil temporário apagado), PDF no `gerar_dashboard`, aviso da LGPD no HTML e na planilha, e as perguntas de churn.

---

## 26.12.29 rev. 2 — 29/12/2026

### Documentação
- Manual de instalação: dois cliques no `instalar.cmd` ou no `desinstalar.cmd`, no Explorer, já abrem a instalação ou a desinstalação (sem abrir o PowerShell nem estar na pasta). O desinstalar pelos dois cliques remove todos os perfis do usuário, com confirmação; para um perfil só, continua o comando com `-Perfil`.
- Manual de instalação: a licença pode ser copiada depois da instalação para `C:\CEOSoftware\mcp-ceosoftware` (copiar e colar, não arrastar), reabrindo o aplicativo de IA. Em servidor de terminais, o `-SomenteConfigurar -Licenca` continua recomendado, para a licença se atualizar sozinha para todos os usuários.

### Modificado
- Instalador: o aviso de licença ausente diz para copiar e colar o `.key` na pasta (ou usar o `.\instalar.cmd -SomenteConfigurar -Licenca`) e reabrir o aplicativo, em vez de citar o `instalar.ps1`.

O app (servidor MCP) e as perguntas são os mesmos da rev. 1.

---

## 26.12.29 rev. 1 — 29/12/2026

### Corrigido
- Instalador: o usuário do ERP marcado só como usuário do MCP (variável `UsrMCPCEOSoftware` = 1, sem ser gerente) era recusado nas bases com o `criar_logins_csagente.sql` anterior a 24/12/2026, porque a conta de login não lê a `UsuariosConfiguracaoVariavel` e o instalador aceitava só gerentes. Agora quem não é gerente fica pendente e é conferido com a conta de leitura, logo depois da senha dela ("validado como usuário do MCP (conferido com a conta de leitura)").

### Modificado
- A recusa do login diz o que foi achado na variável: não gravada para o usuário ou gravada com outro valor (precisa ser 1).

### Documentação
- Manual de instalação (tabela de erros do login do ERP) e `docs/INTERNO_licenca.md`: a conta de login sem permissão na tabela não impede mais a instalação.

O app (servidor MCP) e as perguntas são os mesmos da rev. 11; mudou só o instalador.

---

## 26.12.28 rev. 11 — 28/12/2026

### Documentação
- As duas últimas frases que mandavam "rodar o `instalar.ps1`" (máquinas antigas, no manual; aviso da atualização do `.key`, no README) passam a usar `.\instalar.cmd`, para todo comando de instalar e desinstalar ficar no `.cmd`.

O programa (MCP) é o mesmo da rev. 10, e as perguntas também.

---

## 26.12.28 rev. 10 — 28/12/2026

### Documentação
- Manual de instalação e README: deixam claro que os comandos com `.\` (instalar.cmd, desinstalar.cmd e os com `.\.venv\Scripts\python.exe`) só rodam com o PowerShell dentro de `C:\CEOSoftware\mcp-sql`. O passo 3 mostra como abrir o PowerShell na pasta (Shift + botão direito ou `cd`), o passo 4 lembra disso e "Se algo der errado" trata o erro "não é reconhecido".

O programa (MCP) é o mesmo da rev. 9, e as perguntas também.

---

## 26.12.28 rev. 9 — 28/12/2026

### Modificado
- Perguntas prontas: o `atualizado_em` do `perguntas_padrao.json` passa a ter data e hora (AAAA-MM-DD HH:MM), para conferir com a data e a hora da publicação no CSLicenca. Listas antigas, só com a data, continuam válidas.
- A descrição do formato explica a numeração: o número publicado é o maior entre a última versão publicada + 1 e o `versao` do arquivo, que deve subir a cada mudança no conteúdo (CSLicenca 26.12.28 rev. 1).

### Testes
- Novo teste: o arquivo do pacote precisa trazer data e hora no `atualizado_em`.

O programa (MCP) é o mesmo da rev. 8, e as perguntas também.

---

## 26.12.28 rev. 8 — 28/12/2026

### Incluído
- Atalhos `instalar.cmd` e `desinstalar.cmd`: rodam o instalador e o desinstalador sem esbarrar na política de execução do PowerShell (chamam o `.ps1` com `-ExecutionPolicy Bypass` e repassam os parâmetros). O analista roda `.\instalar.cmd` em vez do comando longo; com dois cliques, sem parâmetros, o atalho pausa no fim para mostrar o resultado.

### Documentação
- Guia do analista e README passam a usar `.\instalar.cmd` / `.\desinstalar.cmd`, mantendo o comando `powershell -ExecutionPolicy Bypass -File .\instalar.ps1` como alternativa, caso em algum ambiente travado até o `.cmd` seja barrado.

O programa (MCP) é o mesmo da rev. 7.

## 26.12.28 rev. 7 — 28/12/2026

### Documentação
- Guia do usuário: nova seção "Limites de uso", com os seis limites do guia do analista (linhas por resposta, por planilha e por dia, dashboard, consultas por minuto e tempo de cada consulta), o porquê de cada um e o que fazer ao atingi-lo. Links para ela no menu, na seção do Excel e nas mensagens comuns.

O programa é o mesmo da rev. 6.

## 26.12.28 rev. 6 — 28/12/2026

### Incluído
- Dashboards: seção "Como os números são calculados", no fim da página e na impressão, com a conta de cada cartão, gráfico e tabela. A IA descreve a conta da consulta dela (`calculo` no cartão, `criterio` no gráfico e na tabela), e o programa acrescenta o que ele mesmo calculou: valor comparado, meta, limites do alerta, média da linha, participação e totais.
- `gerar_dashboard` recusa o pedido sem a conta explicada, antes de consultar o banco, e diz tudo o que falta de uma vez.

### Modificado
- Perguntas prontas, versão 5: os 6 painéis trazem a definição de cada número.
- Alertas dos painéis prontos com limites fixos, em vez de escolhidos pela IA: % vencido a receber (5% e 10%; antes o alerta ficava no valor vencido), pagamentos vencidos (qualquer valor é crítico), itens abaixo do mínimo, saldo negativo e contas que vencem hoje (1 e 10).

### Corrigido
- Painel de estoque: itens sem estoque mínimo cadastrado podiam ser contados como abaixo do mínimo.
- Painel de compras: a contagem de notas de entrada podia incluir devoluções.

### Documentação
- README e guia do usuário: a seção nova dos dashboards e onde ficam as definições dos painéis prontos.

---

## 26.12.28 rev. 5 — 28/12/2026

### Documentação
- Guia do analista, Passo 5: quem pode criar a `dbo.mcpUsuarioAcesso` (conta `sysadmin` ou dona da base), o que o cliente perde sem ela e o que fazer quando quem instala não tem a conta administradora. Em servidor de teste da CEOSoftware, pode ficar sem.
- Guia do analista: a lista "Antes de agendar" cita a procedure, e a parte de problemas aponta para o Passo 5.

### Corrigido
- Guia do analista, problema "a área não está liberada no ERP": ainda mandava liberar a consulta em todos os sistemas. Agora segue a regra da rev. 4 (WinConte ou Gestão).

---

## 26.12.28 rev. 4 — 28/12/2026

### Corrigido
- Permissões do ERP: um bloqueio antigo num sistema que a empresa não usa (ex.: CSFinanc) fechava a área na IA, mesmo com a consulta liberada no ERP em uso.

### Modificado
- Quem decide as áreas são o WinConte e o Gestão (`CSCOMERCIAL`). Os outros sistemas (CSFinanc, CSCompras, CSBalcao, CSPAFECF...) só contam para a rotina que o usuário não tem em nenhum dos dois. Bloqueio no WinConte ou no Gestão continua valendo (`SISTEMAS_PRINCIPAIS`, em `mcpsql/permissoes.py`).
  - Um bloqueio feito só num dos outros sistemas deixa de valer se a rotina estiver liberada no WinConte ou no Gestão.
  - Uma área liberada só por um dos outros sistemas fica bloqueada se as rotinas dela estiverem bloqueadas no WinConte ou no Gestão.
- `situacao_licenca` lê as permissões do ERP de novo na hora, sem esperar os 10 minutos. As instruções e a recusa por permissão mandam a IA usá-la quando o usuário disser que a área já foi liberada.

### Incluído
- Motivo de cada bloqueio, com a rotina e o sistema (ex.: "mnuCnsContasReceber bloqueada em WinConte"): no `configurar.py --mostrar` e `--testar`, no final da instalação, em `o_que_bloqueia` da `situacao_licenca` e no evento `permissoes` do log.
- Testes da regra dos sistemas, do motivo e da leitura na hora.

### Documentação
- Guia do analista (Permissões do ERP), guia do usuário, README e `docs/DICIONARIO_AREAS.md` com a regra nova.

---

## 26.12.28 rev. 3 — 28/12/2026

### Incluído
- O instalador cria a procedure `dbo.mcpUsuarioAcesso` onde ela faltar. No final de toda execução, também quando só atualiza o programa, ele confere a base de cada perfil (`configurar.py --criar-procedure`, `mcpsql/procedure_acesso.py`).
  - Usa o usuário do Windows, se ele for administrador do SQL Server ou dono da base. Senão, pede uma conta administradora uma vez por servidor (Enter = `sa`, N = deixar para depois). A senha não é gravada.
  - Só a base do perfil é alterada, e só com esta procedure, numa transação. Contas e senhas não mudam, e as contas do MCP continuam sem permissão para criar nada.
  - Depois de criar, executa a procedure com a conta de leitura e avisa se o usuário do ERP do perfil vai ficar bloqueado.
  - Perfil instalado com `-NaoExigirGerente` não entra, porque não usa a conferência diária.
  - `-SemProcedure` desliga o passo. Evento `procedure_criada` no log.
- `tests/test_procedure_acesso.py`; o teste das cópias da procedure compara também a do programa.

### Modificado
- Avisos de "falta a procedure" (app e instalador): orientam rodar o instalador de novo, e não mais o `criar_logins_csagente.sql`, que redefine as senhas das contas.

### Documentação
- Guia do analista (Passo 0, Passo 5 e problemas), README e `docs/INTERNO_licenca.md` explicam a criação pelo instalador.

---

## 26.12.28 rev. 2 — 28/12/2026

### Documentação
- Guia do analista, Passo 0: SQL separado, só para criar a `dbo.mcpUsuarioAcesso` em todas as bases do ERP do servidor. Não cria contas nem altera senhas: serve para o servidor já configurado, quando o MCP ou o instalador avisa que falta a procedure. O aviso na parte de problemas leva a esse SQL.

### Incluído
- Teste que compara a procedure do SQL separado com a do `criar_logins_csagente.sql`, para as duas cópias continuarem iguais.

---

## 26.12.28 rev. 1 — 28/12/2026

### Incluído
- Dashboards: ferramenta `gerar_dashboard` (`mcpsql/dashboard.py`). A IA monta uma página HTML com cartões, gráficos (colunas, barras, linha e participação) e tabelas, gravada em `Documentos\CEOSoftware\Exportacoes` e aberta no navegador.
  - Cartões: valor, comparação com o período anterior, meta, alerta, destaque e mini-tendência. Os destaques (concentração, melhor e pior dia, variações) são calculados pelo MCP; a análise escrita pela IA aparece identificada.
  - Arquivo único, sem JavaScript e sem nada da internet, com o texto do banco tratado antes de entrar na página. Sai em PDF pela impressão do navegador.
  - Cada consulta passa pelas mesmas regras do `consultar_sql` (só leitura, empresa, permissões do ERP, dados pessoais mascarados). Se uma falhar, nada é gravado e o erro diz qual painel corrigir.
  - Limites: 8 painéis, 12 consultas e 180 segundos por dashboard. Conta como 1 consulta no limite por minuto. `--limite-exportacao 0` também desliga os dashboards.
  - Auditoria: eventos `dashboard` e `dashboard_erro` no log.
- Perguntas prontas versão 4 (47 perguntas): categoria "Painéis", com vendas do mês, financeiro, estoque, compras do mês, auto peças (só para o segmento) e resumo do dia. Publicar no CSLicenca depois de instalar esta versão nos clientes: os painéis dependem da ferramenta nova.
- `tests/test_dashboard.py`.

### Modificado
- `mcpsql/exportacao.py`: a escolha do nome do arquivo serve também para `.html`.

### Documentação
- Guia do usuário: seção "Dashboards". Guia do analista, requisitos do cliente e README citam os dashboards.
- Guia do analista, Passo 0: ao rodar o script de novo com perfis já instalados, usar as mesmas senhas; com outra, os perfis param de conectar até serem refeitos.

---

## 26.12.24 rev. 2 — 24/12/2026

### Corrigido
- Usuário do MCP: a marcação fica na tabela `UsuariosConfiguracaoVariavel` (linha com o `CodUsuario`, `NomeVariavel` = `UsrMCPCEOSoftware` e `Conteudo` = 1), e não numa coluna da `Usuarios`. O instalador (`mcpsql/erp.py`) e a procedure `dbo.mcpUsuarioAcesso` da conferência diária passam a ler a variável dessa tabela.

### Modificado
- `criar_logins_csagente.sql`: a `csagente_login` lê só `CodUsuario`, `NomeVariavel` e `Conteudo` da `UsuariosConfiguracaoVariavel`; saiu a permissão na coluna `UsrMCPCEOSoftware` da `Usuarios`. A procedure é recriada com a leitura nova: **rode o script de novo** nos servidores onde a rev. 1 já rodou.
- Avisos do instalador: "a conta de login não lê a tabela UsuariosConfiguracaoVariavel" (script antigo) e "a base não tem a tabela UsuariosConfiguracaoVariavel" (ERP desatualizado); nos dois casos só gerentes passam.

### Documentação
- README, `docs/INTERNO_licenca.md`, guia do analista (script, checklists e tabela de mensagens) e textos do instalador citam a variável na `UsuariosConfiguracaoVariavel`.

---

## 26.12.24 rev. 1 — 24/12/2026

### Incluído
- Usuário do MCP: o login do ERP no instalador aceita o usuário ativo que for gerente (`PDVGerenteSN` = 1) **ou** usuário do MCP (campo novo `UsrMCPCEOSoftware` = 1 na tabela `Usuarios`), e mostra como ele foi validado.
- Conferência diária no app (`mcpsql/acesso_erp.py`): na primeira pergunta de cada dia, o servidor confere de novo se o usuário do ERP continua ativo e gerente ou usuário do MCP.
  - Negado (sem permissão, inativo ou fora do cadastro): as ferramentas de consulta respondem que o MCP está indisponível e orientam pedir a liberação ao supervisor. A conferência é refeita a cada 5 minutos.
  - Sem a procedure ou com o banco fora do ar: o MCP continua liberado e avisa.
- Procedure `dbo.mcpUsuarioAcesso`, criada pelo `criar_logins_csagente.sql` em cada base, com EXECUTE para a `csagente_leitura`.
  - Roda como dono e devolve só inativo, gerente e usuário do MCP do código pedido: a conta de leitura continua sem ler a `Usuarios`.
  - Prefixo `mcp`, e não `cssp`, porque a atualização do ERP apaga as procedures `cssp`.
- `situacao_licenca` ganhou o campo `usuario_erp`. Evento `acesso_erp` na auditoria.

### Modificado
- `criar_logins_csagente.sql`: a `csagente_login` passa a ler a coluna `UsrMCPCEOSoftware`.
- Base sem o campo (ERP desatualizado), ou conta de login sem permissão nele (script antigo): só gerentes passam, com aviso do motivo.
- A configuração grava se o perfil exige a regra (`exigir_gerente`; falso com `-NaoExigirGerente`).
  - Configurações anteriores ficam com a exigência: um perfil instalado com `-NaoExigirGerente` precisa ser configurado de novo.
- Conferência da conta de leitura: o EXECUTE na `dbo.mcpUsuarioAcesso` não conta como permissão indevida, e há aviso quando a procedure falta.

### Documentação
- Guia do analista:
  - seção "Acesso negado no login do ERP";
  - item "A IA diz que o usuário do ERP não está liberado para o MCP";
  - a procedure, no Passo 0.
- Guia do usuário: mensagem do usuário não liberado.
- Requisitos (HTML e txt), README e `docs/INTERNO_licenca.md`: a regra nova e a procedure.

---

## 26.12.23 rev. 6 — 23/12/2026

### Incluído
- A verificação diária da licença manda também o perfil instalado (nome, servidor SQL e banco). A CSAPI grava na tabela `csagente_perfis` (migration v7), e o painel do CSAgente no CSLicenca mostra os perfis em uso de cada licença, com versão e último uso por perfil.

### Documentação
- README e `docs/INTERNO_licenca.md`: o que a validação manda à CSAPI e onde ver perfis, versão do MCP em uso e último acesso no painel.

---

## 26.12.23 rev. 5 — 23/12/2026

### Incluído
- Segmento **CEOSOFTWARE** (uso interno: analistas e diretoria): vê as perguntas prontas de todos os segmentos. As áreas bloqueadas no ERP continuam escondidas. A orientação do segmento pede à IA para conferir se o banco é de um cliente do ramo antes de usar uma pergunta de segmento.

### Corrigido
- Aviso "perguntas prontas atualizadas" perdido: uma conversa em segundo plano do Claude Desktop (tarefa agendada) recebia o aviso, que saía uma vez só por usuário do Windows. Agora, nas 24 horas depois da atualização, a primeira resposta de cada outro servidor do MCP (outro perfil ou aplicativo) repete o aviso uma vez.

### Documentação
- Guia do analista, README e `docs/INTERNO_licenca.md`: segmento CEOSOFTWARE e repetição do aviso por 24 horas.

---

## 26.12.23 rev. 4 — 23/12/2026

### Modificado
- Perguntas de autopeças conferidas numa base real de autopeças: "Vendas por marca" virou "Vendas por montadora e fornecedor" (a marca da peça costuma estar vazia no cadastro).
- Orientação de autopeças: a aplicação costuma vir na descrição depois de '...', a montadora é a primeira palavra depois dela e o fornecedor fica em RazaoSocial do CnsProdutos.

---

## 26.12.23 rev. 3 — 23/12/2026

### Incluído
- Segmento do cliente: a licença (CSLicenca) traz até 3 segmentos de atividade, e o MCP mostra primeiro as perguntas prontas do ramo do cliente e esconde as dos outros ramos.
- Parágrafo "SEGMENTO DO CLIENTE" nas instruções da IA, com a orientação de cada segmento (onde estão os dados do ramo e como interpretá-los).
- Lista de perguntas versão 3: os 10 segmentos descritos; 6 perguntas de comércio varejista (ticket médio, dia da semana, curva ABC, vendas por grupo, devoluções, campeões sem estoque) e 5 de autopeças (aplicação, código original, equivalente disponível, vendas por marca, giro para repor).
- `situacao_licenca` mostra o segmento do cliente.

### Modificado
- Formato do `perguntas.json`: objeto `segmentos` opcional no topo e campo `segmentos` opcional em cada pergunta.
- Leitura do `.key`: os segmentos do token entram na situação da licença e são mantidos quando o `.key` é atualizado pela CSAPI.

### Documentação
- Guia do analista: "Perguntas do segmento do cliente". Guia do usuário: perguntas do ramo. README e documento interno da licença: segmentos.

---

## 26.12.23 rev. 2 — 23/12/2026

### Incluído
- **Gráfico na planilha do Excel:** `exportar_consulta` ganhou o parâmetro `grafico` (colunas, barras, linha ou pizza). A aba "Gráfico" abre primeiro; a primeira coluna é o rótulo e as colunas de valor seguintes viram as séries (até 4, sem os códigos). Série 10x maior ou menor que a primeira vai para o eixo da direita (em barras fica de fora); na pizza, fatias abaixo de 3% ficam sem rótulo. A aba "Sobre" e a resposta dizem o que entrou no gráfico ou por que ele não foi gerado.
- **Dicas de correção para erros comuns de T-SQL**, pelo número do erro (vale em inglês e em português): conta com data, coluna fora do GROUP BY, formato de data, divisão por zero, agregado dentro de agregado, coluna ambígua, apelido errado, funções de outros bancos (NOW, DATETRUNC) e ILIKE.
- `.svnignore` com os arquivos locais que o SVN não deve versionar.

### Modificado
- **Nomes parecidos no erro de coluna ou tabela:** além da grafia, sugere pelas palavras do nome ('ValorTotal' → TotalProduto) e dá sugestões para cada coluna errada da consulta (até 3), não só para a primeira.
- `exportar_consulta` pode ser usada quando o usuário pede a planilha (ou um gráfico), além de quando confirma a exportação oferecida.
- `.gitignore` ignora a pasta `.svn/`.

### Documentação
- Guia do usuário: "Planilha com gráfico", com exemplos de pedido e quando usar cada tipo.
- Guia do analista (tabela de limites) e README (parâmetros da `exportar_consulta`).

---

## 26.12.23 rev. 1 — 23/12/2026

### Documentação
- Docstring em todas as funções e classes que ainda não tinham, em `mcpsql/` e `servidor_sql.py` (licença, perguntas prontas, permissões, servidor e controle de uso).

---

## 26.12.22 rev. 1 — 22/12/2026

### Incluído
- **Guia do usuário** (`Guia do Usuario MCP SQL CEOSoftware.html`), para quem vai perguntar à IA: como perguntar, exemplos por área, perguntas prontas em cada aplicativo, bases e empresas, listas grandes e Excel, conferir a resposta, mensagens comuns e privacidade. Vai no pacote e em `dist\`.
- **Aviso de vencimento da licença:** a partir de 15 dias antes, uma vez por dia por usuário (`aviso_vencimento.json`); `situacao_licenca` mostra `dias_para_vencer`.
- **Planilha do Excel:** formato de valor com milhar e decimais nas colunas decimais, aba "Sobre" (conteúdo, data, linhas, empresa, origem, usuário do ERP, consulta) e link para abrir o arquivo; `exportar_consulta` ganhou o parâmetro `descricao`.
- **Versão instalada:** a verificação diária da licença envia `programa_versao`; a CSAPI grava a versão e o último uso por usuário (migration v6 no Neon) e o CSLicenca mostra na aba "Acessos do mcp-sql".

### Modificado
- **Erros de acesso ao banco em linguagem simples** (servidor fora do ar ou fora da VPN, conta recusada, banco indisponível, driver ausente, tempo limite), com o detalhe técnico separado.
- Instruções: linha curta de conferência no fim das respostas com números (período, empresa, servidor/banco, critério) e orientação para repassar os erros de acesso.

### Corrigido
- Falha passageira na verificação da licença (banco ou internet fora ao abrir o aplicativo) bloqueava as consultas o dia todo; agora é conferida de novo depois de 1 minuto.

### Documentação
- Guia do analista: entrega do guia do usuário, aviso de vencimento, nova tentativa da licença e tabela das mensagens de acesso ao banco.
- README (pacote com o guia do usuário) e `docs/INTERNO_licenca.md` (acessos e aviso de vencimento).

---

## 26.12.21 rev. 11 — 21/12/2026

### Documentação
- Plano da atualização automática do programa pela API (pausado, nada implementado): `docs/PLANO_atualizacao_automatica.md`, de uso interno, fora do pacote.

---

## 26.12.21 rev. 10 — 21/12/2026

### Modificado
- Conhecimento do ERP (`mcpsql/conhecimento_erp.md`, igual ao do CSAgente): orientação para perguntas sobre impostos (ICMS, ST, FCP, DIFAL, IPI, PIS, COFINS, IBS, CBS e IS).
  - Tabelas por item: MovimentoEstoque (PIS e COFINS), MovimentoEstoqueICMS e MovimentoEstoqueIPI (pelo NumRegistro), MovimentoEstoquePISCOFINS (códigos) e MovimentoEstoqueUB (IBS, CBS e IS).
  - Totais por nota: NotaSaidaUB e NotaEntradaUB, que já são a soma dos itens. A IA usa a nota ou os itens, nunca os dois somados.
  - Não usa as cópias de ICMS, ST e IPI do MovimentoEstoque. Orçamentos e pré-vendas ficam de fora.

---

## 26.12.21 rev. 9 — 21/12/2026

### Modificado
- Lista de perguntas prontas do pacote (`mcpsql/perguntas_padrao.json`) na versão 2, com 30 perguntas. Entraram:
  - Vendas: margem de contribuição dos produtos, vendedores (volume x desconto e margem) e taxa de conversão de orçamentos;
  - Financeiro: projeção de fluxo de caixa e rentabilidade real por cliente;
  - Estoque: risco de ruptura;
  - Compras: compras acima do menor custo recente;
  - Fiscal: auditoria de divergências de CFOP/CST;
  - Geral: resumo executivo e anomalias (sem área, aparece para todos).
- Perguntas de valor de estoque e margem passam a perguntar o tipo de custo (argumento `tipo_custo`).

---

## 26.12.21 rev. 8 — 21/12/2026

### Corrigido
- Codex: "quais perguntas prontas existem?" não chegava ao MCP. O Codex carrega os MCP sob demanda e mostra à IA só o começo das instruções (uns 250 caracteres), que não citava as perguntas prontas. As instruções agora começam com "ERP CEOSoftware: consulta SOMENTE LEITURA e perguntas prontas (ferramenta perguntas_prontas)..."; o aviso de segurança continua nos primeiros 512 caracteres.

---

## 26.12.21 rev. 7 — 21/12/2026

### Incluído
- Perguntas prontas da CEOSoftware (`mcpsql/perguntas.py`, lista do pacote em `mcpsql/perguntas_padrao.json`, com 21 perguntas):
  - aparecem como prompts do MCP: no Claude Desktop, no botão "+" de cada perfil; no Claude Code, como `/mcp__<perfil>__<id>`. A pergunta escolhida leva o servidor e o banco do perfil;
  - nova ferramenta `perguntas_prontas(categoria)`, para o Codex e o Antigravity, que não mostram o menu de prompts;
  - a pergunta de uma área sem permissão no menu do ERP não aparece; com a licença recusada, nenhuma aparece;
  - atualização pela CSAPI: na verificação da licença o MCP manda `perguntas_versao` e, havendo versão maior publicada pelo CSLicenca, regrava `C:\CEOSoftware\mcp-ceosoftware\perguntas.json` (cópia da anterior em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\perguntas_anteriores`). Lista inválida é recusada; as perguntas nunca mudam o resultado da licença;
  - aviso de atualização na resposta seguinte de ferramenta (`aviso_ao_usuario`), uma vez por versão e por usuário do Windows; o servidor avisa o aplicativo (`prompts/list_changed`);
  - `situacao_licenca` mostra a versão das perguntas; log com `perguntas_atualizadas`, `perguntas_erro` e `perguntas_carregadas`.
- `instalar.ps1`: copia a lista do pacote para a pasta comum quando ela falta, é inválida ou é mais velha, com permissão de alteração para os Usuários (como nos `.key`).

### Modificado
- `mcpsql/licenca.py`: a resposta da CSAPI aceita até 512 KB (antes 64 KB), porque pode trazer a lista de perguntas.
- Instruções do servidor: citam a ferramenta `perguntas_prontas` e pedem para repassar o `aviso_ao_usuario`.
- `desinstalar.ps1`: a remoção completa apaga também o `perguntas_aviso.json`.

### Documentação
- README: seção "Perguntas prontas", a ferramenta nova e o `perguntas.json` na pasta comum.
- Guia HTML: seção "Perguntas prontas" (onde aparecem em cada aplicativo, atualização, versão instalada e erro de permissão).
- `Requisitos MCP SQL CEOSoftware.html` e `docs/REQUISITOS_cliente.txt`: menção às perguntas prontas.
- `docs/INTERNO_licenca.md`: como publicar, voltar atrás e manter o pacote em dia.
- Depende da CSAPI com o campo `perguntas_atualizadas` e da `migration_csagente_v5.sql` do CSLicenca no banco CSAgente. Sem elas, o MCP funciona com a lista do pacote.

---

## 26.12.21 rev. 6 — 21/12/2026

### Documentação
- `Requisitos MCP SQL CEOSoftware.html` e `docs/REQUISITOS_cliente.txt`: removida a seção da licença do MCP SQL (cálculo por usuários e CNPJs e conferência diária); as seções foram renumeradas.

---

## 26.12.21 rev. 5 — 21/12/2026

### Documentação
- Novo `Requisitos MCP SQL CEOSoftware.html`, para enviar ao cliente: o que é, licença, conta num aplicativo de IA (planos recomendados e por que um plano pago), computador do usuário, servidor SQL, limites de uso, celular, privacidade e o que providenciar antes da instalação. Vai para `dist\` junto com o guia, fora do zip.
- Guia HTML: a seção "Requisitos do cliente" ficou resumida, com o arquivo a enviar ao cliente e a lista a confirmar antes de agendar.

---

## 26.12.21 rev. 4 — 21/12/2026

### Documentação
- Guia HTML: nova seção "Requisitos do cliente", a primeira da página: licença (usuários + CNPJs), conta num aplicativo de IA (planos recomendados e por que um plano pago), computador do usuário, servidor SQL, uso pelo celular, privacidade e a lista do que o cliente deve providenciar.
- `docs/REQUISITOS_cliente.txt`: a IA orienta pedir a liberação da área ao supervisor.

---

## 26.12.21 rev. 3 — 21/12/2026

### Documentação
- Guia HTML, seção "Atualização automática da licença": o `.key` recebe sempre a licença do mesmo registro do CSLicenca (`token_invalido` quando a CSAPI não tem certeza), cópia do `.key` anterior em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\licencas_anteriores` e como voltar uma cópia, e quando o `.key` é lido (ao abrir o aplicativo de IA e na virada do dia).

---

## 26.12.21 rev. 2 — 21/12/2026

### Incluído
- Atualização automática do `.key`: antes de regravar, uma cópia do conteúdo anterior vai para `%LOCALAPPDATA%\CEOSoftware\mcp-sql\licencas_anteriores` (as 10 últimas de cada arquivo). Sem a cópia, o `.key` não é regravado.
- Um token devolvido pela CSAPI que já está em outro `.key` da pasta não é gravado (é de outra licença).

### Corrigido
- O `.key` podia ser regravado com a licença de outro registro que tem um CNPJ em comum. A causa estava na CSAPI (commit `c441f3b`), que agora troca o token anterior só pelo do registro que o substituiu (`migration_csagente_v4.sql` e commit `dd7a803` do CSLicenca).

### Documentação
- `docs/INTERNO_licenca.md`: troca do token pelo registro certo e cópia do `.key` anterior.

---

## 26.12.21 rev. 1 — 21/12/2026

### Modificado
- Início do servidor sem esperar o banco: o servidor responde ao `initialize` e ao `tools/list` logo ao abrir o aplicativo de IA. As colunas das views principais e as áreas do ERP são lidas em segundo plano; o `initialize` espera no máximo 3 segundos por elas. Com o banco lento ou fora do ar, as instruções saem sem essas duas listas e o log registra `colunas_instrucoes`.
- Permissões do ERP lidas uma vez só quando o início do servidor e uma ferramenta coincidem.
- Permissões, limites, licença e auditoria continuam iguais.

### Documentação
- README atualizado.

---

## 26.12.18 rev. 7 — 18/12/2026

### Incluído
- Instalação: a licença de cada empresa escolhida é conferida na CSAPI **antes** de gravar o perfil (antes da senha do `csagente_leitura`). Empresa fora da licença (CNPJ não licenciado, usuário fora da licença, licença vencida ou empresa sem CNPJ no ERP) aparece em "A licença NÃO vale para", com o motivo, e fica de fora; o instalador pede a escolha entre as outras. Se nenhuma sobrar, a configuração do perfil não termina. Sem o `.key` ou sem resposta da CSAPI, só avisa e continua.
- Instalação complementar (`instalar.ps1 -SomenteConfigurar -Perfil <nome>`): na escolha das empresas, Enter mantém as empresas atuais do perfil; para incluir uma empresa liberada, digitam-se as atuais e a nova (ex.: `1,3,4`).
- Dicionário de áreas: lista opcional `nao_decidem`, para consultas que ficam na área mas não decidem a liberação.

### Modificado
- Permissões do ERP: as áreas foram divididas, uma para cada consulta do menu (32 áreas). Comercial: notas de saída, pedidos de venda, orçamentos e propostas, vendas (faturamento e análises). Compras: notas de entrada, compras. Estoque: saldo, movimento, lotes e séries, inventário. Cadastros: transportadores separados de motoristas e ajudantes. Bloquear uma consulta (ex.: notas de saída) fecha só as views dela; a `cnsvendasrefperiodo` segue a área de vendas.
- Não decidem a área: a `mnuCnsNotasFiscais` (notas de vários tipos), as consultas secundárias de notas (`mnuCNSNotaSaida...`, `mnuCNSNotaEntrada...`), a `mnuCnsMediaVendas` (vendas seguem também os relatórios de venda) e a `mnuCnsFornecedores` (clientes e fornecedores continuam numa área, porque ficam na mesma tabela).
- Usuário sem **nenhuma** rotina de uma área (ex.: pedidos de venda, que só existem no CSLogis e no CSPedido) não tem a área aplicada: ele não usa o sistema dela. Usuário sem nenhuma rotina no menu fica com todas as áreas bloqueadas.
- Recusa por permissão e instruções da IA: em vez de dizer que a liberação é feita no ERP, a IA orienta o usuário a pedir a liberação ao seu supervisor.

### Corrigido
- Bloquear a consulta de notas de saída não tinha efeito: a área "Vendas" juntava notas de saída, pedidos, orçamentos e vendas e continuava liberada pelas outras consultas.

### Documentação
- Guia HTML: Passo 5 (conferência da licença na escolha da empresa), caixa "Várias empresas", subseção "Incluir uma empresa num perfil" e seção "Permissões do ERP" (áreas divididas, consultas que não decidem, área sem rotina para o usuário, pedido ao supervisor).
- README: reconfiguração de perfil e camada 4a. `docs/DICIONARIO_AREAS.md` gerado de novo.

---

## 26.12.18 rev. 6 — 18/12/2026

### Modificado
- Permissões do menu do ERP: cada área passa a seguir a sua **rotina de consulta** (`mnuCns*`, ex.: `mnuCnsContasReceber`). Uma consulta bloqueada em **qualquer sistema** em que o usuário a tem (WinConte, CSCOMERCIAL, CSFinanc...) bloqueia a área para a IA, mesmo com as outras rotinas da área liberadas. Antes, qualquer rotina liberada em qualquer sistema liberava a área, e bloquear só a consulta não tinha efeito.
- Áreas com várias consultas (vendas, compras, clientes, estoque, produtos) ficam liberadas se pelo menos uma das consultas estiver liberada em todos os sistemas do usuário.
- Se o usuário não tem a rotina de consulta da área em nenhum sistema, ou a área não tem consulta (cobrança, fiscal, comissões...), vale a regra anterior: qualquer rotina da área liberada em qualquer sistema.
- A leitura da `MenuEstrutura` traz, por rotina, se ela está liberada em algum sistema e em todos (`MAX`/`MIN` de `LiberadoSN`).

### Documentação
- Guia HTML (seção "Permissões do ERP" e "Se algo der errado") e README (camada 4a) com a regra nova e como liberar: a consulta da área em todos os sistemas em que ela aparece para o usuário.
- `docs/DICIONARIO_AREAS.md` gerado de novo, com as rotinas de consulta de cada área.

---

## 26.12.18 rev. 5 — 18/12/2026

**Incluído**
- Permissões do menu do ERP: a IA só consulta as áreas que o usuário do ERP do perfil acessa no menu (`MenuEstrutura`). Uma área fica bloqueada quando nenhuma rotina dela está liberada para o usuário, em qualquer sistema. Botões de tela, painéis e relatórios que juntam duas áreas não liberam área nenhuma.
- Dicionário `mcpsql/areas_erp.json` com 24 áreas em grupos (Financeiro, Comercial, Compras, Estoque, Fiscal, Contabilidade, Pessoal e as subáreas de Cadastros), com as rotinas que liberam cada área e as tabelas e views que ela protege. Tabelas de apoio e públicas (NCM, CNAE, TIPI, IBPT) ficam liberadas.
- Objetos de área bloqueada: recusados no `consultar_sql` e no `exportar_consulta` (também em join, subconsulta e CTE), omitidos do `listar_tabelas` (com o aviso das áreas omitidas) e do `descrever_tabela`, e citados nas instruções para a IA explicar ao usuário.
- Permissões lidas do banco a cada 10 minutos (liberação no ERP vale sem reabrir o aplicativo). Banco sem `MenuEstrutura`: nada bloqueado. Erro ao ler: vale a última leitura; sem nenhuma leitura, todas as áreas ficam bloqueadas.
- Linha "Permissões ERP" no `configurar.py --mostrar`, no `--testar` e no fim da instalação; campo `permissoes_erp` na `situacao_licenca`; eventos `permissoes` na auditoria.
- `ferramentas/gerar_dicionario_areas.py` (uso interno, fora do pacote): confere o dicionário contra um banco e gera `docs/DICIONARIO_AREAS.md`.

**Corrigido**
- Filtro de empresa: a tabela filtrada deixou de virar `(SELECT * FROM tabela WHERE CodEmpresa = ...)`. O `*` fazia o SQL Server recusar toda consulta às views com colunas sensíveis negadas à conta de leitura (ex.: `CnsaReceber`, "permission was denied on the column"). O filtro agora entra no `WHERE` (tabela do `FROM`) ou no `ON` do próprio join, qualificado pelo alias, com a condição original entre parênteses. `RIGHT`/`FULL JOIN`, `PIVOT` e join aninhado continuam com a subconsulta filtrada.

**Documentação**
- Guia HTML: seção "Permissões do ERP" (o que explicar ao usuário, como ver as áreas bloqueadas, aviso de falha), resultado esperado do Passo 6 e tópico em "Se algo der errado".
- README: camada 4a em "Segurança em camadas". Requisitos do cliente: áreas do menu do ERP.

---

## 26.12.18 rev. 4 — 18/12/2026

**Incluído**
- Perfil com várias empresas: quando a pergunta envolve tabela ou view com `CodEmpresa` e não diz quais empresas considerar, as instruções mandam a IA perguntar ao usuário qual ou quais (ou todas) antes de consultar, filtrar por `CodEmpresa` no SQL e manter a escolha na conversa. Cadastros sem `CodEmpresa` não precisam da pergunta.
- Usuário com vários perfis (servidores/bancos distintos): as instruções de cada perfil citam os outros e avisam que o mesmo `CodEmpresa` em bancos diferentes é outra empresa. Sem servidor/banco e empresa na pergunta, a IA pergunta ao usuário; não soma nem junta resultados de perfis diferentes sem ele pedir.
- Com vários perfis, as respostas de `consultar_sql` e `exportar_consulta` trazem o campo `origem` (servidor, banco e empresas).

**Modificado**
- Nova função `configuracao.perfis_configurados()`, usada pelo servidor e pelo `configurar.py`.

**Documentação**
- README ("Várias empresas na mesma base" e "Vários servidores e bancos") e passo a passo (HTML, Passo 5).

## 26.12.18 rev. 3 — 18/12/2026

**Incluído**
- Atualização automática do `.key`: quando a licença é salva de novo no CSLicenca (token novo), a CSAPI aceita o token anterior da mesma licença por até 180 dias, devolve o token atual e o mcp-sql regrava o `.key` da pasta comum com os dados atuais (CNPJs, usuários, validade). A gravação é conferida e desfeita se não bater. Requer a `migration_csagente_v3.sql` do CSLicenca e a CSAPI atualizada.
- `instalar.ps1`: a cada execução, libera aos usuários da máquina a gravação dos `.key` da pasta comum; o `.key` copiado pelo `-Licenca` já sai com essa permissão.

**Modificado**
- CNPJ que não está em nenhum `.key` da máquina agora também é conferido na CSAPI, para entrar pela licença atualizada; sem ela, continua `cnpj_nao_licenciado`.
- Sem permissão de gravar o `.key`, o MCP funciona com a licença atualizada e avisa na `situacao_licenca` para rodar o `instalar.ps1` com quem copiou a licença.

**Documentação**
- Passo a passo (HTML): subseção "Como ver e alterar os limites" (`--mostrar`, `--zerar-limite`, `--limites`, `--limite-minuto`, `--limite-exportacao`); subseção "Atualização automática da licença"; incluir perfil sem `-Licenca`; `token_invalido` atualizado.
- README (seção Licença) e `docs/INTERNO_licenca.md`: salvar de novo não bloqueia mais o cliente; como bloquear e como apagar os tokens antigos.

## 26.12.18 rev. 2 — 18/12/2026

**Documentação**
- Passo a passo (HTML): nova seção "Incluir ou excluir um perfil", com os dois cenários (perfil contratado a mais e perfil que deixou de ser pago): o que muda na licença e no servidor SQL, e os comandos `instalar.ps1 -SomenteConfigurar -Perfil <nome> -Licenca <arquivo>` e `desinstalar.ps1 -Perfil <nome>`.
- Novo `docs/HISTORICO_VERSOES.md` (este arquivo).

## 26.12.18 rev. 1 — 18/12/2026

**Incluído**
- Limite de uso por perfil: até 20.000 linhas por dia na conversa e 30 consultas por minuto, somando todos os aplicativos de IA do usuário. Ao atingir, a IA avisa na conversa e a contagem volta a zero à meia-noite.
- Comandos para liberar o uso sem refazer o login do ERP: `configurar.py --zerar-limite` (vale na hora), `--limites N` e `--limite-minuto N` (0 = sem limite).
- Resultado maior que 500 linhas: o total é contado no banco e a IA explica ao usuário que a lista veio incompleta e oferece a planilha do Excel.
- Nova ferramenta `exportar_consulta`: com a confirmação do usuário, grava o resultado completo numa planilha `.xlsx` em `Documentos\CEOSoftware\Exportacoes`, com a mesma validação e o mesmo mascaramento das consultas. Até 100.000 linhas por arquivo (`--limite-exportacao N`; 0 desliga). As linhas da planilha não passam pela IA.

**Modificado**
- Nova dependência: `xlsxwriter`. O instalador atualiza o `.venv` que já existe quando falta uma dependência, sem recriá-lo.
- `situacao_licenca` e `configurar.py --mostrar` mostram o uso de hoje e os limites.
- `desinstalar.ps1` apaga também a contagem de uso (as planilhas exportadas ficam).

**Documentação**
- Passo a passo (HTML): nova seção "Limites de uso — para explicar ao usuário".
- README e `docs/REQUISITOS_cliente.txt`: limites de uso e privacidade das planilhas.

## 26.12.17 rev. 2 — 17/12/2026

**Incluído**
- Instalador avisa, sem interromper, quando o SQL Server aceita só a autenticação do Windows (modo misto desligado).

**Documentação**
- O passo a passo passa a ser o `Instalacao MCP SQL CEOSoftware.html`, no lugar do `PASSO_A_PASSO.txt`.
- Novo `docs/REQUISITOS_cliente.txt`: o que o cliente precisa para usar (licença, conta de IA, computador, SQL Server). A licença soma usuários e CNPJs, sem multiplicar.

## 26.12.17 rev. 1 — 17/12/2026

**Modificado**
- Senhas digitadas no instalador aparecem como `*`.
- Senha recusada (csagente_login, csagente_leitura ou ERP) pode ser digitada de novo, até 3 vezes. Se a configuração de um perfil falhar, o instalador pergunta se repete só aquele perfil.

**Documentação**
- Novo `docs/MANUAL_celular.txt`: uso do MCP pelo celular com Claude, Codex e Antigravity.

## 26.12.16 rev. 4 — 16/12/2026

**Modificado (segurança)**
- Validação compara os nomes como o SQL Server (acentos, largura das letras, espaços do fim), recusa caracteres especiais e CTE que esconda uma tabela filtrada ou bloqueada.
- Script SQL: `csagente_login` lê só as colunas da validação; `csagente_leitura` recebe `DENY` nas colunas sensíveis de tabelas e views.
- Conexão criptografada por padrão (sem criptografia só com a confirmação de quem configura).

**Documentação**
- `docs/INTERNO_licenca.md`: bloqueio comercial da licença (interno).
- `docs/REMOTO_desktop.txt`, `docs/REMOTO_celular.txt` e `docs/ligar_acesso_remoto.cmd`: acesso remoto pelo celular com o Claude Code.

## 26.12.16 rev. 3 — 16/12/2026

**Modificado**
- O login do ERP mostra o perfil e o banco antes de pedir o usuário (cada perfil pode ter outro usuário).

**Documentação**
- Passo a passo: reabrir o aplicativo de IA depois de corrigir a licença.

## 26.12.16 rev. 2 — 16/12/2026

**Modificado**
- Perfis sempre com nome, mesmo quando é um só (`mcp-sql-ceosoftware-<nome>`).
- Rodar o instalador de novo não altera os perfis existentes: ele pergunta só quantos perfis novos instalar (0 = só atualizar o programa).
- `-SomenteConfigurar` sem `-Perfil` pergunta qual perfil configurar.

## 26.12.16 rev. 1 — 16/12/2026

**Corrigido**
- `EmpresasAutorizado` só com vírgula libera todas as empresas da base (antes era tratado como nenhuma).

## 26.12.15 rev. 4 — 15/12/2026

**Incluído**
- Várias empresas na mesma base: uma, várias (`1,3`) ou todas (`T`). A licença é conferida para o CNPJ de cada uma; se uma falhar, recusa tudo.
- As instruções da IA trazem as colunas das views principais, lidas do banco ao abrir.

**Modificado**
- Números com fração saem com até 4 casas decimais.

**Documentação**
- Passo a passo: conferir o modo de autenticação do SQL Server e diagnosticar o "Login failed" com `xp_readerrorlog`.

## 26.12.15 rev. 2 — 15/12/2026

**Incluído**
- Perfis: vários servidores e bancos na mesma máquina, cada um registrado nos aplicativos com o nome próprio. `desinstalar.ps1 -Perfil` remove só um.

## 26.12.14 rev. 6 — 14/12/2026

**Corrigido**
- `-Licenca` aceita o caminho com aspas e espaços que sobram ao copiar o comando.

**Documentação**
- Pasta padrão do zip e da licença: `C:\CEOSoftware`.
- Passo a passo: Passo 0 com o script das contas no SQL Server.

## 26.12.14 rev. 5 — 14/12/2026

**Modificado (menos tokens)**
- Instruções com o conhecimento do ERP (views `cns` preferidas).
- `listar_tabelas` agrupado e resumido; `descrever_tabela` compacto, até 5 tabelas por chamada.
- `consultar_sql` com JSON compacto e dica de nomes parecidos quando a coluna ou a tabela não existe.
- Limite de resposta de 20.000 caracteres.

## 26.12.14 rev. 4 — 14/12/2026

**Incluído**
- Licença: o MCP só funciona com licença do CSAgente válida, validada na CSAPI ao abrir o aplicativo e a cada dia. Ferramenta `situacao_licenca`.
- `instalar.ps1 -Licenca` copia o `.key` com as permissões certas.

**Documentação**
- `PASSO_A_PASSO.txt` e README com o passo a passo da instalação e o pacote de entrega.

## 26.12.14 rev. 3 — 14/12/2026

**Corrigido**
- Permissões da pasta comum sem herança (os logs de um usuário não ficam abertos aos outros).
- Instalador e desinstalador acham o Claude Code da extensão do VS Code.

## 26.12.14 rev. 2 — 14/12/2026

**Incluído**
- Pasta comum `C:\CEOSoftware\mcp-ceosoftware`: logs de acesso por usuário e histórico de instalações.

## 26.12.14 rev. 1 — 14/12/2026

**Incluído**
- Compatibilidade com OpenAI Codex e Google Antigravity; a auditoria registra o aplicativo de cada chamada.

## 26.12.11 rev. 3 — 11/12/2026

**Incluído**
- Instalação do zero e sem administrador (servidor de terminais), com Python instalado só para o usuário e opção sem internet.

## 26.12.11 rev. 2 — 11/12/2026

**Modificado**
- Servidor renomeado para `mcp-sql-ceosoftware`.

## 26.12.11 rev. 1 — 11/12/2026

**Incluído**
- Primeira versão: MCP somente leitura para Claude Code e Claude Desktop, com as barreiras do CSAgente (validação do SQL, filtro por empresa, mascaramento, conta só de leitura conferida, configuração selada e auditoria).
- Versionamento (`version.py` e `update_version.py`).
