/* ---------------------------------------------------------------------
   MCP SQL e CSAgente - reaplicar as permissões depois da atualização do ERP

   Para quem:
     - a DLL de atualização do ERP: em TODA atualização, em CADA base,
       depois de recriar as procedures, views e tabelas e antes de liberar o
       uso do sistema, com o mesmo usuário da atualização (precisa poder
       conceder permissões: sa ou db_owner);
     - o analista, à mão no SSMS, como sysadmin, em cada base do ERP, quando
       o instalador do MCP disser que a conta de login não tem permissão
       (manual de instalação, Passo 0, "Depois de cada atualização do ERP").

   Por quê: quando a atualização exclui e cria de novo um objeto
   (DROP + CREATE), o SQL Server apaga as permissões dele. Sem isto:
     - csspValidaSenha recriada -> o instalador do MCP e o CSAgente não
       validam a senha do ERP ("The EXECUTE permission was denied on the
       object 'csspValidaSenha'");
     - Usuarios, Empresas ou UsuariosConfiguracaoVariavel recriadas -> a
       conta de login perde as colunas da validação, e a IA pode voltar a
       ler a tabela de usuários (o bloqueio DENY se perde);
     - tabelas e views recriadas -> a IA volta a ler as colunas sensíveis
       (CPF, e-mail, telefone, senhas...), que o banco deixava de entregar.
   ALTER PROCEDURE / CREATE OR ALTER e ALTER TABLE preservam as permissões;
   mesmo assim, rodar este trecho sempre é o mais seguro.

   É seguro rodar em qualquer base e quantas vezes quiser:
     - não faz nada nas bases onde as contas do MCP e do CSAgente não
       existem (usuários csagente_login e csagente_leitura);
     - não pede nem altera senhas e não cria nem altera objetos do ERP: só
       reaplica as permissões e religa os usuários csagente_* ao login, se
       estiverem órfãos (base restaurada de outro servidor);
     - dá as mesmas permissões do criar_logins_csagente.sql (que roda em
       todas as bases do servidor, mas pede as senhas das contas).

   Recomendação para a DLL: envolver em TRY/CATCH e só registrar o erro em
   log, para nunca interromper a atualização do ERP por causa do MCP.
   --------------------------------------------------------------------- */

SET NOCOUNT ON;

-- usuários órfãos (base restaurada de outro servidor ou login recriado): religa ao login do servidor
IF USER_ID(N'csagente_login') IS NOT NULL AND SUSER_ID(N'csagente_login') IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                   WHERE dp.name = N'csagente_login' AND sp.name = N'csagente_login')
    ALTER USER csagente_login WITH LOGIN = csagente_login;
IF USER_ID(N'csagente_leitura') IS NOT NULL AND SUSER_ID(N'csagente_leitura') IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                   WHERE dp.name = N'csagente_leitura' AND sp.name = N'csagente_leitura')
    ALTER USER csagente_leitura WITH LOGIN = csagente_leitura;

