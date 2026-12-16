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
- **Gerar de novo no CSLicenca** (para incluir CNPJ ou usuário, por exemplo) troca o token: o `.key` antigo do cliente passa a ser recusado (`token_invalido`) na verificação seguinte. Copie o `.key` novo no cliente no mesmo dia, com `.\instalar.ps1 -SomenteConfigurar -Licenca "<arquivo .key>"`.
