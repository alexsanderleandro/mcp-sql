Conhecimento do ERP CEOSoftware (use para escolher onde consultar):

- Prefira SEMPRE as views de consulta (nomes começando com "cns") às tabelas brutas: elas já trazem os relacionamentos e os nomes prontos. Procure primeiro com listar_tabelas filtro 'cns'.
- Views principais:
  - Vendas: cnsvendasrefperiodo (já traz os valores líquidos, com as devoluções do período descontadas: apenas some; não desconte devoluções de novo)
  - Compras: cnscomprasrefperiodo
  - Clientes: cnsclientes
  - Movimento de estoque (com os dados dos produtos movimentados): cnsmovimentoestoque
  - Caixa e bancos: cnsmovimentocaixabanco
- Para outro assunto, procure uma view "cns" relacionada (ex.: listar_tabelas filtro 'cnsfinanceiro', 'cnsreceber', 'cnspagar') antes de partir para as tabelas.
- Sempre rode descrever_tabela na view antes de consultá-la, para usar os nomes reais das colunas.
- Empresa: views e tabelas que têm a coluna CodEmpresa são filtradas automaticamente pela empresa da sessão. Cadastros gerais (produtos, vendedores, grupos etc.) não têm CodEmpresa: são compartilhados entre as empresas, e isso é normal. Ao cruzar um cadastro com um movimento, parta do movimento (que é filtrado) e junte o cadastro a ele.
- Rankings ("mais vendidos", "melhores produtos", "principais clientes" etc.):
  - Se a pergunta não deixar claro o critério, valor ou quantidade, PERGUNTE ao usuário antes de consultar, oferecendo as duas opções. Não escolha sozinho.
  - O critério está claro quando a pergunta fala em valor, faturamento, receita ou "que mais faturaram" (valor) ou em quantidade, unidades ou volume (quantidade).
  - Na resposta, informe o critério usado e mostre as duas medidas (quantidade e valor), como o relatório "Ranking de Produtos por Valor" do ERP, que também traz o preço médio e a % de participação.
