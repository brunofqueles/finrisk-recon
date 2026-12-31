# Modelo de dados da plataforma RECON

Registro da RECON-18 (30/11/2026): tabelas, chaves, colunas e relacionamentos da Bronze, da Silver, da Gold e dos schemas `ops` e `ground_truth`, a partir das fontes S1 a S4 e das regras do Charter (v2.2). Fecha os itens que o [ADR-0002](adr/0002-medallion-bronze-silver-gold.md), o [ADR-0003](adr/0003-idempotencia-silver-gold.md) e o [`arquitetura.md`](arquitetura.md) deixaram para esta história. Um ADR aceito não é editado (ADR-0000), então os ADRs continuam como estão e este documento registra como cada item em aberto foi fechado.

**Situação:** as decisões da seção 1 foram tomadas com o autor, uma por vez, em 30/11/2026. Parte do desenho já foi executada no `dev` do Databricks, uma história por vez (F1 a F6), e cada registro está em `docs/validation/`. O que depende do comportamento do Free Edition e ainda não foi provado está na seção 10 ("Não verificado"). Os itens marcados **[PREMISSA]** são decisões de laboratório, não fatos de mercado (convenção do Charter).

**Como ler:** a seção 1 traz as decisões e as alternativas descartadas; a seção 2 lista os ajustes feitos ao escrever o modelo, que pedem conferência na revisão do PR; as seções 3 a 8 são o modelo em si; a seção 9 reúne o que mudava no Charter e foi aplicado na versão 2.4 (RECON-75); a seção 10 traz premissas, riscos e itens em aberto.

## 1. Decisões do modelo (30/11/2026)

A pesquisa que motivou as decisões 1.1 a 1.3 (como a conciliação de pagamentos funciona e falha em empresas reais) tem as fontes listadas na seção 11. Onde uma fonte não confirma algo, está escrito.

### 1.1 S3: crédito agregado por pagamento

**Decisão.** O S3 (extrato bancário) traz créditos por pagamento, e não por item. Cada crédito aponta o pagamento da adquirente pelo `payment_reference`, e um pagamento pode ter mais de um crédito. A Gold tem dois níveis: o **item** (S1 × S2, por parcela) e o **pagamento** (soma líquida do S2, mais os ajustes, × soma dos créditos do S3).

**Evidência.** Adyen, PayPal e Nuvei reconciliam o crédito bancário por lote ou pagamento, com o detalhe por transação no relatório da adquirente. Nos manuais brasileiros (Getnet e Alelo) o detalhe está no relatório de vendas e pagamentos. O manual da Getnet declara que não descreve o agrupamento dos créditos em lotes, então que o extrato brasileiro agrupe o crédito por adquirente, bandeira e data é conhecimento geral, **não confirmado** nas fontes abertas.

**Descartado.** Manter o S3 por item, como no Charter 2.2: é mais simples, mas a terceira ponta deixa de treinar o problema real.

### 1.2 Duplicidade × correção (RN-05 × RN-09)

**Problema.** A RN-05 marca como duplicada toda repetição da mesma `transaction_key`. Os eventos do ciclo de vida de uma transação (autorizada, capturada, cancelada) compartilham essa chave e seriam marcados como duplicados. Uma correção legítima (reenvio sinalizado da adquirente) também tem a mesma chave, com conteúdo diferente, e a RN-05 manteria o registro errado.

**Decisão.** A identidade de negócio de cada fonte tem um grão (seção 5.2). Quando chega um registro cujo grão já existe, vale a primeira linha que se aplica:

| # | Situação do registro novo | Resultado |
|---|---|---|
| 0 | Grão nunca visto | `ORIGINAL`, versão 1 |
| 1 | Conteúdo igual ao da versão atual | `DUPLICATE` |
| 2 | Conteúdo diferente da versão atual e com marcador explícito de correção | `CORRECTION`, nova versão (RN-09); a anterior fica preservada |
| 3 | Conteúdo igual ao de uma versão anterior (não a atual), sem marcador | `DUPLICATE` (reentrega atrasada de versão antiga) |
| 4 | Conteúdo diferente de todas as versões, sem marcador | `DUPLICATE` do subtipo `CONFLITO`: mantém a versão atual e fica visível para revisão; o pipeline nunca decide em silêncio |

O único marcador de correção do R1 é o `resend_flag` do S2. S1, S3 e S4 não têm marcador: no S1 o ciclo de vida é grão próprio (tipo de evento e sequência), e o S4 muda por nova vigência (decisão 1.9).

Subtipos de `DUPLICATE` (coluna `duplicate_kind`):

| Subtipo | Quando |
|---|---|
| `REENTREGA` | S1: o mesmo `event_id` chegou de novo em outro arquivo ou posição |
| `REPETICAO` | Conteúdo idêntico com `event_id` diferente (S1) ou em outro arquivo ou posição (S1, S2, S3, S4): a duplicidade de apresentação |
| `ARQUIVO_REPETIDO` | O arquivo inteiro repete o conteúdo de outro arquivo de nome diferente (hash do conteúdo, seção 5.3) |
| `CONFLITO` | Linha 4 da tabela |

Conteúdo é o conjunto das colunas de negócio da fonte, sem identificadores técnicos, metadados de arquivo nem o marcador (seção 5.2, por tabela). Se mais de um subtipo se aplica, vale a ordem `ARQUIVO_REPETIDO`, `REENTREGA`, `REPETICAO`.

**Evidência.** A Cielo traz no registro de pagamento um campo de reenvio (S/N): com "S" o conciliador deve desconsiderar o pagamento enviado antes (comunicado do extrato EDI de março de 2017; o manual completo não foi aberto). Na Alelo, o arquivo de reenvio é idêntico ao do dia e repete os mesmos dados. Caso real de arquivo duplicado: o da Cardnet no Reino Unido, em 2018, segundo a imprensa (arquivo de liquidação de um dia duplicado e o do dia seguinte não enviado).

**Descartado.** (a) RN-05 literal só com o grão corrigido: um reenvio real do S2 viraria "duplicado" e manteria o pagamento errado. (b) O último vence: com chegada fora de ordem, "último" depende da ordem de chegada, e um duplicado ruim sobrescreveria o bom.

**Limite.** O cenário "reenvio sinalizado" entrou no R1 no ponto de controle de 04/12 (D-10, RECON-73), então o caminho de correção passa a ser exercitado. O modelo comporta as colunas sem custo; código e teste desse caminho dependem do cenário.

### 1.3 Identificador do registro de origem

**Decisão.** O `source_record_id` é por localização, igual nas quatro fontes: `sha2` de (caminho relativo do arquivo, `raw_record_hash`, `occurrence_no`), em que `occurrence_no` é a ordem entre as linhas idênticas do mesmo arquivo (1, 2, ...). Não precisa de número de linha, porque linhas idênticas são indistinguíveis entre si. Nasce na Bronze (ADR-0003, regra comum 2) e nunca usa a hora da ingestão nem o identificador da execução. O `event_id` do S1 é atributo de negócio, usado para classificar `REENTREGA`, e não a identidade do registro.

**Efeito.** Reprocessar o mesmo arquivo gera os mesmos ids e não insere nada (RN-11). O mesmo conteúdo em arquivo de outro nome gera ids novos, entra na Silver e é marcado pela decisão 1.2. Um arquivo substituído com o mesmo nome e conteúdo alterado deixa as linhas iguais absorvidas e as alteradas entram, tratadas como correção ou conflito: é uma escolha consciente.

**Descartado.** (a) `event_id` como identidade do S1: o anti-join da Silver absorveria em silêncio a reentrega, que nunca viraria `DUPLICADO` nem apareceria no K7; a Bronze guardaria tudo, mas a Silver e a Gold perderiam a visibilidade, e as fontes teriam regras diferentes. (b) Hash do conteúdo da linha como id: absorveria qualquer cópia em qualquer arquivo e apagaria justamente o que a decisão 1.2 precisa enxergar.

