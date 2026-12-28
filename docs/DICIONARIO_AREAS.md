# Dicionário de áreas do ERP (rotinas do menu e objetos do banco)

Uso interno da CEOSoftware. Gerado por `ferramentas/gerar_dicionario_areas.py` a partir de `mcpsql/areas_erp.json`, conferido contra o banco abaixo. **Não edite este arquivo à mão:** ajuste o `areas_erp.json` e gere de novo.

- Banco: LOCAL (servidor CEOSOFT-008\SQL2025DEV), perfil `ceosoft-008`; gerado em 28/12/2026 08:52.
- MenuEstrutura: 651 rotinas, 27 usuários, sistemas: CEOsoftwareERP, CSBalcao, CSCOMERCIAL, CSCOMPRAS, CSCPM, CSComercial, CSCompras, CSFISCAL, CSFiscal, CSGESTAOECF, CSLogis, CSPAFECF, CSPEDIDO, GCBalcao, PDVENDA, WinConte.
- Objetos (tabelas e views) no banco: 1302.

## Regras

- Quem decide são os dois ERPs completos, **WinConte e Gestão (CSCOMERCIAL)**: a rotina que o usuário tem num deles só conta neles. Os outros sistemas (CSFinanc, CSCompras, CSBalcao, CSPAFECF...) só contam para a rotina que ele não tem em nenhum dos dois. O menu guarda sistemas antigos que a empresa não usa mais, e um bloqueio esquecido neles não fecha a área.
- A área segue as suas **rotinas de consulta** (`mnuCns*`, listadas em cada área abaixo). Uma consulta bloqueada (LiberadoSN = 0) em **qualquer** sistema que conta para ela não vale. A área fica liberada se pelo menos uma consulta dela estiver liberada em todos esses sistemas.
- Cada consulta do menu tem a sua área: notas de saída, pedidos, orçamentos e vendas são áreas separadas (o mesmo em compras, estoque e transportadores). Bloquear uma consulta fecha só as views dela.
- Consultas que ficam na área mas **não decidem** (`nao_decidem` no dicionário): a `mnuCnsNotasFiscais` (mostra notas de vários tipos), as consultas secundárias de notas (`mnuCNSNotaSaida...`, `mnuCNSNotaEntrada...`), a `mnuCnsMediaVendas` (vendas seguem também os relatórios de venda) e a `mnuCnsFornecedores`.
- Se o usuário não tem nenhuma consulta da área (a área não tem consulta, ou ela só existe num sistema que ele não tem), vale a regra geral: a área fica liberada se **qualquer** rotina dela estiver liberada em **qualquer** sistema que conta para ela.
- Se o usuário não tem **nenhuma** rotina da área (ex.: pedidos de venda, que só existem no CSLogis e no CSPedido), ele não usa o sistema da área, e a área não se aplica a ele. Usuário sem nenhuma rotina no menu fica com todas as áreas bloqueadas.
- Só contam rotinas de menu, consulta e relatório de **uma** área. Não liberam área nenhuma: botões de dentro das telas (`CRGravar`, `NFSNovo`...), painéis (`plTotaisReceber`...) e relatórios que juntam duas áreas (`mnuRelMensalPagarReceber`, `mnuRelPagarReceber`, `mnuCnsIntegradaPagarReceber`).
- Área cujas rotinas não existem neste banco não é aplicada.
- Um objeto em duas áreas fica bloqueado se qualquer uma estiver bloqueada.
- O bloqueio é pelo nome do objeto: dados da área em objetos fora do dicionário não são barrados.
- Os cadastros são subáreas do grupo **Cadastros**, conforme os grupos de menu do ERP (Mercadorias, Clientes e Fornecedores, Vendedores e Compradores, Veículos, Cadastros gerais).
- Fornecedores ficam na tabela `Clientes`: a área de clientes segue a consulta de clientes; quem não tem nenhuma consulta de clientes é liberado pelas rotinas de fornecedores.
- Ficam fora do bloqueio as tabelas de apoio (empresas, unidades, tipos e motivos, regiões, feriados, CEP) e as tabelas públicas (NCM, CNAE, TIPI, NBS, IBPT).

## Áreas

| Grupo | Área | Rotinas neste banco | Objetos | Usuários com a área bloqueada |
|---|---|---|---|---|
| Financeiro | Contas a receber | 21 | 39 | 7, 8, 9, 10, 14, 20, 23, 25 |
| Financeiro | Contas a pagar | 15 | 21 | 7, 8, 9, 10, 14, 20, 23, 25 |
| Financeiro | Caixa e bancos | 7 | 22 | 7, 8, 9, 10, 14, 20, 23, 25 |
| Financeiro | Cobrança bancária e boletos | 9 | 9 | 7, 9, 10, 14, 16, 19, 20, 25 |
| Financeiro | Cheques | 7 | 7 | 7, 8, 9, 10, 14, 20, 23, 25 |
| Financeiro | Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos) | 17 | 16 | 7, 9, 10, 14, 20, 25 |
| Comercial | Notas de saída | 14 | 56 | 9, 10, 14, 25 |
| Comercial | Pedidos de venda | 4 | 8 | 24 |
| Comercial | Orçamentos e propostas | 9 | 11 | 7, 9, 10, 14, 20, 25 |
| Comercial | Vendas (faturamento e análises) | 44 | 11 | 25 |
| Comercial | Comissões | 13 | 5 | 9, 10, 25 |
| Compras | Notas de entrada | 18 | 31 | 9, 10, 14, 25 |
| Compras | Compras (pedidos, cotações e análises) | 20 | 23 | 7, 8, 10, 14, 20, 23, 25 |
| Estoque | Saldo de estoque | 40 | 10 | 9, 10, 14, 25 |
| Estoque | Movimento de estoque | 4 | 25 | 7, 8, 10, 20, 23, 25 |
| Estoque | Lotes e séries | 1 | 4 | 9, 25 |
| Estoque | Inventário e contagem física | 15 | 9 | 9, 14, 25 |
| Fiscal | Livros e apuração fiscal | 31 | 15 | 9, 14, 25 |
| Contabilidade | Contabilidade | 8 | 5 | 7, 8, 9, 10, 14, 16, 19, 20, 23, 25 |
| Pessoal | Pessoal | 6 | 6 | 7, 8, 9, 10, 14, 16, 19, 20, 23, 24, 25 |
| Cadastros | Clientes e fornecedores (cadastro) | 32 | 42 | 7, 9, 10, 14, 20, 25 |
| Cadastros | Produtos por fornecedor | 4 | 3 | 7, 8, 10, 14, 20, 23 |
| Cadastros | Produtos (cadastro de mercadorias) | 24 | 35 | 10, 14, 25 |
| Cadastros | Tabelas de preço, preços e custos | 21 | 15 | 10, 25 |
| Cadastros | Vendedores e compradores | 6 | 11 | 7, 8, 9, 10, 14, 20, 23, 25 |
| Cadastros | Condições e formas de pagamento | 4 | 8 | 9, 10, 16, 19, 25 |
| Cadastros | Portadores, contas, centros de custo, índices e moedas | 8 | 9 | 7, 8, 9, 10, 14, 20, 23, 25 |
| Cadastros | Cadastros fiscais (naturezas de operação, tributação, séries) | 7 | 14 | 9, 10, 16, 25 |
| Cadastros | Transportadores | 3 | 3 | 9, 24, 25 |
| Cadastros | Motoristas e ajudantes | 2 | 0 | 24 |
| Cadastros | Veículos | 10 | 20 | 9, 24 |
| Cadastros | Contratos | 6 | 17 | 7, 9, 10, 14, 20, 25 |

### Financeiro › Contas a receber (`contas_receber`)

**Rotinas de consulta (decidem a área):** `mnuCnsContasReceber`

