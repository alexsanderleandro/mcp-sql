# Plano: atualização automática do MCP SQL (pausado)

Situação: análise de viabilidade feita em 21/12/2026 (versão 26.12.21 rev. 10). O plano está guardado
para retomar depois. **Nada foi implementado.**

## Pedido original

1. Subir pela API a versão que deve ser disponibilizada aos clientes.
2. Na primeira execução do dia, verificar no Neon se há versão nova. Havendo, avisar o usuário e perguntar
   se deseja atualizar.
3. Se ele aceitar:
   - baixar o pacote e descompactar em `C:\CEOSoftware`, substituindo o conteúdo de `C:\CEOSoftware\mcp-sql`;
   - instalar só a atualização, sem mexer nos perfis (opção 0 do instalador);
   - se necessário, fechar o aplicativo e reabri-lo automaticamente no final.

## Conclusão: é implementável, com três ajustes

1. **A pergunta passa pela IA.** O MCP não abre uma pergunta no chat sozinho: ele só fala quando a IA
   chama uma ferramenta.
   - O aviso vai na primeira resposta de ferramenta do dia, com a instrução para a IA perguntar ao usuário.
   - Se ele aceitar, a IA chama a ferramenta nova `atualizar_programa`. Isso funciona no Claude, no Codex
     e no Antigravity.
   - O Claude Desktop ainda pede autorização para rodar a ferramenta, o que é uma segunda confirmação.
2. **O MCP não se atualiza sozinho.** Ele roda de dentro do `.venv`, um processo por perfil, e o Windows
   trava esses arquivos. Por isso um atualizador separado fecha os aplicativos antes de trocar os arquivos.
3. **O Claude Code não é reaberto.** O Claude Desktop, o Codex e o Antigravity são reabertos
   automaticamente. Quem usa o Claude Code recebe a orientação de reconectar com `/mcp` ou abrir uma
   sessão nova.

## Fluxo previsto

1. **Publicação.** No CSLicenca, aba "Atualizações", escolho o zip gerado pelo `git archive`. O CSLicenca:
   - assina o pacote com a chave privada do escritório;
   - mostra as notas da versão;
   - grava no Neon (o zip tem cerca de 160 KB).
2. **Aviso.** A verificação diária da licença (`ControleLicenca` em `mcpsql/licenca.py`) passa a mandar
   `programa_versao`, a versão instalada, lida do `version.py`. Se houver versão maior, a CSAPI responde
   `atualizacao_disponivel` com versão, notas, tamanho, hash e se é obrigatória, mas sem o zip. Não há
   chamada extra: é a mesma da licença e das perguntas prontas.
3. **Pergunta.** O aviso pendente sai na resposta da próxima ferramenta, uma vez por dia por usuário do
   Windows, no mesmo mecanismo do aviso das perguntas (`perguntas_aviso.json`).
   - Se o usuário recusar, a pergunta volta no dia seguinte.
   - Sem permissão de escrita em `C:\CEOSoftware\mcp-sql`, a IA não oferece a atualização: só avisa que
     há versão nova e orienta a pedir ao responsável pela instalação.