**Premissas.** O leitor de arquivos expõe o caminho do arquivo (não testado, seção 10); um arquivo é lido inteiro dentro de um mesmo micro-lote, o que torna o cálculo da ocorrência estável; o gerador dá nomes únicos por entrega (seção 3).

### 1.4 Ordem de entrega: "primeiro" e "versão mais nova"

**Decisão.** Duas perguntas distintas: qual cópia ou versão vale (deduplicação e correção) e qual é o estado atual da transação (autorizada, capturada, cancelada). A primeira usa a **ordem de entrega**, uma ordem total derivada da fonte: (`reference_date`, `file_sequence`, `source_file`, `occurrence_no`), todas colunas imutáveis. "Primeiro" é o menor nessa ordem; a versão mais nova de um grão é a de maior ordem de entrega entre os registros marcados como correção. A segunda usa o tempo do evento e é regra do Gold (C7 e C8); o modelo só guarda as duas colunas.

**Efeito.** Qualquer reprocessamento, incremental ou reconstrução completa, chega ao mesmo resultado (RN-11). Se um arquivo atrasado muda quem é o primeiro, a Silver acrescenta uma nova revisão (`record_rev`) do registro afetado, sem atualizar nada no lugar (RN-09). A classificação da decisão 1.2 é uma função pura da ordem e do conteúdo do grupo, então reavaliar o grupo sem mudança não grava nada. Nenhuma das nossas fontes tem número de revisão: entre dois envios do mesmo pagamento, o mais novo é o de maior ordem de entrega.

**Descartado.** (a) "Primeiro é o primeiro a entrar na Silver": é simples e nunca revisa, mas a reconstrução completa da Bronze pode escolher outro "primeiro" que o incremental. Para duplicata de conteúdo idêntico isso é irrelevante financeiramente; para `CONFLITO` decide qual valor fica. (b) Tempo do evento: eventos chegam fora de ordem (RN-08), e o "primeiro" mudaria conforme dados futuros chegassem.

**Custo.** A deduplicação deixa de ser um `INSERT` puro e passa a reavaliar os grupos tocados pela chegada, o mesmo padrão que a Gold já usa. Não testado no serverless do Free (seção 10).

### 1.5 Status do item × status do pagamento

**Decisão.** O status do item é o primeiro ponto de quebra, na ordem S1, S2 (item) e S3 (pagamento), com o atributo `break_point` registrando o nível. Se o item quebra no S1 ou no S2, esse é o status, mesmo que o pagamento esteja `CONCILIADO`. Se o item passa, herda o resultado do pagamento: sem crédito após a tolerância, os itens ficam `ATRASADO` (ou `PENDENTE_LIQUIDACAO` dentro do prazo), e cada item conta o próprio valor; com crédito de valor diferente do esperado, os itens ficam `DIVERGENTE_VALOR` com `break_point = S3_PAYMENT`, e a diferença é registrada **só no nível do pagamento**. Crédito sem pagamento correspondente é `ORFAO_CREDITO`, só no nível do pagamento. Os nove status do Charter continuam.

**Efeito nos indicadores.** O K3 soma a diferença no nível em que ela foi observada (um pagamento de R$ 300 com crédito de R$ 299 gera R$ 1 de divergência, não R$ 300 nem R$ 3). O K1 e o K2 ficam conservadores: os itens de um pagamento divergente contam todos como não conciliados, o que reflete o banco, onde um pagamento em aberto fica em aberto inteiro.

**Descartado.** (a) Propagar o status do pagamento a todos os itens com os valores no nível do item: infla o K3, porque o mesmo erro apareceria N vezes. (b) Um décimo status (`PAGAMENTO_DIVERGENTE`): é defensável, mas o `break_point` dá a mesma separação sem mudar a tabela de status.

**Limite.** Desenho nosso: as fontes mostram que a unidade de conciliação bancária é o pagamento, mas não descrevem como atribuir a diferença a itens. A tolerância no nível do pagamento (R$ 0,01 fixo ou escalada pelo número de itens) é regra de Gold e fica para a F5 (RECON-39); parte-se do valor fixo, porque escalar esconderia um erro sistemático de 1 centavo por item.

### 1.6 Catálogo de campos das fontes

**Decisão.** Os campos, grãos e tipos das seções 4 e 5 foram aprovados em bloco. Os pontos de desenho: identificador de negócio (`transaction_key`) separado do técnico (`event_id`); grão do S1 com tipo e sequência do evento (captura parcial ou múltipla); S2 com líquido, taxa, ajustes tipados, status de pagamento, marcador de reenvio, sequência de arquivo e totais de controle; S3 com chave própria do lançamento bancário; dinheiro em `decimal(18,2)`, nunca float. A taxa não é coluna do S2: o `DIVERGENTE_TAXA` compara o `fee_amount` com a taxa esperada (MDR contratado × bruto, arredondado pela RN-02), porque derivar uma taxa efetiva de centavos arredondados geraria falso positivo.

**Correções feitas na revisão do catálogo.** A chave do S3 é o `bank_entry_id` (e não a referência do pagamento, que é o elo N:1: assim um pagamento dividido em dois créditos é possível, e um crédito duplicado aparece como excesso no nível do pagamento). Nenhuma fonte tem número de revisão, então a regra se resume à ordem de entrega (decisão 1.4).

### 1.7 Janela de liquidação

**Decisão.** A janela vem do contrato (S4), nunca fixa no código: `first_settlement_days`, `installment_interval_days` e `day_count` (`BUSINESS` ou `CALENDAR`). Débito: 1 dia útil. Crédito: 30 e 30, em dias corridos, rolando para o próximo dia útil (RN-03). QA e PROD usam os valores do Charter; o DEV usa um perfil comprimido, para que um teste de crédito parcelado precise de uma semana de dados, e não de três meses. O número máximo de parcelas é parâmetro do gerador, com o valor padrão decidido na C10 (RECON-52). Fecha o item "janela de liquidação" do `arquitetura.md`.

**Motivo.** Com 30 dias de histórico de vendas, o crédito à vista só liquida a partir do dia 31 e as parcelas 2 em diante a partir do dia 61; sem tratar isso, a C10 não testa crédito conciliado.

**Descartado.** (a) Valores literais em todos os ambientes: cada teste de crédito parcelado exigiria 30 ou mais dias de referência gerados e processados, com a cota diária de compute nunca testada (V-05) e 5 horas por dia de capacidade. (b) Só débito e crédito à vista no R1: é mudança de escopo (D-10), e o Charter lista o parcelado entre os produtos do MVP.

**Limites.** O perfil comprimido muda as proporções: com intervalo menor que a janela de eventos tardios (7 dias, RN-08), um evento tardio pode chegar depois da liquidação (o item aparece como `ORFAO_LIQUIDACAO` e é reaberto), e os testes da C7 e da C10 precisam rodar nos dois perfis. Os valores do DEV são placeholder; a F1 (RECON-35) define.

### 1.8 Tabela de execuções (`ops.executions`)

**Decisão.** O grão fica fixo agora e é preenchido em duas etapas: uma tabela append-only com uma linha por (tarefa × tabela de destino × fase), em que cada tarefa do job (geração, Bronze, Silver e Gold) grava `STARTED` ao começar e `FINISHED` (`SUCCESS` ou `FAILED`) ao terminar. Uma tarefa que morre sem terminar deixa um `STARTED` sem par, e isso conta como falha no SLO-04; gravar só no fim deixaria um ponto cego. A F6 (RECON-40) grava o subconjunto de identificação, tempo e status; a O1 (RECON-58) preenche contagens, bytes e duração por tabela e acrescenta duas colunas no fim, `attempt` e `duration_ms`. O critério de aceite 12 supunha o esquema fixo; o grão e as colunas de contagem não mudam, e as duas novas entram porque o serverless refaz sozinho a tarefa que falha (achado da F6) e o SLO-04 precisa distinguir as tentativas.