**Rotinas (21):** `mnuBoletimRecebimento`, `mnuCReceberAlteracaoColetiva`, `mnuCReceberBaixaColetiva`, `mnuCReceberBaixaColetivaCancelar`, `mnuCReceberDocumentos`, `mnuCReceberTrocarPortador`, `mnuCnsContasReceber`, `mnuContasReceber`, `mnuRelCRBaixados`, `mnuRelCRBoletimRecebimento`, `mnuRelCRCartaCobranca`, `mnuRelCRCobrancasEmitidas`, `mnuRelCRContaCorrenteClientes`, `mnuRelCRDuplicatasCTB`, `mnuRelCREmAberto`, `mnuRelCREmAbertoRanking`, `mnuRelCRJurosNaoRecebidos`, `mnuRelCRRelacaoDocumentos`, `mnuRelCRRelatorioInadimplencia`, `mnuRelContasReceber`, `mnuRelExtratoMovimentoCliente`

**Objetos (39):** `aReceber`, `aReceberAnexos`, `aReceberBaixa`, `aReceberCobranca`, `aReceberCobrancaRepositorio`, `aReceberConciliador`, `aReceberDevolvido`, `aReceberDistribFinanceira`, `aReceberPortalDocumentos`, `aReceberProtesto`, `aReceberRemessaCNAB`, `aReceberRepositorio`, `aReceberSERASA`, `BoletimRecebimento`, `BoletimRecebimentoCarga`, `BoletimRecebimentoDespesas`, `BoletimRecebimentoDocumento`, `BorderoDescontoaReceber`, `CnsAlteracaoColetivaaReceber`, `CnsAPagarReceberAPI`, `CnsaReceber`, `CnsaReceberAberto`, `CnsAReceberAPI`, `CnsaReceberDevolvido`, `CnsaReceberEmailAviso`, `CnsAreceberIntegracaoAPI`, `CnsAreceberNotaSaidaAdicionais`, `CnsAreceberNotificacaoAtraso`, `CnsaReceberObras`, `CnsaReceberPortalDocumentos`, `CnsaReceberPortalDocumentosComparacao`, `CnsBoletimRecebimento`, `CnsBoletimRecebimento01`, `CnsConciliacaoWebAreceber`, `cnsMensagemAPPAreceber`, `Cobrancas`, `CobrancasAReceber`, `CobrancasChequesRecebidos`, `MovimentoCaixaBancoAReceber`

### Financeiro › Contas a pagar (`contas_pagar`)

**Rotinas de consulta (decidem a área):** `mnuCnsContasPagar`

**Rotinas (15):** `mnuCPagarAlteracaoColetiva`, `mnuCPagarBaixaColetiva`, `mnuCPagarBaixaColetivaCancelar`, `mnuCPagarDocumentos`, `mnuCPagarGerarAutorizacao`, `mnuCnsContasPagar`, `mnuContasPagar`, `mnuEmissaoChequeColetiva`, `mnuRelCPBaixados`, `mnuRelCPContaCorrenteCredores`, `mnuRelCPEmAberto`, `mnuRelCPRelacaoDocumentos`, `mnuRelCPTituloCTB`, `mnuRelContasPagar`, `mnuRelFretePagar`

**Objetos (21):** `aPagar`, `aPagarAnexos`, `aPagarAutorizacoes`, `aPagarBaixa`, `aPagarDevolucao`, `aPagarDistribFinanceira`, `aPagarPISCOFINS`, `aPagarRastreamentoEletronico`, `aPagarRecibo`, `ApagarReinf`, `ChequesEmitidos`, `CnsaPagar`, `CnsaPagar01`, `CnsaPagarAberto`, `CnsAPagarAPI`, `CnsaPagarLancamentoFuturo`, `CnsAPagarReceberAPI`, `CnsDespesasFixa`, `MovimentoCaixaBancoAPagar`, `ReciboDespesa`, `ReciboDespesaValores`

### Financeiro › Caixa e bancos (`caixa_bancos`)

**Rotinas de consulta (decidem a área):** `mnuCnsCaixaBanco`

**Rotinas (7):** `mnuCnsCaixaBanco`, `mnuConciliacaoCartao`, `mnuMovimentoBanco`, `mnuMovimentoCaixa`, `mnuMovimentoFinanceiro`, `mnuRelDemonstrativoCaixa`, `mnuRelExtratoBancario`

**Objetos (22):** `CaixaBanco`, `ClassificacaoCaixaBanco`, `CnsConciliacaoBancaria`, `CnsDemonstrativoCaixa`, `CnsMovimentoCaixaBanco`, `CnsMovimentoCaixaBanco01`, `CnsMovimentoCaixaBanco02`, `CnsMovimentoCaixaBancoConciliacao`, `CnsMovimentoCaixaBancoDespesas`, `CnsMovimentoCaixaBancoReceitas`, `ConciliacaoBancaria`, `ConciliacaoBancariaSaldo`, `MovimentoCaixaBanco`, `MovimentoCaixaBancoAnexos`, `MovimentoCaixaBancoAPagar`, `MovimentoCaixaBancoAReceber`, `MovimentoCaixaBancoNFE`, `MovimentoCaixaBancoNFS`, `MovimentoCaixaBancoRepositorio`, `MovimentoCaixabancoTEF`, `TransacaoCartao`, `TransacaoCartaoRepositorio`

### Financeiro › Cobrança bancária e boletos (`cobranca`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (9):** `mnuArquivoPagFor`, `mnuBoletoBancario`, `mnuCancelarDuplicatasGeradas`, `mnuCobrancaBancaria`, `mnuGerarDuplicatas`, `mnuGerarRemessa`, `mnuGerenciamentoBoletos`, `mnuGerenciamentoProtesto24h`, `mnuLerRetorno`

**Objetos (9):** `aReceberProtesto`, `aReceberRemessaCNAB`, `CnsGerenciamentoBoletos`, `CnsGerenciamentoBoletosRetorno`, `CnsGerenciamentoDocumentosProtesto`, `LayoutCNAB`, `RemessaCNAB`, `TipoErroCNAB`, `TipoRetornoCNAB`

### Financeiro › Cheques (`cheques`)

**Rotinas de consulta (decidem a área):** `mnuCnsChequesRecebidos`

**Rotinas (7):** `mnuChequesRecebidos`, `mnuChequesRecebidosRemessa`, `mnuCnsChequesRecebidos`, `mnuEmissaoChequeColetiva`, `mnuExportarChequesRecebidos`, `mnuRelChequesRecebidos`, `mnuRelCopiaCheque`

**Objetos (7):** `BorderoDescontoaChequesRecebidos`, `ChequesEmitidos`, `ChequesRecebidos`, `ChequesRecebidosSituacao`, `CnsChequesRecebidos`, `CobrancasChequesRecebidos`, `SituacaoCheque`

### Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos) (`resultado_financeiro`)

**Rotinas de consulta (decidem a área):** `mnuCnsAnaliseFinanceira`, `mnuCnsFinanceiras`

**Rotinas (17):** `mnuClasseFinanceira`, `mnuCnsAnaliseFinanceira`, `mnuCnsFinanceiras`, `mnuFluxoDeCaixaARealizar`, `mnuFluxoDeCaixaRealizado`, `mnuFluxoDeCaixaRealizadoMensal`, `mnuMontagemDRE`, `mnuRelDemonstrativo`, `mnuRelDemonstrativoCaixa`, `mnuRelDemonstrativoExcel`, `mnuRelDemonstrativoExcelDotNet`, `mnuRelDemonstrativoPDV`, `mnuRelDemonstrativoResultado`, `mnuRelDemonstrativosSIF`, `mnuRelDespesas`, `mnuRelFinanceiros`, `mnuRelFluxoDeCaixa`

**Objetos (16):** `aPagarDistribFinanceira`, `aReceberDistribFinanceira`, `ClasseFinanceira`, `ClasseFinanceiraGM`, `ClasseFinanceiraGMSaldos`, `ClasseFinanceiraOrcamento`, `CnsClasseFinanceira`, `CnsDemonstrativoCaixa`, `CnsDemonstrativoClasseFinanceira`, `CnsDemonstrativoDespesa`, `CnsDemonstrativoEstoque`, `CnsDemonstrativoFaturamento`, `CnsDemonstrativoResultadoFinanceiro`, `NotaEntradaDistribFinanceira`, `NotaSaidaDistribFinanceira`, `PedidoCompraDistribFinanceira`

### Comercial › Notas de saída (`notas_saida`)

**Rotinas de consulta (decidem a área):** `mnuCnsNotaSaida`

