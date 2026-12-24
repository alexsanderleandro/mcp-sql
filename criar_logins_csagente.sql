/* =====================================================================
   CSAgente — logins dedicados no SQL Server
   ---------------------------------------------------------------------
   Cria duas contas, cada uma só com o mínimo necessário:

   csagente_login    usada SOMENTE na tela de login:
                     EXECUTE em dbo.csspValidaSenha + leitura só das colunas
                     de dbo.Usuarios, dbo.UsuariosConfiguracaoVariavel e
                     dbo.Empresas usadas na validação (sem as senhas). Não lê
                     mais nada.

   csagente_leitura  usada pela IA para consultar:
                     leitura (db_datareader) de todas as tabelas, MENOS
                     dbo.Usuarios e as colunas sensíveis (senhas, CPF,
                     e-mail, telefone...), negadas por coluna em todas as
                     tabelas e views. Não grava, não altera e não executa
                     procedures (só a dbo.mcpUsuarioAcesso, criada aqui, que
                     devolve se um usuário do ERP está ativo e é gerente ou
                     usuário do MCP): o próprio banco recusa.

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
    -- conta do login: só a procedure e as colunas lidas na validação (dbo.Usuarios guarda as senhas do ERP
    -- e dbo.Empresas a senha do e-mail: a conta não lê essas colunas)
    IF USER_ID(N''csagente_login'') IS NULL CREATE USER csagente_login FOR LOGIN csagente_login;
    -- usuário órfão (login recriado ou base restaurada de outro servidor): religa ao login
    ELSE IF NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                        WHERE dp.name = N''csagente_login'' AND sp.name = N''csagente_login'')
        ALTER USER csagente_login WITH LOGIN = csagente_login;
    GRANT EXECUTE ON dbo.csspValidaSenha TO csagente_login;
    IF OBJECT_ID(N''dbo.Usuarios'', N''U'') IS NOT NULL REVOKE SELECT ON dbo.Usuarios TO csagente_login;
    IF OBJECT_ID(N''dbo.Empresas'', N''U'') IS NOT NULL REVOKE SELECT ON dbo.Empresas TO csagente_login;
    IF OBJECT_ID(N''dbo.UsuariosConfiguracaoVariavel'', N''U'') IS NOT NULL
        REVOKE SELECT ON dbo.UsuariosConfiguracaoVariavel TO csagente_login;
    DECLARE @g nvarchar(max) = N'''';
    SELECT @g = @g + N''GRANT SELECT ON dbo.'' + QUOTENAME(t.name) + N''('' + QUOTENAME(c.name) + N'') TO csagente_login;''
    FROM sys.columns c JOIN sys.tables t ON t.object_id = c.object_id
    WHERE t.schema_id = SCHEMA_ID(N''dbo'') AND (
          (t.name = N''Usuarios'' AND c.name IN (N''CodUsuario'', N''NomeUsuario'', N''InativosN'', N''PDVGerenteSN'',
                                                 N''NivelUsuario'', N''EmpresasAutorizado''))
       -- variável UsrMCPCEOSoftware (usuário do MCP) da configuração do usuário
       OR (t.name = N''UsuariosConfiguracaoVariavel'' AND c.name IN (N''CodUsuario'', N''NomeVariavel'', N''Conteudo''))
       OR (t.name = N''Empresas'' AND c.name IN (N''CodEmpresa'', N''NomeEmpresa'', N''InativosN'')));
    EXEC (@g);

    -- conta da IA: leitura geral, sem a tabela de usuários
    IF USER_ID(N''csagente_leitura'') IS NULL CREATE USER csagente_leitura FOR LOGIN csagente_leitura;
    ELSE IF NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                        WHERE dp.name = N''csagente_leitura'' AND sp.name = N''csagente_leitura'')
        ALTER USER csagente_leitura WITH LOGIN = csagente_leitura;
    ALTER ROLE db_datareader ADD MEMBER csagente_leitura;
    IF OBJECT_ID(N''dbo.Usuarios'', N''U'') IS NOT NULL DENY SELECT ON dbo.Usuarios TO csagente_leitura;

    -- procedure que o MCP usa na primeira pergunta do dia: o usuário do ERP continua ativo e gerente ou usuário
    -- do MCP (variável UsrMCPCEOSoftware com Conteudo 1 na UsuariosConfiguracaoVariavel)? Prefixo mcp, e não
    -- cssp: a atualização do ERP apaga as procedures cssp.
    -- Roda como dono (dbo) e devolve só esses dados de um código: a csagente_leitura continua sem ler a Usuarios.
    IF OBJECT_ID(N''dbo.Usuarios'', N''U'') IS NOT NULL
    BEGIN
        IF OBJECT_ID(N''dbo.mcpUsuarioAcesso'', N''P'') IS NOT NULL DROP PROCEDURE dbo.mcpUsuarioAcesso;
        EXEC (N''CREATE PROCEDURE dbo.mcpUsuarioAcesso @CodUsuario int
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    -- Inativo, Gerente e UsuarioMCP do usuário; UsuarioMCP vem NULL se a base não tiver a UsuariosConfiguracaoVariavel
    IF OBJECT_ID(N''''dbo.UsuariosConfiguracaoVariavel'''', N''''U'''') IS NULL
        SELECT CAST(ISNULL(InativosN, 1) AS int) AS Inativo, CAST(ISNULL(PDVGerenteSN, 0) AS int) AS Gerente,
               CAST(NULL AS int) AS UsuarioMCP
        FROM dbo.Usuarios WITH (NOLOCK) WHERE CodUsuario = @CodUsuario;
    ELSE
        EXEC sp_executesql N''''SELECT CAST(ISNULL(u.InativosN, 1) AS int) AS Inativo,
            CAST(ISNULL(u.PDVGerenteSN, 0) AS int) AS Gerente,
            CASE WHEN EXISTS (SELECT 1 FROM dbo.UsuariosConfiguracaoVariavel v WITH (NOLOCK)
                              WHERE v.CodUsuario = u.CodUsuario AND v.NomeVariavel = @nome
                                AND LTRIM(RTRIM(v.Conteudo)) = @valor) THEN 1 ELSE 0 END AS UsuarioMCP
            FROM dbo.Usuarios u WITH (NOLOCK) WHERE u.CodUsuario = @c'''',
            N''''@c int, @nome nvarchar(100), @valor nvarchar(10)'''', @c = @CodUsuario,
            @nome = N''''UsrMCPCEOSoftware'''', @valor = N''''1'''';
END'');
        GRANT EXECUTE ON dbo.mcpUsuarioAcesso TO csagente_leitura;
    END;

    -- e sem as colunas sensíveis (senhas, CPF, e-mail, telefone...) de todas as tabelas e views: a barreira fica
    -- no próprio banco, mesmo que a consulta escreva o nome da coluna de outro jeito.
    -- Mesma lista de COLUNAS_SENSIVEIS_PADRAO (sql_guard.py), em formato LIKE.
    DECLARE @d nvarchar(max) = N'''', @n int = 0;
    SELECT @d = @d + N''DENY SELECT ON '' + QUOTENAME(s.name) + N''.'' + QUOTENAME(o.name) + N''('' + QUOTENAME(c.name)
                   + N'') TO csagente_leitura;'', @n = @n + 1
    FROM sys.columns c JOIN sys.objects o ON o.object_id = c.object_id JOIN sys.schemas s ON s.schema_id = o.schema_id
    WHERE o.type IN (N''U'', N''V'') AND o.is_ms_shipped = 0
      AND EXISTS (SELECT 1 FROM (VALUES -- colunas sensíveis
            (N''%cpf%''), (N''rg''), (N''%[_]rg''), (N''%email%''), (N''%e[_]mail%''), (N''%senha%''), (N''%fone%''),
            (N''%celular%''), (N''%whatsapp%''), (N''%password%''), (N''%token%''), (N''%secret''), (N''%secretkey%''),
            (N''%secret[_]key%''), (N''%chave[_]api%''),
            (N''numerocartao''), (N''%numcartao%''), (N''%cartaonumero%''), (N''cvv''), (N''%autorizacaoapi%''),
            (N''%nascimento%''), (N''%nomemae''), (N''%nomepai''), (N''%rendamensal%''), (N''%salario%'')
          ) p(padrao) WHERE LOWER(c.name) LIKE p.padrao);
    EXEC (@d);

    PRINT N''OK: '' + DB_NAME() + N'' ('' + CAST(@n AS nvarchar(10)) + N'' colunas sensíveis protegidas)'';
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
     SELECT TOP 1 SenhaSMTP FROM dbo.Empresas;  -- deve falhar (coluna sensível)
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