4. **Download.** `atualizar_programa`:
   - baixa o zip por um endpoint novo da CSAPI, que exige licença válida;
   - confere o hash SHA-256 e a assinatura Ed25519 com a chave pública embutida no mcp-sql;
   - grava o zip em `%LOCALAPPDATA%\CEOSoftware\mcp-sql\atualizacao\`.
5. **Disparo.** A ferramenta dispara o atualizador destacado, rodando fora do `.venv` (Python base ou
   PowerShell, a partir de uma cópia em pasta temporária). Em seguida responde à IA: "o aplicativo vai
   fechar e reabrir em instantes".
6. **Atualizador.**
   1. Espera alguns segundos, para a resposta aparecer na tela.
   2. Confere se outro usuário do Windows está usando o MCP (veja abaixo). Se estiver, adia e avisa.
   3. Fecha, só na sessão atual, o Claude Desktop (mesma regra de `Stop-ClaudeDesktop` do `instalar.ps1`),
      o Codex e o Antigravity, guardando o caminho de cada executável. Depois encerra os
      `servidor_sql.py` desta sessão, inclusive os do Claude Code.
   4. Guarda uma cópia da versão atual (sem o `.venv`) em
      `%LOCALAPPDATA%\CEOSoftware\mcp-sql\versoes_anteriores`.
   5. Descompacta o zip sobre `C:\CEOSoftware\mcp-sql`, sem tocar no `.venv` nem nos `.key`.
   6. Roda `instalar.ps1 -SomenteAtualizar`: a opção 0 sem nenhum `Read-Host`. Ele instala as
      dependências se o `requirements.txt` mudou, registra de novo nos aplicativos, mantém os perfis e
      não fecha o Claude Desktop (o atualizador já fechou).
   7. Testa se o servidor novo sobe, com um teste rápido de importação e versão. Se falhar, restaura a
      cópia.
   8. Reabre os aplicativos que estavam abertos e mostra "MCP SQL atualizado para a versão X"
      (MessageBox ou notificação).
   9. Registra o resultado no log de auditoria e no histórico de instalações.

## Cuidados

- **Segurança (ponto mais sensível).** A atualização automática instala código novo, com acesso às
  credenciais do SQL, em todos os clientes. Se a CSAPI ou o Neon forem invadidos, alguém poderia
  distribuir um pacote falso. Proteção:
  - cada pacote é assinado com Ed25519;
  - a chave privada fica só na máquina do CSLicenca, com backup guardado pelo dono;
  - a chave pública fica no código do mcp-sql;
  - pacote sem assinatura válida é recusado.

  A biblioteca `cryptography` já está no `.venv` (vem pelo `pyjwt` do `mcp`), mas deve entrar
  explicitamente no `requirements.txt`.
- **Servidor de terminais.** A pasta `mcp-sql` é compartilhada entre os usuários.
  - Cada `servidor_sql.py` aberto mantém um arquivo de trava exclusivo (ex.: `.em_uso\<pid>.lock`).
  - O atualizador tenta apagar as travas. Se não conseguir, outro usuário está usando e a atualização
    fica pendente, com o aviso "peça ao responsável".
  - Isso funciona sem administrador. Um usuário comum não vê a linha de comando dos processos de outras
    sessões, por isso a trava em vez da lista de processos.
  - O atualizador nunca fecha aplicativos de outra sessão do Windows.
- **Permissão de escrita.** Testar antes de oferecer, gravando um arquivo temporário na pasta.
- **Dependências.** `pip` só funciona com todos os processos do MCP fechados. O atualizador já fecha
  antes de instalar.
- **Ordem das versões.** Comparar como (data AA.MM.DD, rev), nunca como texto: "rev. 10" vem depois de
  "rev. 9".
- **Conversa em andamento.** Fechar o aplicativo interrompe a resposta. Por isso a espera de alguns
  segundos e a mensagem avisando antes.

## Trabalho por projeto

| Onde | O que |
|---|---|
| Neon | `migration_csagente_v6.sql`: tabela `csagente_versoes` (versao texto, ordem, zip bytea, sha256, assinatura, notas, obrigatoria, publicado_em, publicado_por) |
| CSLicenca | aba "Atualizações": gerar o par de chaves (uma vez), escolher o zip, assinar, digitar as notas, publicar; mostrar a versão publicada |
| CSAPI | `validar-licenca` recebe `programa_versao` e responde `atualizacao_disponivel` (só depois de validar a licença; falha ao ler a tabela não afeta a licença); endpoint novo `/csagente/baixar-atualizacao` (exige licença válida); atualizar `docs/WORKSPACE_CSAPI_CSAGENTE.md` |
| mcp-sql | ferramenta `atualizar_programa`; aviso diário; atualizador; travas por processo; `-SomenteAtualizar` no `instalar.ps1`; verificação da assinatura; testes; guia HTML; README; `HISTORICO_VERSOES.md`; `INTERNO_licenca.md` |

## Decisões pendentes (perguntar ao retomar)

1. **Assinar os pacotes?** Recomendado: sim. A chave privada fica só no CSLicenca.
2. **Atualização obrigatória?** Poder marcar uma versão como obrigatória, por exemplo para uma correção
   de segurança, em que o MCP só volta a funcionar depois de atualizar. Recomendado: ter a opção e usar
   raramente.
3. **Notas da versão** no aviso: resumo digitado na publicação, tirado do `HISTORICO_VERSOES.md`.
4. **Escopo:** atualizar o programa e também o guia HTML que vai no zip. Recomendado: os dois.

## Ordem de execução sugerida

1. mcp-sql: verificação da assinatura, `atualizar_programa`, atualizador, `-SomenteAtualizar`, travas, com
   testes.
2. Migration v6 (o usuário executa no Neon).
3. CSAPI (commit e deploy no Render). É compatível com o mcp-sql antigo, porque o campo é opcional.
4. Aba do CSLicenca e geração das chaves.
5. Teste real:
   - publicar uma versão de teste;
   - conferir o aviso, a pergunta, o fechamento e a reabertura do Claude Desktop e do Codex;
   - conferir a restauração da cópia quando o teste do servidor falha;
   - conferir o adiamento com outro usuário usando a pasta;
   - conferir a recusa de um pacote com assinatura inválida.