**Rotinas (14):** `mnuCNSNotaSaidaDadosExportacao`, `mnuCnsNotaSaida`, `mnuCnsNotasFiscais`, `mnuDevolucaoVenda`, `mnuFaturamento`, `mnuNotaSaida`, `mnuNotaSaidaComplementar`, `mnuNotaSaidaImpressao`, `mnuNotaSaidaVeiculo`, `mnuRelClientesNotasFiscais`, `mnuRelDevolucaoNotaSaida`, `mnuRelDevolucaoProdutoSaida`, `mnuRelNotasSaida`, `mnuRelSaidas`

**Objetos (56):** `CnsDevolucaoVendaCheckout`, `CnsDevolucaoVendaProdutosDisponiveis`, `CnsNFCeNaoTransmitidas`, `CnsNFCeNaoTransmitidasGeral`, `CnsNotaSaida`, `CnsNotaSaidaAPI`, `CnsNotaSaidaAutorizadasConsiderandoOfflines`, `CnsNotaSaidaAutorizadasDesconsiderandoOfflines`, `CnsNotaSaidaCozinha`, `CnsNotaSaidaDANFE`, `CnsNotaSaidaEnvioCorreios`, `CnsNotaSaidaFV`, `CnsNotaSaidaICMS`, `CnsNotaSaidaICMSTipoProduto`, `CnsNotaSaidaImportada`, `CnsNotaSaidaImpostos`, `CnsNotaSaidaNaoAutorizadasConsiderandoOfflines`, `CnsNotaSaidaNaoAutorizadasDesconsiderandoOfflines`, `CnsNotaSaidaVendedor`, `CupomItemCancelado`, `CupomTemporario`, `CupomTemporarioCRMBonus`, `CupomTemporarioFaturamento`, `CupomTemporarioPagamento`, `DevolucaoVenda`, `DevolucaoVendaProdutos`, `NotaSaida`, `NotaSaidaAdicionais`, `NotaSaidaAdicionaisNFe`, `NotaSaidaAjusteICMS`, `NotaSaidaAjustes`, `NotaSaidaAnexos`, `NotaSaidaCartaCorrecao`, `NotaSaidaCondicaoPagamento`, `NotaSaidaCOPEN`, `NotaSaidaCRMBonus`, `NotaSaidaCTe`, `NotaSaidaCTR`, `NotaSaidaDistribFinanceira`, `NotaSaidaEmbalagem`, `NotaSaidaEntrega`, `NotaSaidaEntregaProdutos`, `NotaSaidaExportacao`, `NotaSaidaImportacao`, `NotaSaidaImportacaoPISCOFINS`, `NotaSaidaLoteNFSe`, `NotaSaidaNFSe`, `NotaSaidaObservacao`, `NotaSaidaOrcamento`, `NotaSaidaOutrosImpostos`, `NotaSaidaPedido`, `NotaSaidaRefNFe`, `NotaSaidaRegiao`, `NotaSaidaServicoVendedor`, `NotaSaidaTransportador`, `NotaSaidaUB`

### Comercial › Pedidos de venda (`pedidos_venda`)

**Rotinas de consulta (decidem a área):** `mnuCnsPedidosAFaturar`, `mnuCnsPedidosFaturados`

**Rotinas (4):** `mnuCnsPedidosAFaturar`, `mnuCnsPedidosFaturados`, `mnuRelEspelhoPedido`, `mnuTotalizacaoPedidos`

**Objetos (8):** `CnsPedidos`, `CnsPedidosCliente`, `CnsPedidosClienteProdutos`, `CnsPedidosProducaoControle`, `CnsPedidosProducaoControleItem`, `CnsPedidosProdutos`, `cnsPedidosTotem`, `PedidoVendaExcluido`

### Comercial › Orçamentos e propostas (`orcamentos`)

**Rotinas de consulta (decidem a área):** `mnuCnsOrcamentos`, `mnuCnsOrcamentosEncomenda`

**Rotinas (9):** `mnuAgruparOrcamentos`, `mnuCnsOrcamentos`, `mnuCnsOrcamentosEncomenda`, `mnuFaturarOrcamentos`, `mnuOrcamento`, `mnuOrcamentoVenda`, `mnuOrcamentosVenda`, `mnuRelOrcamentos`, `mnuRelOrcamentosEmpresa`

**Objetos (11):** `CnsOrcamentoProdutos`, `CnsOrcamentos`, `OrcamentoInativo`, `OrcamentoInativoProdutos`, `PropostaVenda`, `PropostaVendaClientes`, `PropostaVendaImoveis`, `PropostaVendaPagamentos`, `PropostaVendaProcessos`, `PropostaVendaProdutos`, `PropostaVendaServico`

### Comercial › Vendas (faturamento e análises) (`vendas`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (44):** `fRelVendasPorVendedor-M1`, `fRelVendasPorVendedor-M2`, `fRelVendasVendedorGrupo01-M1`, `fRelVendasVendedorGrupo01-M2`, `fRelVendasVendedorProduto-M1`, `fRelVendasVendedorProduto-M2`, `fRelVendedorPorProduto-M1`, `fRelVendedorPorProduto-M2`, `mnuCnsMediaVendas`, `mnuConsultaVendedorVendas`, `mnuExtratoVendaCliente`, `mnuRelAcompanhamentoDiarioVenda`, `mnuRelClienteEvolucaoMensalVendas`, `mnuRelClientePorProduto`, `mnuRelClientesAnaliseDeVendas`, `mnuRelComparativoCustoVenda`, `mnuRelEntregaFutura`, `mnuRelPercentualDeVendas`, `mnuRelPosicaoVendas`, `mnuRelProdutoPorRegiao`, `mnuRelProdutosNaoVendidos`, `mnuRelResumoMensalVendas`, `mnuRelSinteticoVendas`, `mnuRelVendasCartao`, `mnuRelVendasCliente`, `mnuRelVendasPeriodo`, `mnuRelVendasPorAtividade`, `mnuRelVendasPorCidade`, `mnuRelVendasPorGrupo`, `mnuRelVendasPorOrigem`, `mnuRelVendasPorProduto`, `mnuRelVendasPorProdutoPedido`, `mnuRelVendasPorProdutoProducao`, `mnuRelVendasPorRegiao`, `mnuRelVendasProduto`, `mnuRelVendasVendedor`, `mnuRelVendedorCliente`, `mnuRelVendedorClienteNaoAtendidos`, `mnuRelVendedorCotas`, `mnuRelVendedorGrupo`, `mnuRelVendedorPorProduto`, `mnuRelVendedorSintetico`, `mnuRelVendedores`, `mnuRelatorioComercial`

**Objetos (11):** `CnsVendasBonificacaoRefFaturamento`, `CnsVendasBonificacaoRefPeriodo`, `CnsVendasFichaTecnicaRefPeriodo`, `CnsVendasRefFaturamento`, `CnsVendasRefPeriodo`, `CnsVendaTriangular`, `CnsVendaTriangularMovimento`, `TicketVenda`, `TicketVendaOcorrencia`, `VendaCancelada`, `VendaCanceladaProdutos`

### Comercial › Comissões (`comissoes`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (13):** `mnuCalculoComissaoVendedor`, `mnuComissaoCondicaoProduto`, `mnuComissaoProdutoVendedor`, `mnuDescontoAcrescimoComissao`, `mnuRelComissao`, `mnuRelComissaoContrato`, `mnuRelComissaoGrupoEmpresa`, `mnuRelComissaoIndicadorVenda`, `mnuRelComissaoPorProduto`, `mnuRelComissaoPorRecebimento`, `mnuRelComissaoPorVenda`, `mnuTipoDescontoAcrescimoComissao`, `mnuVendedorComissaoProduto`

**Objetos (5):** `ClientesComissaoProduto`, `HistoricoPrecoTabelaPercComissao`, `ProdutosComissaoCondicao`, `VendedorComissaoProduto`, `VendedorDescontoComissao`

### Compras › Notas de entrada (`notas_entrada`)

**Rotinas de consulta (decidem a área):** `mnuCnsNotaEntrada`