**Medidas que não vêm da `ops`.** O SLO-01 (frescor do streaming) sai da própria Bronze (`ingested_at − source_file_modified_at`). O K8 (tempo de detecção) sai de colunas dos dados (`trigger_ingested_at` e `status_assigned_at` na Gold).

**Descartado.** Uma linha por execução do job, gravada por uma tarefa final: não dá linhas nem bytes por tabela nem o SLO-03, a O1 teria de redefinir o esquema, e a tarefa final não grava nada se o job quebrar antes dela.

### 1.9 S4: formato e vigência

**Decisão.** O S4 é CSV, pelo mesmo caminho das outras fontes (Volume `s4_cadastros`, Bronze em texto cru, Silver tipada). Uma fonte já tipada em Delta tornaria a Bronze uma cópia, contra o texto cru do ADR-0002, e nenhum cenário do R1 precisa dessa variante: o Charter 2.3 passa a dizer "CSV". Toda linha do S4 tem `effective_from`, e o fim da vigência é **derivado** da linha seguinte do mesmo grão: gravar um `valid_to` mudaria o conteúdo de uma linha antiga e cairia em `CONFLITO` na decisão 1.2. O S4 chega como carga inicial mais mudanças (o Charter já diz "carga e atualização"): um snapshot diário completo marcaria como `DUPLICATE` toda linha inalterada, todo dia, e poluiria o K7. O contrato aplicável a uma captura é a linha com o maior `effective_from` menor ou igual à data da captura (RN-02).

**Lacuna do Charter, não decidida aqui.** Uma transação capturada de um lojista sem contrato vigente na data da captura não tem status, porque o valor esperado não pode ser calculado. Fica registrada para o Charter 2.3; o gerador "sem falha" da F1 não a produz, e o tratamento pode ser decidido na C2 (RECON-44).

## 2. Ajustes feitos ao escrever o modelo (a conferir na revisão do PR)

Pontos em que a escrita exigiu detalhar ou corrigir o que foi decidido na conversa. Os itens 1, 2 e 4 mudam ou refinam algo que já estava escrito.

1. **`is_current` não é coluna física.** O ADR-0002 expõe a versão atual por view ou filtro, e uma coluna física exigiria atualizar a linha anterior. A lista de colunas comuns aprovada com o catálogo (decisão 1.6) incluía `is_current`; no modelo isso vira a view `<tabela>_current` (seção 5.1).
2. **A Bronze guarda a linha crua (`raw_line`) também nas fontes CSV**, e não um campo por coluna. O S2 e o S3 têm cabeçalho, detalhe e rodapé com layouts diferentes, e a identidade da decisão 1.3 usa a linha crua. Isso refina a frase do ADR-0002 "cada campo entra como texto", que não é editado; a Silver interpreta a linha pelo tipo de registro.
3. **`source_record_id` nasce na Bronze**, como pede o ADR-0003 (regra comum 2), e a Silver o herda.
4. **`DUPLICADO` é status de registro repetido, não de item.** A Gold tem uma linha por item e o item mantido segue com o status da conciliação; os repetidos ficam em `gold.duplicate_records` (seção 6.4), de onde saem o K7 e a quebra por subtipo.
5. **`payment_reference` é obrigatório no S3**: a ausência vai para a quarentena (RN-10). Na prática bancária a referência vem em texto livre e precisa ser extraída; isso fica para o R2.
6. **O S3 ganha `record_type`** (`H`, `E` e `T`), como o S2, porque tem cabeçalho e rodapé.
7. **Um ajuste do S2 sem transação de origem** (por exemplo, débito de serviço) usa o `payment_id` no lugar da `transaction_key` no grão, para que dois ajustes desses não colidam.
8. **Cabeçalho, rodapé e hash de arquivo ficam numa única `silver.file_registry`**, em vez de uma tabela de controle por fonte (seção 5.3).
9. **A precedência da decisão 1.2 (linhas 1 a 4)** detalha a regra aprovada para fechar dois casos que ela deixava ambíguos: a reentrega atrasada de uma versão antiga (sequência A, B, A) e o conteúdo novo sem marcador (linha 4). Também fixa a precedência entre os subtipos de duplicidade.
10. **O `event_time` entra no conteúdo do S1** para efeito de duplicidade: o mesmo fato com horário diferente cai em `CONFLITO` e fica visível, em vez de ser absorvido. É a escolha conservadora e vale revisar quando houver dados.

## 3. Convenções

- **Idioma (D-04):** documentação em português; schemas, tabelas, colunas e domínios de valores em inglês. Exceções, por serem vocabulário do negócio: os nove status do Charter e os subtipos de duplicidade `REENTREGA`, `REPETICAO`, `ARQUIVO_REPETIDO` e `CONFLITO`.
- **Nomes:** `snake_case`. Os schemas são os do `arquitetura.md` (`landing`, `bronze`, `silver`, `gold`, `ops` e `ground_truth`), iguais nos três catálogos; só o catálogo muda por ambiente.
- **Tipos:** valor monetário em `decimal(18,2)`, nunca float; datas em `date`; instantes em `timestamp`, em UTC **[PREMISSA]**; identificadores em texto; marcadores em `boolean`. Na Bronze os campos da fonte entram como texto.
- **Hash:** `sha2(..., 256)` em hexadecimal, sobre os valores unidos por `|`, com nulo tratado como texto vazio.
- **`transaction_key` (RN-01):** hash de (`merchant_id`, `nsu`, `authorization_code`), derivado na Silver.
- **Nome de arquivo no `landing` [PREMISSA]:** `<fonte>_<AAAAMMDD>_<NNNNNN>.<extensão>` (por exemplo `s2_20261130_000001.csv`); no S4, `s4_<entidade>_<AAAAMMDD>_<NNNNNN>.csv`. `AAAAMMDD` é a data de referência e `NNNNNN` é a sequência do arquivo, por fonte e data de referência, a partir de 1. A convenção será formalizada no contrato de dados (G1, RECON-53), porque a ordem de entrega (decisão 1.4) depende dela.
- **Formato dos arquivos [PREMISSA]:** S1 em JSON Lines (um evento por linha); S2 e S3 em CSV com cabeçalho (`H`), detalhes e rodapé (`T`) na própria sequência de linhas; S4 em CSV com linha de nomes de colunas. O separador, o ponto decimal e a codificação ficam no contrato de dados.

## 4. Bronze

Uma tabela por fonte (por entidade no S4), append-only (RN-09), sem validar, converter tipos nem remover repetições. Toda linha do arquivo entra, inclusive cabeçalho, rodapé e a linha de nomes de colunas do S4.

| Tabela | Fonte | Conteúdo |
|---|---|---|
| `bronze.s1_gateway_events` | S1 | um evento JSON por linha, em streaming (`Trigger.AvailableNow`, checkpoint em `ops`, ADR-0005) |
| `bronze.s2_settlement_lines` | S2 | todas as linhas dos arquivos de liquidação (`H`, `I`, `A` e `T`) |
| `bronze.s3_bank_entries` | S3 | todas as linhas dos extratos (`H`, `E` e `T`) |
| `bronze.s4_merchants` | S4 | linhas de lojistas |
| `bronze.s4_contracts` | S4 | linhas de contratos comerciais |
| `bronze.s4_calendar` | S4 | linhas do calendário de dias úteis |

**Colunas comuns a todas as tabelas da Bronze:**

| Coluna | Tipo | Descrição |
|---|---|---|
| `source_record_id` | string | identidade do registro (decisão 1.3) |
| `source_file` | string | caminho do arquivo, relativo ao Volume da fonte |
| `source_file_modified_at` | timestamp | data de modificação do arquivo; base do SLO-01 |
| `raw_line` | string | S1: o JSON da linha; CSV: a linha inteira, como chegou |
| `raw_record_hash` | string | hash de `raw_line` |
| `occurrence_no` | int | ordem entre as linhas idênticas do mesmo arquivo, a partir de 1 |
| `ingested_at` | timestamp | hora da ingestão |
| `ingest_run_id` | string | identificador da execução de ingestão; metadado, nunca entra em identidade |

