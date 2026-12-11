/* ---------------------------------------------------------------------
   CSAgente - reaplicar permissões depois da atualização do ERP

   Para quem: programador da DLL de atualização do ERP.

   Quando rodar: em TODA atualização, em CADA base, depois de recriar as
   procedures, views e triggers e antes de liberar o uso do sistema.
   Rodar com o mesmo usuário da atualização
   (precisa poder conceder permissões: sa ou db_owner).

   Por quê: quando a atualização exclui e cria de novo um objeto
   (DROP + CREATE), o SQL Server apaga as permissões dele. Sem isto:
     - csspValidaSenha recriada  -> ninguém consegue entrar no CSAgente
       ("sem permissão para validar senhas");
     - Usuarios recriada         -> a IA passa a poder ler a tabela de
       usuários (o bloqueio DENY se perde).
   ALTER PROCEDURE / CREATE OR ALTER e ALTER TABLE preservam as permissões;
   mesmo assim, rodar este trecho sempre é o mais seguro.

   É seguro rodar em qualquer base e quantas vezes quiser:
     - não faz nada nas bases onde o CSAgente não foi instalado
       (os usuários csagente_* não existem);
     - não cria nem altera objetos do ERP: só reaplica permissões e religa
       os usuários csagente_* ao login, se estiverem órfãos (base
       restaurada de outro servidor).

   Recomendação: envolver em TRY/CATCH na DLL e só registrar o erro em log,
   para nunca interromper a atualização do ERP por causa do CSAgente.
   --------------------------------------------------------------------- */

-- usuários órfãos (base restaurada de outro servidor ou login recriado): religa ao login do servidor
IF USER_ID(N'csagente_login') IS NOT NULL AND SUSER_ID(N'csagente_login') IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                   WHERE dp.name = N'csagente_login' AND sp.name = N'csagente_login')
    ALTER USER csagente_login WITH LOGIN = csagente_login;
IF USER_ID(N'csagente_leitura') IS NOT NULL AND SUSER_ID(N'csagente_leitura') IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM sys.database_principals dp JOIN sys.server_principals sp ON sp.sid = dp.sid
                   WHERE dp.name = N'csagente_leitura' AND sp.name = N'csagente_leitura')
    ALTER USER csagente_leitura WITH LOGIN = csagente_leitura;

-- conta do login: executar a validação de senha e ler os dados do usuário/empresas
IF USER_ID(N'csagente_login') IS NOT NULL
BEGIN
    IF OBJECT_ID(N'dbo.csspValidaSenha', N'P') IS NOT NULL GRANT EXECUTE ON dbo.csspValidaSenha TO csagente_login;
    IF OBJECT_ID(N'dbo.Usuarios', N'U') IS NOT NULL GRANT SELECT ON dbo.Usuarios TO csagente_login;
    IF OBJECT_ID(N'dbo.Empresas', N'U') IS NOT NULL GRANT SELECT ON dbo.Empresas TO csagente_login;
END;

-- conta da IA: lê tudo pelo db_datareader (não se perde), menos a tabela de usuários
IF USER_ID(N'csagente_leitura') IS NOT NULL AND OBJECT_ID(N'dbo.Usuarios', N'U') IS NOT NULL
    DENY SELECT ON dbo.Usuarios TO csagente_leitura;