**Rotinas (18):** `mnuCNSNotaEntradaImportacaoPisCofins`, `mnuCnsNotaEntrada`, `mnuGerarNFNotaEntrada`, `mnuImportarXMLNFe`, `mnuManifestacaoDestinatario`, `mnuManifestacaoDestinatarioCTe`, `mnuNotaEntrada`, `mnuNotaEntradaComplementar`, `mnuNotaEntradaComplementarAjuste`, `mnuNotaEntradaGerarNFe`, `mnuNotaEntradaImportacao`, `mnuNotaEntradaLiberacao`, `mnuNotaEntradaProduto`, `mnuNotaEntradaProdutosServicos`, `mnuNotaEntradaVeiculo`, `mnuRelConferenciaEntrada`, `mnuRelEntradas`, `mnuRelNotasEntrada`

**Objetos (31):** `CnsManifestacaoDestinatario`, `CnsNotaEntrada`, `CnsNotaEntradaAPI`, `CnsNotaEntradaAtivoPermanente`, `CnsNotaEntradaAutorizadasConsiderandoOfflines`, `CnsNotaEntradaAutorizadasDesconsiderandoOfflines`, `CnsNotaEntradaCustoAnterior`, `CnsNotaEntradaDANFE`, `CnsNotaEntradaICMS`, `CnsNotaEntradaICMSTipoProduto`, `CnsNotaEntradaImpostos`, `CnsNotaEntradaNaoAutorizadasConsiderandoOfflines`, `CnsNotaEntradaNaoAutorizadasDesconsiderandoOfflines`, `ManifestacaoDestinatario`, `NotaEntrada`, `NotaEntradaAdicionais`, `NotaEntradaAdicionaisNFe`, `NotaEntradaAjusteICMS`, `NotaEntradaAjustes`, `NotaEntradaAnotacao`, `NotaEntradaCartaCorrecao`, `NotaEntradaCustoAnterior`, `NotaEntradaDistribFinanceira`, `NotaEntradaImportacao`, `NotaEntradaImportacaoPISCOFINS`, `NotaEntradaOutrosImpostos`, `NotaEntradaPisCofins`, `NotaEntradaProdutor`, `NotaEntradaRegiao`, `NotaEntradaTransportador`, `NotaEntradaUB`

### Compras › Compras (pedidos, cotações e análises) (`compras`)

**Rotinas de consulta (decidem a área):** `mnuCnsComprasCotacao`, `mnuCnsComprasPedido`, `mnuCnsComprasPedidoProdutos`, `mnuCnsComprasRequisicao`

**Rotinas (20):** `mnuAutorizacaoCompra`, `mnuCnsComprasCotacao`, `mnuCnsComprasPedido`, `mnuCnsComprasPedidoProdutos`, `mnuCnsComprasRequisicao`, `mnuComprasCotacao`, `mnuComprasPedido`, `mnuComprasRequisicao`, `mnuDevolucaoCompra`, `mnuDevolucaoCompraImportacao`, `mnuRelComprasCotacao`, `mnuRelComprasPedido`, `mnuRelComprasPorComprador`, `mnuRelComprasPorFornecedor`, `mnuRelComprasPorProduto`, `mnuRelComprasRequisicao`, `mnuRelDevolucaoCompra`, `mnuRelDivergenciasPedidoNota`, `mnuRelFaltasCompra`, `mnuRelSugestaoDeCompra`

**Objetos (23):** `AutorizacaoCompra`, `CnsCompras`, `CnsComprasRefPeriodo`, `CnsCotacaoCompra`, `CnsPedidoCompra`, `CnsPedidoCompra01`, `CnsRelSinteticoComprasNoMes`, `CnsRequisicaoCompra`, `ConferenciaPedidoCompra`, `ConferenciaPedidoCompraProdutos`, `CotacaoCompra`, `CotacaoCompraAdicionais`, `CotacaoCompraAnexos`, `PedidoCompra`, `PedidoCompraDistribFinanceira`, `PedidoCompraParcelas`, `PedidoCompraProdutos`, `PedidoCompraProdutosFichaTecnica`, `RequisicaoCompra`, `RequisicaoCompraAnexos`, `SetorCompra`, `SituacaoPedidoCompra`, `TipoCompra`

### Estoque › Saldo de estoque (`estoque_saldo`)

**Rotinas de consulta (decidem a área):** `mnuCnsProdutosEstoque`

**Rotinas (40):** `mnuCalculoEstoqueMinimoMaximo`, `mnuCnsProdutosEstoque`, `mnuEstoque`, `mnuRecalculoEstoque`, `mnuRelCEAnaliseGiro`, `mnuRelCEContagemFisica`, `mnuRelCEEntradaSaida`, `mnuRelCEEstoqueAtual`, `mnuRelCEEstoqueAtualGrade`, `mnuRelCEEstoqueAtualLote`, `mnuRelCEEstoqueAuxiliar`, `mnuRelCEEstoqueConsignado`, `mnuRelCEEstoqueContagemFisica`, `mnuRelCEEstoquePeriodo`, `mnuRelCEEtiquetaProdutos`, `mnuRelCEExtratoMovimento`, `mnuRelCEFichaTecnica`, `mnuRelCEItensEstoque`, `mnuRelCELocalizacaoDoEstoque`, `mnuRelCEMercadoriasSemVenda`, `mnuRelCEMovimentacaoMensal`, `mnuRelCEPosicaoEstoque`, `mnuRelCEPosicaoEstoqueGrade`, `mnuRelCERastreamentoLote`, `mnuRelCEReajustePrecos`, `mnuRelCERelacaoProdutos`, `mnuRelCERelatorioCusto`, `mnuRelCEResumoEstoqueGrupo`, `mnuRelCEResumoMovimentacao`, `mnuRelCETabelaEspecial`, `mnuRelCETabelaPrecos`, `mnuRelCETabelaPrecosxTabelaEspecial`, `mnuRelCETributacaoProdutos`, `mnuRelCEVendasComprasLote`, `mnuRelControleEstoque`, `mnuRelEstoque`, `mnuRelRelEstoque`, `mnuRelReposicaoEstoqueLoja`, `mnuTotalizacaoEstoque`, `mnuZerarEstoque`

**Objetos (10):** `CnsDemonstrativoEstoque`, `CnsProdutosLocalEstoque`, `ProdutosEstoque`, `ProdutosEstoqueCI`, `ProdutosEstoqueConsignado`, `ProdutosEstoqueDiarioPAF`, `ProdutosEstoquePalete`, `ProdutosEstoqueReceitaNaoTributadaPisCofins`, `ProdutosLocalEstoque`, `ProdutosLocalEstoqueCliente`

### Estoque › Movimento de estoque (`estoque_movimento`)

**Rotinas de consulta (decidem a área):** `mnuCnsProdutosMovimento`

**Rotinas (4):** `mnuAjustarMovimentoEstoque`, `mnuCnsProdutosMovimento`, `mnuImportarMovimentoEstoque`, `mnuMovimentoEstoque`

**Objetos (25):** `CnsMovimentoEstoque`, `CnsMovimentoEstoqueDANFE`, `CnsMovimentoEstoqueEntradas`, `CnsMovimentoEstoqueNF`, `CnsMovimentoEstoqueNFCe`, `CnsMovimentoEstoqueNFe`, `CnsMovimentoEstoqueNFeDevolucao`, `CnsMovimentoEstoquePedidos`, `CnsMovimentoEstoqueSaida`, `CnsWMSOSEnderecamentoMovimentoEstoque`, `MovimentoEstoque`, `MovimentoEstoqueAdicionais`, `MovimentoEstoqueCancelado`, `MovimentoEstoqueCI`, `MovimentoEstoqueDevolucao`, `MovimentoEstoqueECF`, `MovimentoEstoqueICMS`, `MovimentoEstoqueImportacao`, `MovimentoEstoqueIPI`, `MovimentoEstoqueNumSerie`, `MovimentoEstoqueOrcamento`, `MovimentoEstoquePISCOFINS`, `MovimentoEstoqueRepositorio`, `MovimentoEstoqueUB`, `WMSMovimentoEstoque`

### Estoque › Lotes e séries (`estoque_lotes`)

**Rotinas de consulta (decidem a área):** `mnuCnsProdutosLotes`

**Rotinas (1):** `mnuCnsProdutosLotes`