A Bronze não tem colunas de negócio: a interpretação da linha (tipo de registro, campos e tipos) é da Silver. Isso mantém o valor original disponível para a quarentena (RN-10) e permite reconstruir a Silver e a Gold.

## 5. Silver

A Silver interpreta a linha crua, converte os tipos, valida (RN-10), classifica duplicidade e correção (decisão 1.2) e só acrescenta linhas (RN-09 e ADR-0002).

### 5.1 Colunas de controle e versões

Toda tabela de negócio da Silver tem estas colunas, além das colunas da fonte:

| Coluna | Tipo | Descrição |
|---|---|---|
| `source_record_id` | string | herdado da Bronze |
| `record_rev` | int | revisão da classificação deste registro, a partir de 1 |
| `business_key` | string | hash das colunas do grão da tabela (seção 5.2) |
| `reference_date` | date | data de referência, lida do nome do arquivo |
| `file_sequence` | int | sequência do arquivo, lida do nome |
| `source_file` | string | herdado da Bronze |
| `occurrence_no` | int | herdado da Bronze |
| `content_hash` | string | hash das colunas de conteúdo da tabela (seção 5.2) |
| `record_role` | string | `ORIGINAL`, `CORRECTION` ou `DUPLICATE` |
| `duplicate_kind` | string | `REENTREGA`, `REPETICAO`, `ARQUIVO_REPETIDO` ou `CONFLITO`; nulo se o papel não é `DUPLICATE` |
| `key_version_no` | int | versão do fato de negócio que o registro carrega (`ORIGINAL` é 1) ou repete (`DUPLICATE`) |
| `related_source_record_id` | string | `DUPLICATE`: o registro mantido que ele repete; `CORRECTION`: a versão que ele substitui |
| `version_effective_at` | timestamp | quando a linha foi acrescentada (a "data de vigência" do ADR-0002); não entra no hash do resultado da Gold |
| `silver_run_id` | string | identificador da execução da Silver |

**Regras**

- A chave de uma linha é (`source_record_id`, `record_rev`). Só se acrescenta uma nova `record_rev` quando a classificação do registro (papel, subtipo, versão ou relacionado) muda, o que acontece quando um arquivo atrasado altera a ordem de entrega do grupo (decisão 1.4). Reprocessar a mesma Bronze não grava nada.
- A ordem de entrega é (`reference_date`, `file_sequence`, `source_file`, `occurrence_no`).
- **Versão atual:** a view `silver.<tabela>_current` devolve, por `business_key`, o registro de papel `ORIGINAL` ou `CORRECTION` de maior `key_version_no`, na última `record_rev`. Registros `DUPLICATE` ficam fora da view e visíveis na tabela. A Gold lê as views `_current`.
- Registro inválido não entra nas tabelas de negócio: vai para a quarentena (seção 5.4).
- O S4 não tem papel `CORRECTION`: uma mudança de contrato é uma linha nova com outro `effective_from` (decisão 1.9).

### 5.2 Tabelas de negócio

Em cada tabela, o **grão** define o `business_key` e o **conteúdo** define o `content_hash`. O marcador de correção não faz parte do conteúdo.

#### `silver.s1_events`

| Coluna | Tipo | Descrição |
|---|---|---|
| `event_id` | string | identificador técnico do evento |
| `merchant_id`, `nsu`, `authorization_code` | string | componentes da chave de negócio |
| `transaction_key` | string | derivada (RN-01) |
| `event_type` | string | `AUTHORIZED`, `CAPTURED`, `CANCELLED` ou `REFUNDED` |
| `event_seq` | int | ordem dentro de (chave, tipo), a partir de 1: captura parcial ou múltipla, cancelamento parcial |
| `event_time` | timestamp | hora do evento, em UTC |
| `amount` | decimal(18,2) | valor do evento, positivo |
| `product` | string | `DEBIT`, `CREDIT_CASH` ou `CREDIT_INSTALLMENT` |
| `brand` | string | lista curta no contrato de dados (G1) |
| `installments` | int | 1 no débito e no crédito à vista |

- Grão: `transaction_key`, `event_type`, `event_seq`.
- Conteúdo: `amount`, `event_time`, `product`, `brand`, `installments`.
- Marcador de correção: nenhum.

#### `silver.s2_settlement_lines`

Guarda os registros `I` (item) e `A` (ajuste). O cabeçalho e o rodapé vão para a `silver.file_registry`.

| Coluna | Tipo | Descrição |
|---|---|---|
| `record_type` | string | `I` item, `A` ajuste |
| `payment_id` | string | referência do pagamento, que liga o item ao S3 |
| `merchant_id`, `nsu`, `authorization_code`, `transaction_key` | string | nulos em ajuste sem transação de origem |
| `installment_number` | int | parcela, a partir de 1; nulo em ajuste sem transação de origem |
| `adjustment_type` | string | só em `A`: `CANCELLATION` ou `DEBIT_COMPENSATION` (chargeback fica no R3) |
| `adjustment_seq` | int | só em `A`, a partir de 1 |
| `gross_amount` | decimal(18,2) | só em `I` |
| `fee_amount` | decimal(18,2) | só em `I`; taxa (MDR) cobrada em valor |
| `net_amount` | decimal(18,2) | com sinal: em `I`, bruto menos taxa; em `A`, o efeito no pagamento (débito é negativo) |
| `payment_date` | date | data de pagamento informada pela adquirente |
| `payment_status` | string | `SCHEDULED`, `PAID` ou `POSTPONED` |
| `resend_flag` | boolean | marcador de reenvio de pagamento (`S` na fonte) |

- Grão: (`transaction_key`, ou `PAYMENT:` mais o `payment_id` quando o ajuste não tem transação), `installment_number`, `record_type`, `adjustment_type`, `adjustment_seq`. Nulos entram como texto vazio.
- Conteúdo: `payment_id`, `gross_amount`, `fee_amount`, `net_amount`, `payment_date`, `payment_status`.
- Marcador de correção: `resend_flag = true`.
- Regra de qualidade (RN-10, valores incoerentes): em `I`, `net_amount = gross_amount − fee_amount`.
- O domínio de `payment_status` e de `adjustment_type` é pequeno de propósito e cresce por cenário **[PREMISSA]**: não foi possível conferir os códigos reais de nenhuma adquirente.

#### `silver.s3_bank_entries`

Guarda os registros `E` (lançamento). O cabeçalho e o rodapé vão para a `silver.file_registry`.

| Coluna | Tipo | Descrição |
|---|---|---|
| `bank_entry_id` | string | identificador do lançamento no banco |
| `entry_date` | date | data do lançamento |
| `amount` | decimal(18,2) | com sinal: crédito positivo |
| `payment_reference` | string | pagamento do S2 a que o crédito se refere; obrigatório |
| `description` | string | texto livre, informativo |

- Grão: `bank_entry_id`. Conteúdo: `entry_date`, `amount`, `payment_reference`, `description`. Marcador de correção: nenhum.

#### `silver.s4_merchants`

| Coluna | Tipo | Descrição |
|---|---|---|
| `merchant_id` | string | |
| `merchant_name` | string | |
| `status` | string | `ACTIVE` ou `INACTIVE` |
| `effective_from` | date | início da vigência desta linha |

- Grão: `merchant_id`, `effective_from`. Conteúdo: `merchant_name`, `status`.

#### `silver.s4_contracts`

