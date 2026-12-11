/* =====================================================================
   CSAgente — logins dedicados no SQL Server
   ---------------------------------------------------------------------
   Cria duas contas, cada uma só com o mínimo necessário:

   csagente_login    usada SOMENTE na tela de login:
                     EXECUTE em dbo.csspValidaSenha + leitura de dbo.Usuarios
                     e dbo.Empresas. Não lê mais nada.

   csagente_leitura  usada pela IA para consultar:
                     leitura (db_datareader) de todas as tabelas, MENOS
                     dbo.Usuarios. Não grava, não altera e não executa
                     procedures: o próprio banco recusa.

   Idioma padrão das duas contas: us_english (English). Necessário para o
   sistema abrir a conexão; também faz datas no formato 'AAAA-MM-DD'
   serem lidas sempre como ano-mês-dia. Rodar o script de novo corrige o
   idioma das contas que já existem.

   Usuários órfãos (login excluído e criado de novo, ou base restaurada de
   outro servidor) são religados ao login automaticamente.

   Como usar:
     1. Troque as duas senhas abaixo (fortes e diferentes entre si).
     2. Execute como sysadmin em CADA servidor SQL usado pelo CSAgente.
        O script aplica as permissões em todas as bases do servidor que
        possuem dbo.csspValidaSenha (bases do ERP) e pode ser executado de
        novo sempre que surgir uma base nova.
     3. CSAgente: preencha no .env do servidor:
          MSSQL_AUTH=sql
          MSSQL_USERNAME=csagente_login
          MSSQL_PASSWORD=trocar
          MSSQL_LEITURA_USERNAME=csagente_leitura
          MSSQL_LEITURA_PASSWORD=trocar
        mcp-sql (Claude Code nas máquinas): as duas senhas são pedidas pelo
        instalar.ps1 / configurar.py. A de csagente_login só valida o login
        do ERP e NÃO é gravada; a de csagente_leitura fica cifrada (DPAPI)
        na máquina. O servidor MCP confere as permissões de csagente_leitura
        e se recusa a trabalhar se a conta puder gravar ou ler Usuarios.
   ===================================================================== */

USE master;
SET NOCOUNT ON;

DECLARE @SenhaLogin   nvarchar(128) = N'TROQUE-AQUI';
DECLARE @SenhaLeitura nvarchar(128) = N'TROQUE-AQUI';

IF @SenhaLogin IN (N'', N'trocar') OR @SenhaLeitura IN (N'', N'trocar')
   OR @SenhaLogin LIKE N'TROQUE-%' OR @SenhaLeitura LIKE N'TROQUE-%'
   OR @SenhaLogin LIKE N'Trocar%' OR @SenhaLeitura LIKE N'Trocar%'
   OR @SenhaLogin = @SenhaLeitura
BEGIN
    RAISERROR(N'Defina as senhas no início do script antes de executar.', 16, 1);
    RETURN;
END;

DECLARE @sql nvarchar(max);