**Objetos (4):** `CnsEstoquePorSerieLote`, `CnsProdutosLote`, `CnsProdutosSerie`, `ProdutosLote`

### Estoque › Inventário e contagem física (`estoque_inventario`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (15):** `mnuContagemFisica`, `mnuContagemFisicaCancelar`, `mnuContagemFisicaColetor`, `mnuContagemFisicaColetorCancelar`, `mnuContagemFisicaConferencia`, `mnuContagemFisicaConferenciaCancelamento`, `mnuContagemFisicaGrade`, `mnuContagemFisicaImportar`, `mnuContagemFisicaLote`, `mnuContagemFisicaVeiculo`, `mnuGravarInventario`, `mnuGrpContagemFisica`, `mnuInventario`, `mnuInventarioGravado`, `mnuRegistroInventario`

**Objetos (9):** `CnsContagemFisicaGrade`, `CnsInventarioGravado`, `ContagemFisica`, `ContagemFisicaChassi`, `ContagemFisicaConferencia`, `ContagemFisicaGrade`, `ContagemFisicaLote`, `InventarioGravado`, `InventarioSPED`

### Fiscal › Livros e apuração fiscal (`fiscal`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (31):** `mnuApuracaoDIFAL`, `mnuEmissaoDAE`, `mnuEmissaoDARF`, `mnuGIAICMS`, `mnuGIASTRJ`, `mnuGNRE`, `mnuGerarArquivoGNRE`, `mnuGerarArquivoSintegra`, `mnuGerarDAPI`, `mnuGerarDECLAN`, `mnuGuias`, `mnuLivroModelo3`, `mnuLivros`, `mnuLivrosFiscais`, `mnuRegistroDuplicatas`, `mnuRegistroEntradas`, `mnuRegistroICMS`, `mnuRegistroIPI`, `mnuRegistroISS`, `mnuRegistroInventario`, `mnuRegistroNotasPrestadorServico`, `mnuRegistroSaidas`, `mnuRelApuracaoCMV`, `mnuRelApuracaoCreditoICM`, `mnuRelApuracaoImposto`, `mnuRelApuracaoPisCofins`, `mnuRelApuracaoST`, `mnuRelEntradaGNRE`, `mnuRelResumoEntradas`, `mnuRelResumoICMSAliquota`, `mnuRelResumoSaidas`

**Objetos (15):** `AjusteApuracaoPISCOFINS`, `AjusteICMS`, `AjusteICMSDocumentoFiscal`, `AjusteICMSTabela52`, `AjusteIPI`, `ApuracaoICMS`, `InventarioSPED`, `RegistroICM_IPI`, `RegistroICM_IPI_Valores`, `RegistroIPI_Documentos`, `RegistroPIS_COFINS`, `RegistroPIS_COFINS_Valores`, `RegistroSPED_E115`, `RegistroSPED_F100`, `SPEDInformacaoAdicionalICMS`

### Contabilidade (`contabilidade`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (8):** `mnuContabConfiguracao`, `mnuContabIntegracao`, `mnuContabLancamentoPadrao`, `mnuContabRefazerNFE`, `mnuContabilizacao`, `mnuRelCPTituloCTB`, `mnuRelCRDuplicatasCTB`, `mnuUtilIntegracaoContabil`

**Objetos (5):** `CnsLancamentos`, `ConfiguracaoContabil`, `ContabLayout3`, `LancamentosContab`, `LancamentosNM`

### Pessoal (`pessoal`)

**Rotinas de consulta (decidem a área):** `mnuCnsPessoal`

**Rotinas (6):** `mnuCnsPessoal`, `mnuPessoal`, `mnuRelPessoal`, `mnuRelReciboPagamento`, `mnuRelReciboPagamentoAvancado`, `mnuRelReciboPagamentoSimples`

**Objetos (6):** `FuncaoFuncionario`, `Pessoal`, `ProducaoFuncionario`, `ProducaoFuncionarioRH`, `ProducaoFuncionarios`, `QuadroHorarioPessoal`

### Cadastros › Clientes e fornecedores (cadastro) (`clientes`)

**Rotinas de consulta (decidem a área):** `mnuCnsClientes`, `mnuCnsClientesCadastroPalm`, `mnuCnsClientesFornecedores`, `mnuCnsClientesPreCadastro`, `mnuCnsListagemClientes`

**Rotinas (32):** `mnuClientes`, `mnuClientesAlteracaoColetiva`, `mnuClientesCadastro`, `mnuClientesCadastroPalm`, `mnuClientesCadastroRegiao`, `mnuClientesCadastroTipoCaminhao`, `mnuClientesDescontoPromocional`, `mnuClientesExcluirInativos`, `mnuClientesLimiteCredito`, `mnuClientesRegioes`, `mnuClientesSituacao`, `mnuClientesTipo`, `mnuCnsClientes`, `mnuCnsClientesCadastroPalm`, `mnuCnsClientesFornecedores`, `mnuCnsClientesPreCadastro`, `mnuCnsFornecedores`, `mnuCnsListagemClientes`, `mnuFornecedores`, `mnuFornecedoresAlteracaoColetiva`, `mnuGestaoCliente`, `mnuInformacaoCliente`, `mnuInformacoesClientes`, `mnuRelAniversariantes`, `mnuRelClientesAnaliseDeVendas`, `mnuRelClientesCredores`, `mnuRelClientesLimiteCredito`, `mnuRelClientesNotasFiscais`, `mnuRelClientesPorCompra`, `mnuRelEtiquetaFichaCliente`, `mnuRelTotalizacaoClientes`, `mnuUtilGerClientes`

**Objetos (42):** `Clientes`, `ClientesAnexos`, `ClientesAutorizacaoVenda`, `ClientesCadastroAcessoAPI`, `ClientesCadastroPalm`, `ClientesCamposAdicionais`, `ClientesCartao`, `ClientesCartaoFidelidade`, `ClientesCodContabil`, `ClientesComissaoProduto`, `ClientesContaBancaria`, `ClientesContatos`, `ClientesCS`, `ClientesDependente`, `ClientesDescontoPromocional`, `ClientesDescontoPromocionalCreditos`, `ClientesEmpresa`, `ClientesEmpresaProdutoSerie`, `ClientesEnderecosAdicionais`, `ClientesEnderecosAdicionaisPedagio`, `ClientesGrupoEstoque`, `ClientesHistorico`, `ClientesHistoricoCampos`, `ClientesMedico`, `ClientesProdutos`, `ClientesRastreamentoEletronico`, `ClientesRegraNegocio`, `ClientesRelacionados`, `ClientesSecretariaConvidado`, `ClientesSecretariaPessoa`, `ClientesSPC`, `ClientesTelevenda`, `ClienteVendedor`, `CnsClientes`, `CnsClientesCadastroAcessoAPI`, `CnsClientesDescontoPromocional`, `CnsClientesDescontoPromocionalCreditos`, `CnsClientesDescontoPromocionalDebitos`, `CnsClientesDescontoPromocionalExtrato`, `CnsClientesEmAtrasos`, `CnsClientesFV`, `CnsClientesProspectes`

### Cadastros › Produtos por fornecedor (`cad_fornecedor_produto`)

**Rotinas de consulta (decidem a área):** `mnuCnsFornecedores`

**Rotinas (4):** `mnuCnsFornecedores`, `mnuFornecedorProduto`, `mnuFornecedores`, `mnuFornecedoresAlteracaoColetiva`

**Objetos (3):** `CnsFornecedorProduto`, `FornecedorProduto`, `ProdutosFornecedorUnidade`

### Cadastros › Produtos (cadastro de mercadorias) (`cad_produtos`)

**Rotinas de consulta (decidem a área):** `mnuCnsProdutos`, `mnuCnsProdutosDetalhada`, `mnuCnsProdutosIndividual`, `mnuCnsProdutosLista`