| Coluna | Tipo | Descrição |
|---|---|---|
| `merchant_id` | string | |
| `product` | string | `DEBIT`, `CREDIT_CASH` ou `CREDIT_INSTALLMENT` |
| `brand` | string | |
| `installments_from`, `installments_to` | int | faixa de parcelas a que o MDR se aplica |
| `mdr_rate` | decimal(9,6) | MDR contratado, como fração (0,023900 é 2,39%) |
| `first_settlement_days` | int | prazo da primeira liquidação |
| `installment_interval_days` | int | intervalo entre parcelas; nulo no débito e no crédito à vista |
| `day_count` | string | `BUSINESS` ou `CALENDAR` |
| `effective_from` | date | início da vigência desta linha |

- Grão: `merchant_id`, `product`, `brand`, `installments_from`, `effective_from`. Conteúdo: `installments_to`, `mdr_rate`, `first_settlement_days`, `installment_interval_days`, `day_count`.
- A view `silver.s4_contracts_effective` acrescenta `effective_to`, derivado do `effective_from` da linha seguinte do mesmo (`merchant_id`, `product`, `brand`, `installments_from`).

#### `silver.s4_calendar`

| Coluna | Tipo | Descrição |
|---|---|---|
| `calendar_date` | date | |
| `is_business_day` | boolean | |
| `holiday_name` | string | opcional |

- Grão: `calendar_date`. Conteúdo: `is_business_day`, `holiday_name`.

### 5.3 `silver.file_registry`

Uma linha por arquivo ingerido (grão: `bronze_table`, `source_file`), só com fatos imutáveis: a relação entre arquivos (por exemplo, quem repete quem) é calculada na leitura, para a tabela continuar append-only.

| Coluna | Tipo | Descrição |
|---|---|---|
| `bronze_table` | string | tabela da Bronze de origem |
| `source_file` | string | caminho relativo do arquivo |
| `reference_date` | date | do nome do arquivo |
| `file_sequence` | int | do nome do arquivo |
| `file_content_hash` | string | hash da lista ordenada dos `raw_record_hash` dos registros de detalhe (sem `H` e `T`); detecta `ARQUIVO_REPETIDO` mesmo com cabeçalho diferente |
| `detail_record_count` | int | registros de detalhe lidos |
| `detail_total_amount` | decimal(18,2) | S2: soma de `net_amount`; S3: soma de `amount`; nulo no S1 e no S4 |
| `header_reference_date`, `header_file_sequence` | date, int | lidos do cabeçalho (S2 e S3); nulos nas demais fontes |
| `trailer_record_count` | int | lido do rodapé (S2 e S3) |
| `trailer_total_amount` | decimal(18,2) | lido do rodapé (S2 e S3) |
| `control_totals_match` | boolean | contagem e soma do rodapé batem com o detalhe |
| `first_ingested_at` | timestamp | |
| `silver_run_id` | string | |

Sinais de completude derivados dela, que alimentam as regras de qualidade (E9): dia útil sem arquivo no S2 ou no S3 (cruzando com `silver.s4_calendar`); buraco em `file_sequence` dentro de uma data; `control_totals_match` falso (arquivo truncado); cabeçalho diferente do nome do arquivo; `file_content_hash` repetido.

### 5.4 `silver.quarantine`

Uma tabela para as quatro fontes (RN-10). O registro quarentenado mantém o valor original e o motivo, e não interrompe o pipeline.

| Coluna | Tipo | Descrição |
|---|---|---|
| `bronze_table` | string | origem |
| `source_record_id` | string | |
| `source_file` | string | |
| `reference_date` | date | |
| `raw_line` | string | valor original |
| `reason_code` | string | `SCHEMA_INVALID`, `REQUIRED_FIELD_NULL`, `TYPE_CAST_FAILED`, `DOMAIN_VIOLATION` ou `INCONSISTENT_VALUES` |
| `reason_detail` | string | campo e valor que falharam |
| `rule_id` | string | regra do contrato de dados, quando houver |
| `quarantined_at` | timestamp | |
| `silver_run_id` | string | |

Os códigos de motivo são os iniciais e serão refinados pelos contratos de dados (G1 e G2). O SLO-03 (quarentena até 1% do volume) sai desta tabela contra as linhas lidas.

## 6. Gold

A Gold é a conciliação 3 vias em dois níveis (decisões 1.1 e 1.5). Lê as views `_current` da Silver, e o dashboard lê a Gold.

### 6.1 `gold.item_reconciliation`

Uma linha por item de liquidação, ou seja, por parcela. Grão: `transaction_key`, `installment_number`.

| Coluna | Tipo | Descrição |
|---|---|---|
| `transaction_key` | string | chave da transação (RN-01) |
| `installment_number` | int | parcela |
| `merchant_id`, `product`, `brand` | string | do S1 |
| `installments_total` | int | do S1 |
| `capture_date` | date | data da captura |
| `contract_effective_from` | date | vigência do contrato usado no cálculo, para rastrear o valor esperado |
| `expected_gross_amount`, `expected_fee_amount`, `expected_net_amount` | decimal(18,2) | valor esperado (RN-02) |
| `expected_payment_date` | date | data esperada de liquidação (RN-03); nula se `CANCELADO` |
| `s2_gross_amount`, `s2_fee_amount`, `s2_net_amount` | decimal(18,2) | o que a adquirente informou para o item (versão atual) |
| `s2_adjustments_amount` | decimal(18,2) | soma dos ajustes do S2 ligados ao item |
| `s2_payment_date` | date | data de pagamento informada |
| `s2_payment_status` | string | `SCHEDULED`, `PAID` ou `POSTPONED` |
| `payment_id` | string | pagamento a que o item pertence; nulo se o item não está no S2 |
| `credit_date` | date | data do último crédito do pagamento no S3 |
| `status` | string | um dos status da seção 6.3 |
| `break_point` | string | `S1`, `S2_ITEM` ou `S3_PAYMENT`; nulo em `CONCILIADO` e `PENDENTE_LIQUIDACAO` |
| `difference_amount` | decimal(18,2) | diferença no nível do item (`s2_net_amount` menos esperado); nula quando a quebra é do pagamento |
| `delay_business_days` | int | dias úteis entre `expected_payment_date` e `credit_date` (K6) |
| `duplicate_count` | int | registros repetidos ligados ao item na Silver |
| `status_as_of_date` | date | data de referência da avaliação que atribuiu o resultado atual |
| `status_assigned_at` | timestamp | quando o resultado atual foi gravado (K8) |
| `trigger_ingested_at` | timestamp | maior `ingested_at` entre os registros da Bronze que originaram o resultado (K8) |
| `result_hash` | string | hash das colunas de resultado |

### 6.2 `gold.payment_reconciliation`

Uma linha por pagamento. Grão: `payment_id`. Supõe-se **[PREMISSA]** que um pagamento pertence a um só lojista.

| Coluna | Tipo | Descrição |
|---|---|---|
| `payment_id` | string | do S2, ou o `payment_reference` do crédito quando o pagamento não existe no S2 |
| `merchant_id` | string | nulo se o pagamento não existe no S2 |
| `expected_payment_date` | date | `payment_date` informada no S2 (versão atual) |
| `item_count` | int | itens do S2 no pagamento |
| `s2_items_net_amount` | decimal(18,2) | soma do líquido dos itens |
| `s2_adjustments_amount` | decimal(18,2) | soma dos ajustes, com sinal |
| `s2_payment_net_amount` | decimal(18,2) | itens mais ajustes: o que o banco deveria creditar |
| `s3_credit_count` | int | créditos que apontam para o pagamento |
| `s3_credited_amount` | decimal(18,2) | soma dos créditos |
| `s3_first_credit_date`, `s3_last_credit_date` | date | |
| `difference_amount` | decimal(18,2) | `s3_credited_amount` menos `s2_payment_net_amount` |
| `status` | string | `CONCILIADO`, `PENDENTE_LIQUIDACAO`, `DIVERGENTE_VALOR`, `ATRASADO` ou `ORFAO_CREDITO` |
| `status_as_of_date`, `status_assigned_at`, `trigger_ingested_at`, `result_hash` | | como na tabela de itens |