-- ---------------------------------------------------------------- logins do servidor
IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'csagente_login')
BEGIN
    SET @sql = N'CREATE LOGIN csagente_login WITH PASSWORD = ' + QUOTENAME(@SenhaLogin, '''')
             + N', CHECK_POLICY = ON, DEFAULT_DATABASE = master, DEFAULT_LANGUAGE = us_english;';
    EXEC (@sql);
    PRINT N'Login csagente_login criado.';
END
ELSE
BEGIN
    SET @sql = N'ALTER LOGIN csagente_login WITH PASSWORD = ' + QUOTENAME(@SenhaLogin, '''')
             + N', DEFAULT_LANGUAGE = us_english;';
    EXEC (@sql);
    PRINT N'Login csagente_login já existia: senha e idioma (us_english) atualizados.';
END;

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'csagente_leitura')
BEGIN
    SET @sql = N'CREATE LOGIN csagente_leitura WITH PASSWORD = ' + QUOTENAME(@SenhaLeitura, '''')
             + N', CHECK_POLICY = ON, DEFAULT_DATABASE = master, DEFAULT_LANGUAGE = us_english;';
    EXEC (@sql);
    PRINT N'Login csagente_leitura criado.';
END
ELSE
BEGIN
    SET @sql = N'ALTER LOGIN csagente_leitura WITH PASSWORD = ' + QUOTENAME(@SenhaLeitura, '''')
             + N', DEFAULT_LANGUAGE = us_english;';
    EXEC (@sql);
    PRINT N'Login csagente_leitura já existia: senha e idioma (us_english) atualizados.';
END;

-- ---------------------------------------------------------------- permissões por base do ERP
DECLARE @db sysname;
DECLARE bases CURSOR LOCAL FAST_FORWARD FOR
    SELECT name FROM sys.databases
    WHERE database_id > 4 AND state_desc = N'ONLINE' AND is_read_only = 0
    ORDER BY name;

OPEN bases;
FETCH NEXT FROM bases INTO @db;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = N'USE ' + QUOTENAME(@db) + N';
IF OBJECT_ID(N''dbo.csspValidaSenha'', N''P'') IS NOT NULL
BEGIN
    -- conta do login: só a procedure e as tabelas lidas na validação
    IF USER_ID(N''csagente_login'') IS NULL CREATE USER csagente_login FOR LOGIN csagente_login;
    -- usuário órfão (login recriado ou base restaurada de outro servidor): religa ao login
    ELSE IF NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                        WHERE dp.name = N''csagente_login'' AND sp.name = N''csagente_login'')
        ALTER USER csagente_login WITH LOGIN = csagente_login;
    GRANT EXECUTE ON dbo.csspValidaSenha TO csagente_login;
    IF OBJECT_ID(N''dbo.Usuarios'', N''U'') IS NOT NULL GRANT SELECT ON dbo.Usuarios TO csagente_login;
    IF OBJECT_ID(N''dbo.Empresas'', N''U'') IS NOT NULL GRANT SELECT ON dbo.Empresas TO csagente_login;

    -- conta da IA: leitura geral, sem a tabela de usuários
    IF USER_ID(N''csagente_leitura'') IS NULL CREATE USER csagente_leitura FOR LOGIN csagente_leitura;
    ELSE IF NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                        WHERE dp.name = N''csagente_leitura'' AND sp.name = N''csagente_leitura'')
        ALTER USER csagente_leitura WITH LOGIN = csagente_leitura;
    ALTER ROLE db_datareader ADD MEMBER csagente_leitura;
    IF OBJECT_ID(N''dbo.Usuarios'', N''U'') IS NOT NULL DENY SELECT ON dbo.Usuarios TO csagente_leitura;

    PRINT N''OK: '' + DB_NAME();
END;';
    BEGIN TRY
        EXEC (@sql);
    END TRY
    BEGIN CATCH
        PRINT N'ERRO em ' + @db + N': ' + ERROR_MESSAGE();
    END CATCH;
    FETCH NEXT FROM bases INTO @db;
END;
CLOSE bases;
DEALLOCATE bases;

PRINT N'Concluído.';

/* ---------------------------------------------------------------------
   Conferência (rode numa base do ERP):

   EXECUTE AS LOGIN = 'csagente_leitura';
     SELECT TOP 1 * FROM dbo.Usuarios;      -- deve falhar (permissão negada)
     UPDATE dbo.Empresas SET NomeEmpresa = NomeEmpresa WHERE 1 = 0;  -- deve falhar
   REVERT;

   Usuário órfão: o usuário existe na base mas não aparece no "Mapeamento
   de Usuário" do login, e o login recebe "não é possível abrir o banco de
   dados" (4060). Para conferir (login vazio = órfão; este script corrige):

   SELECT dp.name AS usuario, sp.name AS login
   FROM sys.database_principals dp
   LEFT JOIN sys.server_principals sp ON sp.sid = dp.sid
   WHERE dp.name LIKE N'csagente%';

   Se o login no CSAgente falhar com "permissão negada" dentro da
   csspValidaSenha, a procedure acessa outro objeto por SQL dinâmico:
   conceda SELECT nesse objeto ao csagente_login.
   --------------------------------------------------------------------- */