**Rotinas (24):** `mnuAdicionaisProdutos`, `mnuAlteracaoColetivaProdutos`, `mnuCnsProdutos`, `mnuCnsProdutosDetalhada`, `mnuCnsProdutosIndividual`, `mnuCnsProdutosLista`, `mnuFichaTecnicaProdutos`, `mnuGrupoEstoque`, `mnuListaProdutos`, `mnuMarcaProduto`, `mnuMensagemProduto`, `mnuModeloProduto`, `mnuPrincipioAtivo`, `mnuProdutos`, `mnuProdutosAtivo`, `mnuProdutosCadastro`, `mnuProdutosCodigosEquivalentes`, `mnuProdutosLoteAlteracao`, `mnuProdutosPesoUnidade`, `mnuProdutosVariacaoPeso`, `mnuRelListaProdutos`, `mnuTipoProduto`, `mnuTrocaGrupoProduto`, `mnuUtilGerProdutos`

**Objetos (35):** `CategoriaProduto`, `ClassificacaoProduto`, `CnsCodigosAdicionais`, `CnsProdutos`, `CnsProdutos_1`, `CnsProdutosCodigosAdicionais`, `CnsProdutosComplemento`, `CnsProdutosEquivalentes01`, `CnsProdutosFichaTecnica`, `CnsProdutosGrade`, `CnsProdutosGradeSerie`, `CnsProdutosGradeServicos`, `CnsProdutosLista`, `CnsProdutosLote`, `CnsProdutosSerie`, `CnsProdutosSituacao`, `ComponenteProduto`, `GrupoEstoque`, `MarcaProduto`, `MensagensProduto`, `ModeloProduto`, `PrincipioAtivo`, `Produtos`, `ProdutosAnexos`, `ProdutosCamposUsuario`, `ProdutosCodigosAdicionais`, `ProdutosComplemento`, `ProdutosEquivalentes`, `ProdutosFichaTecnica`, `ProdutosLista`, `ProdutosLote`, `ProdutosMarcas`, `ProdutosModelos`, `ProdutosVersoes`, `SetorProduto`

### Cadastros › Tabelas de preço, preços e custos (`cad_precos`)

**Rotinas de consulta (decidem a área):** `mnuCnsProdutosTabelas`

**Rotinas (21):** `mnuCalcularCustoReposicaoNFS`, `mnuCalculoCustoReposicao`, `mnuCalculoPrecoVenda`, `mnuCnsProdutosTabelas`, `mnuDespesaCalculoPreco`, `mnuManutencaoPrecoCustoVenda`, `mnuProdutosCustos`, `mnuReajusteCustoReposicao`, `mnuReajusteCustos`, `mnuReajustePreco`, `mnuRelCustoMedio`, `mnuRelPrecosAlterados`, `mnuTabelaEspecial`, `mnuTabelaEspecialAlterar`, `mnuTabelaEspecialExcluir`, `mnuTabelaEspecialSimpAlterar`, `mnuTabelaEspecialSimpExcluir`, `mnuTabelaEspecialSimplificada`, `mnuTabelaPrecos`, `mnuTabelaPrecosAlterar`, `mnuTabelaPrecosMensagem`

**Objetos (15):** `CnsCustoInsumo`, `CnsTabelaEspecial`, `CnsTabelaEspecial01`, `CnsTabelaEspecialProdutos`, `CnsTabelaPrecos`, `DespesaCalculoPreco`, `ProdutosCalculoPreco`, `ProdutosHistoricoPrecos`, `RelCustoCabecalho`, `RelCustoItensMP`, `TabelaEspecial`, `TabelaEspecialClientes`, `TabelaEspecialProdutos`, `TabelaPrecos`, `TabelaPrecosCliente`

### Cadastros › Vendedores e compradores (`cad_vendedores`)

**Rotinas de consulta (decidem a área):** `mnuCnsVendedores`

**Rotinas (6):** `mnuCnsVendedores`, `mnuTipoVendedor`, `mnuVendedores`, `mnuVendedoresCadastro`, `mnuVendedoresCotas`, `mnuVendedoresMensagem`

**Objetos (11):** `CnsVendedores`, `CnsVendedoresAdministrativoCBMAP`, `CnsVendedoresCotas`, `TipoVendedor`, `VendedorAutorizacaoDesconto`, `Vendedores`, `VendedoresConfiguracaoVariavel`, `VendedoresCotas`, `VendedoresLimiteDesconto`, `VendedoresMensagem`, `VendedorProdutosPalm`

### Cadastros › Condições e formas de pagamento (`cad_pagamento`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (4):** `mnuAdministradoraCartao`, `mnuAdministradorasCartao`, `mnuCondicaoPagamento`, `mnuFormaPagamento`

**Objetos (8):** `AdministradorasCartaoCredito`, `CondicaoPagamento`, `CondicaoPagamentoDesconto`, `CondicaoPagamentoEmpresa`, `CondicaoPagamentoParcelas`, `CondicaoPagamentoSerie`, `CondicaoPagamentoVendedores`, `FormaPagamento`

### Cadastros › Portadores, contas, centros de custo, índices e moedas (`cad_financeiros`)

**Rotinas de consulta (decidem a área):** `mnuCnsPortadores`

**Rotinas (8):** `mnuCaixaBanco`, `mnuCentroCusto`, `mnuCnsPortadores`, `mnuCotacaoDolar`, `mnuIndiceFinanceiro`, `mnuMoeda`, `mnuMoedaCotacao`, `mnuPortadores`

**Objetos (9):** `CentroCusto`, `CentroCustoMensagemData`, `CotacaoDolar`, `IndiceFinanceiro`, `IndiceFinanceiroValores`, `Moedas`, `MoedasCotacao`, `Portadores`, `PortadoresRecorrencia`

### Cadastros › Cadastros fiscais (naturezas de operação, tributação, séries) (`cad_fiscais`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (7):** `mnuCSOSN`, `mnuNaturezaOperacao`, `mnuOperacoesFiscais`, `mnuSerieNotaFiscal`, `mnuTabelaImpostos`, `mnuTipoTributacao`, `mnuTributacaoICMS`

**Objetos (14):** `CnsNaturezaOperacao`, `CnsRNTipoTributacao`, `CnsTabelaICM`, `CSOSN`, `FinalidadeTributacao`, `NaturezaOperacao`, `NaturezaOperacaoEmpresa`, `NaturezaOperacaoSerieDocumento`, `SerieNotaFiscal`, `SerieNotaFiscalDispositivosNFE`, `TabelaICM`, `TabelaICMTipoTributacao`, `TabelaImpostos`, `TipoTributacao`

### Cadastros › Transportadores (`cad_transportadores`)

**Rotinas de consulta (decidem a área):** `mnuCnsTransportadores`

**Rotinas (3):** `mnuCnsTransportadores`, `mnuRelTransportadores`, `mnuTransportadores`

**Objetos (3):** `CnsTransportadores`, `RegistroTransportador`, `Transportadores`

### Cadastros › Motoristas e ajudantes (`cad_motoristas`)

**Rotinas de consulta (decidem a área):** `mnuCnsMotoristaAjudante`

**Rotinas (2):** `mnuCnsMotoristaAjudante`, `mnuMotoristaAjudante`

**Objetos (0):** nenhum neste banco

### Cadastros › Veículos (`cad_veiculos`)

**Rotinas de consulta (decidem a área):** nenhuma (vale qualquer rotina da área)

**Rotinas (10):** `mnuCadVeiculos`, `mnuEspecificacoesVeiculo`, `mnuRelEstoqueVeiculos`, `mnuRelVeiculos`, `mnuRelVeiculosCompraVenda`, `mnuRelVeiculosEntrada`, `mnuRelVeiculosVendaCliente`, `mnuVeiculos`, `mnuVeiculosOficina`, `mnuVeiculosRevenda`

**Objetos (20):** `CategoriaVeiculo`, `CilindradaVeiculo`, `CnsCoresVeiculos`, `CnsEspecieVeiculos`, `cnsFusionVeiculo`, `CnsQuadroVendasVeiculos`, `CnsTipoVeiculos`, `CnsVeiculos`, `CorVeiculo`, `MarcaVeiculo`, `ModeloVeiculo`, `MovimentoVeiculo`, `OrdemServicoVeiculo`, `PesagemVeiculo`, `ProdutosVeiculo`, `SecretariaPortariaEntradaVeiculo`, `SituacaoVeiculo`, `TipoVeiculo`, `Veiculos`, `WMSCargaEntradaVeiculo`

### Cadastros › Contratos (`cad_contratos`)