### 6.3 Status e ponto de quebra

O item é classificado pelo primeiro ponto de quebra, na ordem `S1`, `S2_ITEM` e `S3_PAYMENT`. As condições são um resumo: as regras completas e a tolerância ficam nas histórias de Gold (F5 e fatias C).

| Status | Nível | `break_point` | Condição |
|---|---|---|---|
| `CONCILIADO` | item | nulo | S1 capturado, S2 bate com o esperado (RN-04) e o pagamento está `CONCILIADO` |
| `PENDENTE_LIQUIDACAO` | item e pagamento | nulo | ainda dentro do prazo: a data esperada mais a tolerância (RN-06) não passou |
| `DIVERGENTE_VALOR` | item | `S2_ITEM` | valor bruto ou líquido do S2 diferente do esperado |
| `DIVERGENTE_VALOR` | item e pagamento | `S3_PAYMENT` | soma dos créditos diferente do líquido do pagamento; os itens herdam e a diferença fica só no pagamento |
| `DIVERGENTE_TAXA` | item | `S2_ITEM` | `fee_amount` do S2 diferente da taxa esperada |
| `ATRASADO` | item | `S2_ITEM` | item esperado e não informado no S2 depois da tolerância |
| `ATRASADO` | item e pagamento | `S3_PAYMENT` | pagamento informado no S2 e sem crédito no S3 depois da tolerância; todos os itens herdam |
| `ORFAO_LIQUIDACAO` | item | `S2_ITEM` | item no S2 sem captura no S1 |
| `ORFAO_CREDITO` | pagamento | `S3_PAYMENT` | crédito sem pagamento correspondente no S2; não tem itens |
| `CANCELADO` | item | `S1` | cancelamento total antes da liquidação (RN-07); o cancelamento parcial só reduz o valor esperado |

### 6.4 `gold.duplicate_records`

`DUPLICADO` é o status de um registro repetido, não de um item (seção 2, item 4): o item mantido segue com o status da conciliação. Esta tabela, ou view (a C1, RECON-43, decide), tem uma linha por registro `DUPLICATE` na versão atual de cada fonte e alimenta o K7 e a quebra por subtipo.

| Coluna | Tipo | Descrição |
|---|---|---|
| `bronze_table` | string | fonte do registro |
| `business_key` | string | grão repetido |
| `source_record_id` | string | o registro repetido |
| `related_source_record_id` | string | o registro mantido |
| `duplicate_kind` | string | `REENTREGA`, `REPETICAO`, `ARQUIVO_REPETIDO` ou `CONFLITO` |
| `amount` | decimal(18,2) | valor do registro, para medir o valor em risco; nulo no S4 |
| `reference_date` | date | do arquivo do registro repetido |
| `status` | string | sempre `DUPLICADO` |

### 6.5 Escrita

Pelo ADR-0003, a Gold é gravada por `MERGE` pela chave do item (e do pagamento), atualizando só quando o `result_hash` muda e inserindo o item novo. O `result_hash` cobre as colunas de resultado e deixa de fora os metadados da execução (`status_as_of_date`, `status_assigned_at`, `trigger_ingested_at` e o próprio hash). A data de referência é parâmetro da execução, nunca `current_date()`.

## 7. Schemas `ops` e `ground_truth`

### 7.1 `ops.executions`

Append-only, com uma linha por (tarefa × tabela de destino × fase) (decisão 1.8). Tarefas que não gravam em tabela (por exemplo, a geração) têm `target_table` nulo.

Na F6 (RECON-40), a `init_landing` cria a tabela e as 5 tarefas de dados gravam (`generate_debit`, `ingest_s4`, `ingest_s1`, `ingest_s2_s3` e `build_gold`); `smoke` e `init_landing` não gravam. O runner grava `STARTED` e `FINISHED` com uma linha por tabela declarada para a tarefa. `source` é nulo na geração e na Gold.

Na O1 (RECON-58), cada tarefa de dados devolve o que mediu de cada tabela, e o `FINISHED` com `SUCCESS` grava isso. O `STARTED` continua gravado antes da tarefa, sem medidas, para que um `STARTED` sem par continue contando como falha.

**O que cada etapa conta** (`rows_read`, `rows_written` e `rows_duplicate`):

| Etapa | `rows_read` | `rows_written` | `rows_duplicate` |
|---|---|---|---|
| Geração | nulo | nulo | nulo |
| Bronze | linhas de todos os arquivos que estão no Volume, não só os novos, com cabeçalho e rodapé (o número cresce a cada dia; o volume novo do dia é `rows_written`); nulo no S1, porque o stream não devolve quantas linhas leu | linhas novas gravadas | nulo |
| Silver | registros da Bronze que ainda não estavam na Silver, sem cabeçalho nem rodapé | linhas acrescentadas (registros novos e novas revisões) | linhas acrescentadas com `record_role = DUPLICATE` |
| Gold | itens (na `item_reconciliation`) ou pagamentos (na `payment_reconciliation`) avaliados | inseridos mais atualizados pelo `MERGE` | nulo |

- `rows_quarantined` fica nula até a quarentena existir (C2, RECON-44).
- `table_size_bytes` é o tamanho da tabela depois da tarefa (`sizeInBytes` do `DESCRIBE DETAIL`), gravado só em `FINISHED` com `SUCCESS`. É nulo na geração, que não grava em tabela. Se a medição falhar, grava nulo e a tarefa avisa na saída, sem falhar: o tamanho não é o resultado da tarefa. Não é o tamanho do que a tarefa gravou, e sim o da tabela inteira. Verificado em 30/12/2026 dentro do job serverless do `dev`, com uma ressalva: o Delta roda um `OPTIMIZE` automático logo depois do commit, e o valor lido nessa execução já era o da tabela otimizada; se a leitura vier antes, o tamanho será o anterior (registro em `docs/validation/recon-58-tabela-de-execucoes-completa.md`).
- `duration_ms` é o tempo que a tarefa levou para aquela tabela, em milissegundos, e só aparece no `FINISHED`. Na Gold a avaliação é uma só e serve às duas tabelas, então o tempo dela entra na `item_reconciliation`. Na geração é o passo inteiro. No `FAILED` é o tempo desde o começo da tarefa, sem contagens nem tamanho.
- O SLO-02 continua saindo dos `event_ts`: o `STARTED` é gravado antes da tarefa e não mudou.

**Tentativas.** O serverless refaz sozinho a tarefa que falha (auto-otimização, ligada por padrão) com o mesmo `job_run_id`, então o mesmo (execução, tarefa, tabela, fase) pode aparecer mais de uma vez. A coluna `attempt` as distingue: o gravador a conta no `STARTED`, como 1 mais a maior tentativa já gravada para o mesmo `job_run_id` e a mesma `task_key`, e todas as linhas da tentativa levam o mesmo número. Sem `job_run_id` (execução manual) ela fica nula. Se o gravador não conseguir ler a tabela para contar, a tarefa não roda (a mesma regra da F6 para o `STARTED`).

**Tabela que já existe.** As linhas gravadas antes da RECON-58 ficam com `attempt` e `duration_ms` nulos. A `init_landing` acrescenta as duas colunas à tabela já criada (`ALTER TABLE … ADD COLUMNS`) e para com erro se as colunas dela não forem o começo das do modelo, porque a gravação é por posição. A migração foi provada na tabela Delta do `dev` em 30/12/2026.