-- conta do login: só a procedure e as colunas lidas na validação (dbo.Usuarios guarda as senhas do ERP
-- e dbo.Empresas a senha do e-mail: a conta não lê essas colunas)
IF USER_ID(N'csagente_login') IS NOT NULL AND OBJECT_ID(N'dbo.csspValidaSenha', N'P') IS NOT NULL
BEGIN
    GRANT EXECUTE ON dbo.csspValidaSenha TO csagente_login;
    IF OBJECT_ID(N'dbo.Usuarios', N'U') IS NOT NULL REVOKE SELECT ON dbo.Usuarios TO csagente_login;
    IF OBJECT_ID(N'dbo.Empresas', N'U') IS NOT NULL REVOKE SELECT ON dbo.Empresas TO csagente_login;
    IF OBJECT_ID(N'dbo.UsuariosConfiguracaoVariavel', N'U') IS NOT NULL
        REVOKE SELECT ON dbo.UsuariosConfiguracaoVariavel TO csagente_login;
    DECLARE @g nvarchar(max) = N'';
    SELECT @g = @g + N'GRANT SELECT ON dbo.' + QUOTENAME(t.name) + N'(' + QUOTENAME(c.name) + N') TO csagente_login;'
    FROM sys.columns c JOIN sys.tables t ON t.object_id = c.object_id
    WHERE t.schema_id = SCHEMA_ID(N'dbo') AND (
          (t.name = N'Usuarios' AND c.name IN (N'CodUsuario', N'NomeUsuario', N'InativosN', N'PDVGerenteSN',
                                               N'NivelUsuario', N'EmpresasAutorizado'))
       -- variável UsrMCPCEOSoftware (usuário do MCP) da configuração do usuário
       OR (t.name = N'UsuariosConfiguracaoVariavel' AND c.name IN (N'CodUsuario', N'NomeVariavel', N'Conteudo'))
       OR (t.name = N'Empresas' AND c.name IN (N'CodEmpresa', N'NomeEmpresa', N'InativosN')));
    EXEC (@g);
END;

-- conta da IA: lê pelo db_datareader (isso não se perde), sem a tabela de usuários
IF USER_ID(N'csagente_leitura') IS NOT NULL
BEGIN
    IF OBJECT_ID(N'dbo.Usuarios', N'U') IS NOT NULL DENY SELECT ON dbo.Usuarios TO csagente_leitura;
    -- procedure da conferência diária do usuário do ERP no MCP (criada pelo criar_logins_csagente.sql e pelo
    -- instalador; o prefixo mcp, e não cssp, faz a atualização do ERP não apagá-la)
    IF OBJECT_ID(N'dbo.mcpUsuarioAcesso', N'P') IS NOT NULL
        GRANT EXECUTE ON dbo.mcpUsuarioAcesso TO csagente_leitura;

    -- e sem as colunas sensíveis (senhas, CPF, e-mail, telefone...) de todas as tabelas e views: a barreira fica
    -- no próprio banco. Mesma lista do criar_logins_csagente.sql e de COLUNAS_SENSIVEIS_PADRAO (sql_guard.py).
    DECLARE @d nvarchar(max) = N'', @n int = 0;
    SELECT @d = @d + N'DENY SELECT ON ' + QUOTENAME(s.name) + N'.' + QUOTENAME(o.name) + N'(' + QUOTENAME(c.name)
                   + N') TO csagente_leitura;', @n = @n + 1
    FROM sys.columns c JOIN sys.objects o ON o.object_id = c.object_id JOIN sys.schemas s ON s.schema_id = o.schema_id
    WHERE o.type IN (N'U', N'V') AND o.is_ms_shipped = 0
      AND EXISTS (SELECT 1 FROM (VALUES -- colunas sensíveis
            (N'%cpf%'), (N'rg'), (N'%[_]rg'), (N'%email%'), (N'%e[_]mail%'), (N'%senha%'), (N'%fone%'),
            (N'%celular%'), (N'%whatsapp%'), (N'%password%'), (N'%token%'), (N'%secret'), (N'%secretkey%'),
            (N'%secret[_]key%'), (N'%chave[_]api%'),
            (N'numerocartao'), (N'%numcartao%'), (N'%cartaonumero%'), (N'cvv'), (N'%autorizacaoapi%'),
            (N'%nascimento%'), (N'%nomemae'), (N'%nomepai'), (N'%rendamensal%'), (N'%salario%')
          ) p(padrao) WHERE LOWER(c.name) LIKE p.padrao);
    EXEC (@d);

    PRINT N'OK: ' + DB_NAME() + N' (permissões do MCP reaplicadas; ' + CAST(@n AS nvarchar(10))
          + N' colunas sensíveis protegidas)';
END
ELSE
    PRINT N'Nada a fazer em ' + DB_NAME() + N': as contas do MCP não existem nesta base.';