**Rotinas de consulta (decidem a área):** `mnuCnsContratos`

**Rotinas (6):** `mnuCnsContratos`, `mnuContratos`, `mnuContratosReajuste`, `mnuGerarFaturamentoContrato`, `mnuRelContratoCompraVenda`, `mnuTipoContrato`

**Objetos (17):** `CnsContratoAtivo`, `CnsContratoCliente`, `CnsContratos`, `CnsContratosProdutos`, `CnsGerenciamentoContrato`, `CnsGerenciamentoContratoItem`, `Contratos`, `ContratosAnexos`, `ContratosANS`, `ContratosClientes`, `ContratosImoveis`, `ContratosPagamentos`, `ContratosProdutos`, `ContratosTransferencias`, `MotivoCancelamentoContrato`, `TipoContrato`, `TipoContratoANS`

## Áreas bloqueadas por usuário

| CodUsuario | Rotinas liberadas | Áreas bloqueadas |
|---|---|---|
| 1 | 582 | nenhuma |
| 2 | 411 | nenhuma |
| 3 | 449 | nenhuma |
| 4 | 394 | nenhuma |
| 5 | 425 | nenhuma |
| 6 | 443 | nenhuma |
| 7 | 219 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cobrança bancária e boletos, Financeiro › Cheques, Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Comercial › Orçamentos e propostas, Compras › Compras (pedidos, cotações e análises), Estoque › Movimento de estoque, Contabilidade, Pessoal, Cadastros › Clientes e fornecedores (cadastro), Cadastros › Produtos por fornecedor, Cadastros › Vendedores e compradores, Cadastros › Portadores, contas, centros de custo, índices e moedas, Cadastros › Contratos |
| 8 | 258 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cheques, Compras › Compras (pedidos, cotações e análises), Estoque › Movimento de estoque, Contabilidade, Pessoal, Cadastros › Produtos por fornecedor, Cadastros › Vendedores e compradores, Cadastros › Portadores, contas, centros de custo, índices e moedas |
| 9 | 76 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cobrança bancária e boletos, Financeiro › Cheques, Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Comercial › Notas de saída, Comercial › Orçamentos e propostas, Comercial › Comissões, Compras › Notas de entrada, Estoque › Saldo de estoque, Estoque › Lotes e séries, Estoque › Inventário e contagem física, Fiscal › Livros e apuração fiscal, Contabilidade, Pessoal, Cadastros › Clientes e fornecedores (cadastro), Cadastros › Vendedores e compradores, Cadastros › Condições e formas de pagamento, Cadastros › Portadores, contas, centros de custo, índices e moedas, Cadastros › Cadastros fiscais (naturezas de operação, tributação, séries), Cadastros › Transportadores, Cadastros › Veículos, Cadastros › Contratos |
| 10 | 84 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cobrança bancária e boletos, Financeiro › Cheques, Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Comercial › Notas de saída, Comercial › Orçamentos e propostas, Comercial › Comissões, Compras › Notas de entrada, Compras › Compras (pedidos, cotações e análises), Estoque › Saldo de estoque, Estoque › Movimento de estoque, Contabilidade, Pessoal, Cadastros › Clientes e fornecedores (cadastro), Cadastros › Produtos por fornecedor, Cadastros › Produtos (cadastro de mercadorias), Cadastros › Tabelas de preço, preços e custos, Cadastros › Vendedores e compradores, Cadastros › Condições e formas de pagamento, Cadastros › Portadores, contas, centros de custo, índices e moedas, Cadastros › Cadastros fiscais (naturezas de operação, tributação, séries), Cadastros › Contratos |
| 12 | 455 | nenhuma |
| 13 | 399 | nenhuma |
| 14 | 80 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cobrança bancária e boletos, Financeiro › Cheques, Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Comercial › Notas de saída, Comercial › Orçamentos e propostas, Compras › Notas de entrada, Compras › Compras (pedidos, cotações e análises), Estoque › Saldo de estoque, Estoque › Inventário e contagem física, Fiscal › Livros e apuração fiscal, Contabilidade, Pessoal, Cadastros › Clientes e fornecedores (cadastro), Cadastros › Produtos por fornecedor, Cadastros › Produtos (cadastro de mercadorias), Cadastros › Vendedores e compradores, Cadastros › Portadores, contas, centros de custo, índices e moedas, Cadastros › Contratos |
| 15 | 398 | nenhuma |
| 16 | 204 | Financeiro › Cobrança bancária e boletos, Contabilidade, Pessoal, Cadastros › Condições e formas de pagamento, Cadastros › Cadastros fiscais (naturezas de operação, tributação, séries) |
| 17 | 398 | nenhuma |
| 18 | 407 | nenhuma |
| 19 | 231 | Financeiro › Cobrança bancária e boletos, Contabilidade, Pessoal, Cadastros › Condições e formas de pagamento |
| 20 | 218 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cobrança bancária e boletos, Financeiro › Cheques, Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Comercial › Orçamentos e propostas, Compras › Compras (pedidos, cotações e análises), Estoque › Movimento de estoque, Contabilidade, Pessoal, Cadastros › Clientes e fornecedores (cadastro), Cadastros › Produtos por fornecedor, Cadastros › Vendedores e compradores, Cadastros › Portadores, contas, centros de custo, índices e moedas, Cadastros › Contratos |
| 21 | 423 | nenhuma |
| 22 | 433 | nenhuma |
| 23 | 291 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cheques, Compras › Compras (pedidos, cotações e análises), Estoque › Movimento de estoque, Contabilidade, Pessoal, Cadastros › Produtos por fornecedor, Cadastros › Vendedores e compradores, Cadastros › Portadores, contas, centros de custo, índices e moedas |
| 24 | 450 | Comercial › Pedidos de venda, Pessoal, Cadastros › Transportadores, Cadastros › Motoristas e ajudantes, Cadastros › Veículos |
| 25 | 4 | Financeiro › Contas a receber, Financeiro › Contas a pagar, Financeiro › Caixa e bancos, Financeiro › Cobrança bancária e boletos, Financeiro › Cheques, Financeiro › Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Comercial › Notas de saída, Comercial › Orçamentos e propostas, Comercial › Vendas (faturamento e análises), Comercial › Comissões, Compras › Notas de entrada, Compras › Compras (pedidos, cotações e análises), Estoque › Saldo de estoque, Estoque › Movimento de estoque, Estoque › Lotes e séries, Estoque › Inventário e contagem física, Fiscal › Livros e apuração fiscal, Contabilidade, Pessoal, Cadastros › Clientes e fornecedores (cadastro), Cadastros › Produtos (cadastro de mercadorias), Cadastros › Tabelas de preço, preços e custos, Cadastros › Vendedores e compradores, Cadastros › Condições e formas de pagamento, Cadastros › Portadores, contas, centros de custo, índices e moedas, Cadastros › Cadastros fiscais (naturezas de operação, tributação, séries), Cadastros › Transportadores, Cadastros › Contratos |
| 26 | 371 | nenhuma |
| 27 | 371 | nenhuma |
| 28 | 371 | nenhuma |

## Objetos em mais de uma área (19)

- `aPagarDistribFinanceira`: Contas a pagar, Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos)
- `aReceberDistribFinanceira`: Contas a receber, Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos)
- `aReceberProtesto`: Contas a receber, Cobrança bancária e boletos
- `aReceberRemessaCNAB`: Contas a receber, Cobrança bancária e boletos
- `ChequesEmitidos`: Contas a pagar, Cheques
- `ClientesComissaoProduto`: Comissões, Clientes e fornecedores (cadastro)
- `CnsAPagarReceberAPI`: Contas a receber, Contas a pagar
- `CnsDemonstrativoCaixa`: Caixa e bancos, Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos)
- `CnsDemonstrativoEstoque`: Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Saldo de estoque
- `CnsProdutosLote`: Lotes e séries, Produtos (cadastro de mercadorias)
- `CnsProdutosSerie`: Lotes e séries, Produtos (cadastro de mercadorias)
- `CobrancasChequesRecebidos`: Contas a receber, Cheques
- `InventarioSPED`: Inventário e contagem física, Livros e apuração fiscal
- `MovimentoCaixaBancoAPagar`: Contas a pagar, Caixa e bancos
- `MovimentoCaixaBancoAReceber`: Contas a receber, Caixa e bancos
- `NotaEntradaDistribFinanceira`: Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Notas de entrada
- `NotaSaidaDistribFinanceira`: Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Notas de saída
- `PedidoCompraDistribFinanceira`: Resultado e análise financeira (DRE, fluxo de caixa, demonstrativos), Compras (pedidos, cotações e análises)
- `ProdutosLote`: Lotes e séries, Produtos (cadastro de mercadorias)