| Coluna | Tipo | Descrição |
|---|---|---|
| `job_id`, `job_run_id` | string | permitem juntar com `system.billing` e `system.lakeflow` (V-09) |
| `task_key` | string | tarefa do job |
| `stage` | string | `GENERATION`, `BRONZE`, `SILVER` ou `GOLD` |
| `source` | string | `S1` a `S4`; nulo na Gold |
| `target_table` | string | `schema.tabela`, sem o catálogo |
| `reference_date` | date | data de referência da execução |
| `phase` | string | `STARTED` ou `FINISHED` |
| `status` | string | `SUCCESS` ou `FAILED`; nulo em `STARTED` |
| `event_ts` | timestamp | |
| `rows_read`, `rows_written`, `rows_duplicate` | bigint | o que cada etapa conta está na tabela acima; só em `FINISHED` com `SUCCESS` |
| `rows_quarantined` | bigint | nulo até a RECON-44 |
| `table_size_bytes` | bigint | tamanho da tabela depois da tarefa; só em `FINISHED` com `SUCCESS` |
| `error_message` | string | truncado |
| `attempt` | bigint | tentativa da tarefa nesta execução do job; nulo sem `job_run_id` e nas linhas anteriores à RECON-58 |
| `duration_ms` | bigint | tempo da tarefa para a tabela; só em `FINISHED` |

| Indicador | De onde sai |
|---|---|
| SLO-01 (frescor do streaming) | Bronze: `ingested_at − source_file_modified_at` |
| SLO-02 (duração do job) | `ops.executions`: do primeiro `STARTED` ao último `FINISHED` da execução, retentativas incluídas |
| SLO-03 (quarentena até 1%) | `ops.executions` e `silver.quarantine`: `rows_quarantined ÷ rows_read` nas tarefas da Silver, a partir da RECON-44 (até lá `rows_quarantined` é nula) |
| SLO-04 (sucesso das execuções) | `ops.executions`: a execução conta como sucesso se a última tentativa de cada tarefa terminou em `SUCCESS` em todas as tabelas, sem `STARTED` sem par; as tentativas anteriores que falharam continuam visíveis em `attempt` maior que 1 |
| K8 (tempo de detecção) | Gold: `status_assigned_at − trigger_ingested_at` |

O Volume `ops.checkpoints` guarda os checkpoints do streaming. O resultado por regra de qualidade (critério de aceite 9) vai para uma tabela própria em `ops`, desenhada nas histórias de qualidade do E9.

### 7.2 `ground_truth.injected_failures`

Uma linha por falha injetada pelo gerador. O motor de conciliação nunca a lê; só os testes de validação a usam, para medir recall e precisão por tipo (critério de aceite 2).

| Coluna | Tipo | Descrição |
|---|---|---|
| `failure_id` | string | |
| `scenario_id` | string | código do cenário no catálogo de cenários do gerador |
| `failure_type` | string | tipo da falha injetada |
| `target_source` | string | `S1` a `S4` |
| `transaction_key`, `installment_number`, `payment_id`, `bank_entry_id`, `source_file` | string, int, string, string, string | o que identifica o alvo; os que não se aplicam ficam nulos |
| `reference_date` | date | data de referência do arquivo ou do evento |
| `expected_status` | string | status que o motor deve atribuir |
| `expected_break_point` | string | ponto de quebra esperado |
| `expected_difference_amount` | decimal(18,2) | nulo se não houver diferença de valor |
| `real_world_reference` | string | caso real ou fonte em que o cenário se inspira, quando houver |
| `generator_run_id`, `seed` | string, bigint | execução e semente do gerador |
| `injected_at` | timestamp | |

## 8. Relacionamentos

```mermaid
erDiagram
    S4_MERCHANTS ||--o{ S4_CONTRACTS : "merchant_id"
    S4_CONTRACTS ||--o{ ITEM_RECONCILIATION : "contrato vigente na captura"
    ITEM_RECONCILIATION ||--o{ S1_EVENTS : "transaction_key"
    ITEM_RECONCILIATION ||--o{ S2_SETTLEMENT_LINES : "transaction_key e installment_number"
    PAYMENT_RECONCILIATION ||--o{ ITEM_RECONCILIATION : "payment_id"
    PAYMENT_RECONCILIATION ||--o{ S2_SETTLEMENT_LINES : "payment_id"
    PAYMENT_RECONCILIATION ||--o{ S3_BANK_ENTRIES : "payment_reference"
```

- Um item tem vários eventos do S1 (autorização, captura, cancelamento) e, por parcela, uma linha `I` e zero ou mais linhas `A` no S2.
- Um pagamento reúne vários itens e pode ter mais de um crédito no S3.
- O calendário (`s4_calendar`) não liga a nenhuma tabela por chave: é consultado nas regras RN-03 e RN-06 e na checagem de completude.
- Os relacionamentos são lógicos: o Delta não impõe chaves estrangeiras, e a integridade é verificada pelas regras de qualidade e pela própria conciliação.

## 9. O que muda no Charter (lista da v2.3, RECON-64; aplicada na v2.4, RECON-75)

**Aplicado na versão 2.4 do Charter (RECON-75, 28/12/2026).** A lista abaixo foi o insumo dessa aplicação e fica como registro do que mudou nas seções 4 a 9. A versão 2.3 (RECON-64, 04/12/2026) tinha aplicado só calendário, decisões e textos; a 2.4 aplicou o conteúdo e removeu a nota de precedência. Este documento continua sendo a fonte do detalhe de tabelas, colunas e decisões do modelo.

- **Seção 4 (fontes):** o S3 passa a ser crédito por pagamento, com referência ao pagamento do S2; o S2 passa a ter cabeçalho e rodapé com totais de controle, ajustes tipados e status de pagamento; o S1 passa a ter tipo e sequência do evento; o S4 passa a ser só CSV, como carga inicial mais mudanças.
- **Seção 5 (modelo conceitual):** a conciliação 3 vias tem dois níveis, item (S1 × S2) e pagamento (S2 líquido × S3).
- **RN-01:** o grão de cada fonte (seção 5.2).
- **RN-03:** a janela de liquidação vem do contrato (`first_settlement_days`, `installment_interval_days` e `day_count`), com perfil comprimido no DEV.
- **RN-03 e RN-06, premissas da F5 (16/12/2026):** a captura é 24x7 e a liquidação só existe em dia útil. O "D+1 útil" conta a partir do último dia útil até o dia da captura, então as capturas de sexta, sábado e domingo liquidam na segunda. O dia da captura é o dia UTC do `event_time`, sem horário de corte e sem conversão para o horário de Brasília. O atraso só vale depois de 1 dia útil da data esperada. O texto atual das duas regras no Charter já diz "D+1 útil" e "após D+1 útil da data esperada"; falta nele o fim de semana e o dia UTC.
- **RN-04:** a tolerância continua por item; a do pagamento é R$ 0,01 sobre a diferença entre a soma dos créditos do S3 e o líquido do S2, decidida na F5 (RECON-39, 16/12/2026).
- **RN-05:** nova redação, pela tabela da decisão 1.2, e "primeiro" definido pela ordem de entrega (decisão 1.4).
- **RN-09:** a versão atual é uma view, e a classificação de um registro pode ganhar uma nova revisão quando um arquivo atrasado muda a ordem de entrega.
- **Seção 7 (status):** `DIVERGENTE_VALOR` e `ATRASADO` ganham o ponto de quebra (`break_point`); `ORFAO_CREDITO` passa a ser só do pagamento; `DUPLICADO` é o status do registro repetido, não do item.
- **Seção 8 (gabarito):** `scenario_id` e `real_world_reference` em cada falha da `ground_truth`.
- **Seção 9 (indicadores):**
  - K1 e K2 ficam conservadores, porque os itens de um pagamento divergente contam como não conciliados.
  - K3 soma a diferença no nível em que foi observada.
  - K6 usa o `credit_date` do pagamento.
  - K7 passa a ter quebra por subtipo; o denominador (por fonte ou total) é definido na O2 (RECON-59).
  - K8 usa `status_assigned_at` e `trigger_ingested_at`.