## Rotinas sem área (205)

Não liberam nem bloqueiam nada. Revise se alguma deveria entrar numa área.

`abaUltimoCusto`, `bdUtilGerFinanceiro`, `CalculoPrecoVendaAbaTabelaEspecial`, `ChqRecExcluir`, `ChqRecGravar`, `ChqRecNovo`, `ChqRecUtilizarCheque`, `CPAlterarValor`, `CPBaixar`, `CPCancelarBaixa`, `CPDescontoProduto`, `CPExcluir`, `CPGravar`, `CPNovo`, `CRAlterarDataHoraBaixa`, `CRAlterarValor`, `CRBaixar`, `CRCancelarBaixa`, `CRExcluir`, `CRGravar`, `CRNovo`, `mnuAjusteAutoIBSCBS`, `mnuBonificacaoCliente`, `mnuCadastroNBS`, `mnuCadastroNCM`, `mnuCadastroSIPA`, `mnuCadastroTIPI`, `mnuCalculoMovimentoPisCofins`, `mnuCartaCorrecao`, `mnuCCe`, `mnuCEP`, `mnuCNAE`, `mnuCNPJServicos`, `mnuCnsAuditoria`, `mnuCnsEquipamentos`, `mnuCnsIntegradaPagarReceber`, `mnuCnsOcorrencias`, `mnuCnsProdutosSaidas`, `mnuCnsServicosEfetuados`, `mnuCnsTabelas`, `mnuCnsVerificarDiferenca`, `mnuConfiguracaoComum`, `mnuConfiguracaoCTe`, `mnuConfiguracaoEmpresa`, `mnuConfiguracaoERP`, `mnuConfiguracaoPalm`, `mnuConfiguracaoSistema`, `mnuControleEntregaManutencao`, `mnuControleEntregaManutencaoAlterar`, `mnuControleEntregaManutencaoChegada`, `mnuControleEntregaManutencaoExcluir`, `mnuControleEntregaSaida`, `mnuControleEntregasEmAberto`, `mnuControleEntregaSemanal`, `mnuDashboard`, `mnuDevolucaoDiscoTacografo`, `mnuEmpresa`, `mnuEmpresaCNAE`, `mnuEquipamentos`, `mnuExportaConfiguracaoProduto`, `mnuExportarAlterdata`, `mnuExportarDadosECF`, `mnuExportarDossie`, `mnuExportarDOT`, `mnuExportarEquifax`, `mnuExportarInventory`, `mnuExportarLeadware`, `mnuExportarNasajon`, `mnuExportarProdutosTXT`, `mnuExportarProjetus`, `mnuExportarProsoft`, `mnuExportarSerasa`, `mnuExportarTabelas`, `mnuExportarTerminalConsulta`, `mnuExportarVCTNeogrid`, `mnuExportarVisualMix`, `mnuExportarZanthus`, `mnuFeriados`, `mnuGaveta`, `mnuGerarArquivoBalanca`, `mnuGerarBonificacao`, `mnuGerarDIFBebidas`, `mnuGerarInformacoesSCI`, `mnuGerarRestituicaoPISCOFINS`, `mnuGerenciamentoDocumentosEletronicos`, `mnuGrupoEmpresa`, `mnuHabilitarBomba`, `mnuImpExpCEOSoftware`, `mnuImpExpOutrosModulos`, `mnuImportacaoAbastecimento`, `mnuImportacaoCTe`, `mnuImportarCEP`, `mnuImportarCNPJSEF`, `mnuImportarTabelaIBPT`, `mnuImportarTabelas`, `mnuInativarOrcamentos`, `mnuIndicadorVenda`, `mnuIndiceFinanceiroValores`, `mnuInutilizarNumeracaoNFe`, `mnuLerTabelaXML`, `mnuLimparOcorrencias`, `mnuLimpezaProdutos`, `mnuLocalEquipamento`, `mnuLocalEstoque`, `mnuLocalRetirada`, `mnuLoginConfiguracao`, `mnuMotivoCancelamento`, `mnuMotivoCorte`, `mnuMotivoDevolucao`, `mnuMotivoVisitaNegativa`, `mnuMovimentoManutencao`, `mnuNotaComplementar`, `mnuNotaComplementarAjusteFornecedor`, `mnuNotaSerieUnica`, `mnuNotasRetencaoImposto`, `mnuNotificacaoApp`, `mnuObservacaoNFS`, `mnuOdometroHorimetro`, `mnuOrigemPedido`, `mnuPlanilhaManutencao`, `mnuProximasManutencoes`, `mnuRecalculoCusto`, `mnuRecalculoCustoMovimentoEstoque`, `mnuRecalculoMovimentoPisCofins`, `mnuRefazerCodCliente`, `mnuRefazerCodProduto`, `mnuRefazerConsultasBD`, `mnuRegioes`, `mnuRegravarCodigoFiscal`, `mnuRelCarregamentos`, `mnuRelCartaCorrecao`, `mnuRelClientePorAtividade`, `mnuRelControleAtivoFixoPermanente`, `mnuRelDespesasEntrega`, `mnuRelDistribuicaoFinanceira`, `mnuRelDiversosClientesCredores`, `mnuRelEnvelopeCorrespondencia`, `mnuRelErrosCadastramentoClientes`, `mnuRelEtiquetaCorrespondencia`, `mnuRelEtiquetaDespacho`, `mnuRelFichaClientesCredores`, `mnuRelFichaIndividualEquipamento`, `mnuRelLoginUsuario`, `mnuRelMapaComercializacaoSIPAG`, `mnuRelMensalPagarReceber`, `mnuRelMovimentoPneus`, `mnuRelPagarReceber`, `mnuRelPlanilhaManutencao`, `mnuRelRelacaoNotasFiscaisPorUF`, `mnuRelRelacaoNotasFiscaisRetencao`, `mnuRelResultadoVendasxCotas`, `mnuRelServicosEfetuados`, `mnuRelTransporte`, `mnuRelTransporteProduto`, `mnuRotinasAuxiliares`, `mnuServicoInspecaoFederal`, `mnuServicos`, `mnuServicosDiversosNFe`, `mnuServicosDiversosNFe2`, `mnuServicosDiversosNFSe`, `mnuServicosEfetuados`, `mnuServicosRJ`, `mnuSituacaoCheque`, `mnuSituacaoCliente`, `mnuTermoAberturaEncerramento`, `mnuTipoAtividade`, `mnuTipoCaminhao`, `mnuTipoCarga`, `mnuTipoCliente`, `mnuTipoCompra`, `mnuTipoDespesa`, `mnuTipoDocumento`, `mnuTipoEquipamento`, `mnuTipoErroCNAB`, `mnuTipoRetornoCNAB`, `mnuTipoSegmento`, `mnuTrocarSenhaUsuario`, `mnuUnidades`, `mnuUsuarios`, `mnuUtilConfiguracoes`, `mnuUtilGerenciamento`, `mnuUtilImportarExportar`, `mnuUtilLoginConfiguracao`, `mnuUtilRecalculos`, `mnuUtilRotinasAuxiliares`, `mnuUtilTrocarSenhaUsuario`, `mnuVerificarCamposNulos`, `mnuVerificarEstruturaBase`, `mnuVerificarEstruturaSimplificada`, `mnuVerificarLancamentos`, `mnuVerificarValorPadrao`, `NFECancelar`, `NFEExcluir`, `NFEGravar`, `NFENovo`, `NFSCancelar`, `NFSCodVendedor`, `NFSConsultarCustos`, `NFSExcluir`, `NFSGravar`, `NFSImprimir`, `NFSNovo`, `plTotaisPagar`, `plTotaisReceber`, `SFTabEFD`