- **Lacuna:** transação capturada de lojista sem contrato vigente na data da captura (decisão 1.9).
- **Cenários de realismo, decididos no ponto de controle de 04/12 (D-10):** entram no R1 o arquivo duplicado, o evento fora de ordem com reentrega do mesmo `event_id` e a janela de eventos tardios parametrizável, a captura parcial e o reenvio sinalizado do S2 (RECON-73). Ficam para o R2: arquivo do dia seguinte ausente, arquivo de recuperação repetindo dados, liquidação dividida em mais de um pagamento e pagamento adiado por débito compensado. Ficam para o R2 ou o R3: duplicidade provável (mesmo cartão, valor e data com ids diferentes), apresentação tardia até 30 dias, deduções por fatura, chargeback, antecipação, cessão e gravame, registradoras e câmbio.

## 10. Premissas, riscos e itens em aberto

**Premissas** (marcadas **[PREMISSA]** no texto): instantes em UTC; convenção de nome de arquivo e formatos da seção 3; um pagamento pertence a um só lojista; domínios pequenos de `payment_status`, `adjustment_type`, `brand` e `product`; `event_time` dentro do conteúdo do S1; `payment_reference` obrigatório no S3; o dia da captura é o dia UTC do `event_time`, sem horário de corte nem horário de Brasília (F5); a tolerância de R$ 0,01 vale também no nível do pagamento (F5). As taxas de falha injetada do Charter (seção 8) continuam sendo premissa: não foram encontradas taxas reais confiáveis.

**Não verificado** (os itens abaixo foram escritos em 30/11/2026, antes das histórias de ingestão; o que cada história já provou no Databricks está no registro dela, em `docs/validation/`):

- Que o leitor de arquivos serverless do Free expõe o caminho e a data de modificação do arquivo (`source_record_id` e SLO-01). Quem prova: F2 e F4.
- Que o `occurrence_no` é estável quando o S1 chega em micro-lotes (supõe-se um arquivo inteiro por micro-lote). Quem prova: F4.
- A reavaliação dos grupos tocados na Silver, que acrescenta uma nova `record_rev`, e o custo dela. Quem prova: F3, F4, C1 e C9.
- Os pontos de teste que o ADR-0003 já listava: `MERGE` pela API `DeltaTable` no serverless (F5; verificado em 16/12/2026, veja `docs/validation/recon-39-gold-minima.md`), `foreachBatch` no serverless (F4; verificado em 15/12/2026, veja `docs/validation/recon-38-ingestao-do-s1.md`), `foreachBatch` com `txnAppId` e `txnVersion` (não verificado, e o código não os usa), Auto Loader e `COPY INTO` com CSV (não testados, e a Bronze não os usa: lê com `spark.read` e `readStream` em `text`) e o comportamento com checkpoint apagado (testado na Bronze do S1, F4: o anti-join por `source_record_id` evitou regravar).
- O cruzamento da `ops.executions` com `system.lakeflow` para confirmar falhas duras (O1).
- O volume do histórico de versões da Silver e o custo do anti-join.

**Riscos**

- A Gold relê os itens abertos a cada execução (ADR-0003). No alvo de 100 mil transações por dia, as parcelas futuras abertas crescem com o número de parcelas, e recarregar todas a cada dia não deve escalar: a Gold precisa recarregar só o tocado e o vencido (F5 e C5). Na F5 o job completo, com 7 tarefas e até 80 mil itens, levou de 1 min 54 s a 7 min 3 s no `dev`; o tempo da Gold sozinha e volumes maiores não foram medidos.
- O perfil comprimido do DEV muda as proporções entre a janela de liquidação e a de eventos tardios (decisão 1.7).
- K1 e K2 conservadores podem surpreender quem lê o dashboard: um pagamento com R$ 1 de diferença tira todos os seus itens do conciliado.
- As estimativas das histórias que dependem deste modelo (RECON-35, 37, 39, 43, 45, 46 e 48) foram feitas antes do S3 agregado e do caminho de correção. A reestimativa é do autor.

**Em aberto**

- Denominador do K7 (O2, RECON-59).
- `gold.duplicate_records` como tabela ou view (C1, RECON-43).
- K8 para status que mudam só pela passagem do tempo (`ATRASADO`), em que não há evento novo para medir.
- Se um item pode sair do resultado da Gold; como a Bronze evita ingerir de novo o mesmo arquivo; concorrência entre duas execuções do mesmo dia (itens do ADR-0003 que continuam abertos).
- Transação sem contrato vigente (decisão 1.9).
- Não foram verificados o manual EDI completo da Cielo, os códigos reais de status e de ajuste das adquirentes nem as janelas de apresentação tardia das bandeiras (as que a pesquisa encontrou vêm de fonte comercial). Nenhum desses valores foi usado como regra.

**Quem consome este modelo**

| História | O que usa |
|---|---|
| RECON-35 (F1) | fontes, grãos, formatos, nomes de arquivo, S4 e `ground_truth` |
| RECON-36, 37 e 38 (F2 a F4) | colunas comuns da Bronze, tabelas da Silver e `file_registry` |
| RECON-39 (F5) | tabelas e status da Gold |
| RECON-40 (F6) e RECON-58 (O1) | `ops.executions` |
| RECON-43 a 52 (C1 a C10) | regras de classificação e status |
| RECON-53 a 57 (G1 a G5) | campos, domínios e nomes de arquivo para os contratos de dados |
| RECON-59 (O2) | definições dos indicadores |
| RECON-62 (D1) | base do dicionário de dados |
| RECON-64 (D3) | seção 9 deste documento |

## 11. Referências

- Charter (`docs/business/charter.md`): seções 4 a 9, 10 e 12.
- [ADR-0002](adr/0002-medallion-bronze-silver-gold.md), [ADR-0003](adr/0003-idempotencia-silver-gold.md), [ADR-0005](adr/0005-streaming-trigger-availablenow.md) e [`arquitetura.md`](arquitetura.md).
- Validações V-03, V-05 e V-09, em `docs/validation/`.
- Jira: RECON-18.
- Pesquisa de casos reais (fontes acessadas em 30/11/2026; a síntese completa está no Project FinRisk, no arquivo `pesquisa_casos_reais_conciliacao.md`):
  - Adyen, conciliação por lote: https://docs.adyen.com/reporting/settlement-reconciliation/batch-level e https://docs.adyen.com/essentials/settlement-details-report
  - PayPal, relatório de reconciliação de desembolsos: https://developer.paypal.com/beta/reports/financial-reports/disbursement-reconciliation-report
  - Nuvei: https://docs.nuvei.com/documentation/control-panel-docs/finance/nuvei-na-reconciliation/
  - Cielo, comunicado do extrato EDI (março de 2017): https://tdn.totvs.com.br/download/attachments/496802868/Cielo_Comunicado%20Extrato%20EDI_Marco%202017.pdf?api=v2
  - Getnet, manual do extrato eletrônico V10: https://site.getnet.com.br/wp-content/uploads/2022/04/20200928_Manul_V10_EE_v1.pdf
  - Alelo, manual EDI: https://ajuda.bluesoft.com.br/wp-content/uploads/2023/02/ManualEDIAlelov1.333.pdf
  - Stripe Ledger: https://stripe.dev/blog/ledger-stripe-system-for-tracking-and-validating-money-movement
  - Airbnb, pagamentos duplos e integridade transacional: https://medium.com/airbnb-engineering/avoiding-double-payments-in-a-distributed-payments-system-2981f6b070bb e https://medium.com/airbnb-engineering/measuring-transactional-integrity-in-airbnbs-distributed-payment-ecosystem-a670d6926d22
  - Entrega de webhooks (duplicada e fora de ordem): https://hookdeck.com/webhooks/stripe/guide-duplicates-ordering-retries-timeouts
  - Duplicidade de apresentação: https://www.chargeflow.io/blog/presentment-in-payments
  - Incidente da Cardnet (2018): https://www.creditstrategy.co.uk/latest-news/consumers-charged-twice-after-debit-card-glitch e https://channelx.world/2018/09/cardnet-double-dip-payments-from-consumers/
