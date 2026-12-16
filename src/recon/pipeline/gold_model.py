"""Colunas, chaves e motivos da Gold mínima (RECON-39), sem pyspark.

As duas tabelas seguem o modelo de dados (seções 6.1 e 6.2). A F5 preenche o que consegue
calcular com débito de uma parcela; as colunas das fatias seguintes ficam nulas até lá:
`duplicate_count`, `delay_business_days` e `trigger_ingested_at`. Este módulo não importa
pyspark, então o DDL e os testes de forma rodam em qualquer máquina.
"""

CONCILIADO = "CONCILIADO"
PENDENTE_LIQUIDACAO = "PENDENTE_LIQUIDACAO"

# Os únicos status que a F5 grava. O resto do conjunto de status (modelo, seção 6.3) é das
# fatias de cenário: quem não cai num destes dois não é gravado, e a tarefa para (decisão de
# 16/12 na RECON-39).
HANDLED_STATUSES = (CONCILIADO, PENDENTE_LIQUIDACAO)

ITEM_TABLE = "item_reconciliation"
PAYMENT_TABLE = "payment_reconciliation"

ITEM_KEY = ("transaction_key", "installment_number")
PAYMENT_KEY = ("payment_id",)

# Colunas de metadados da execução: não entram no `result_hash` (modelo, seção 6.5), para que
# reavaliar com o mesmo resultado não conte como mudança.
METADATA_COLUMNS = ("status_as_of_date", "status_assigned_at", "trigger_ingested_at", "result_hash")

ITEM_COLUMNS = (
    ("transaction_key", "STRING"),
    ("installment_number", "INT"),
    ("merchant_id", "STRING"),
    ("product", "STRING"),
    ("brand", "STRING"),
    ("installments_total", "INT"),
    ("capture_date", "DATE"),
    ("contract_effective_from", "DATE"),
    ("expected_gross_amount", "DECIMAL(18,2)"),
    ("expected_fee_amount", "DECIMAL(18,2)"),
    ("expected_net_amount", "DECIMAL(18,2)"),
    ("expected_payment_date", "DATE"),
    ("s2_gross_amount", "DECIMAL(18,2)"),
    ("s2_fee_amount", "DECIMAL(18,2)"),
    ("s2_net_amount", "DECIMAL(18,2)"),
    ("s2_adjustments_amount", "DECIMAL(18,2)"),
    ("s2_payment_date", "DATE"),
    ("s2_payment_status", "STRING"),
    ("payment_id", "STRING"),
    ("credit_date", "DATE"),
    ("status", "STRING"),
    ("break_point", "STRING"),
    ("difference_amount", "DECIMAL(18,2)"),
    ("delay_business_days", "INT"),
    ("duplicate_count", "INT"),
    ("status_as_of_date", "DATE"),
    ("status_assigned_at", "TIMESTAMP"),
    ("trigger_ingested_at", "TIMESTAMP"),
    ("result_hash", "STRING"),
)

PAYMENT_COLUMNS = (
    ("payment_id", "STRING"),
    ("merchant_id", "STRING"),
    ("expected_payment_date", "DATE"),
    ("item_count", "INT"),
    ("s2_items_net_amount", "DECIMAL(18,2)"),
    ("s2_adjustments_amount", "DECIMAL(18,2)"),
    ("s2_payment_net_amount", "DECIMAL(18,2)"),
    ("s3_credit_count", "INT"),
    ("s3_credited_amount", "DECIMAL(18,2)"),
    ("s3_first_credit_date", "DATE"),
    ("s3_last_credit_date", "DATE"),
    ("difference_amount", "DECIMAL(18,2)"),
    ("status", "STRING"),
    ("status_as_of_date", "DATE"),
    ("status_assigned_at", "TIMESTAMP"),
    ("trigger_ingested_at", "TIMESTAMP"),
    ("result_hash", "STRING"),
)

# Motivos pelos quais a F5 não grava (nome do motivo e o que ele quer dizer). Cada um é o caso
# de uma fatia de cenário que ainda não existe; os nomes de status entre parênteses são os do
# modelo (seção 6.3) e só ajudam a achar a fatia, a F5 não os atribui.
S2_ABSENT_AFTER_DEADLINE = "S2_AUSENTE_APOS_PRAZO"
S2_DIFFERENT_FROM_EXPECTED = "S2_DIFERENTE_DO_ESPERADO"
PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE = "PAGAMENTO_SEM_CREDITO_APOS_PRAZO"
CREDIT_DIFFERENT_FROM_PAYMENT = "CREDITO_DIFERENTE_DO_PAGAMENTO"
CREDIT_WITHOUT_PAYMENT = "CREDITO_SEM_PAGAMENTO"
S2_WITHOUT_CAPTURE = "S2_SEM_CAPTURA"
EVENT_NOT_HANDLED = "EVENTO_NAO_TRATADO"
NO_CONTRACT = "SEM_CONTRATO"
CONTRACT_NOT_HANDLED = "CONTRATO_NAO_TRATADO"
OUTSIDE_CALENDAR = "FORA_DO_CALENDARIO"
S2_ADJUSTMENT = "AJUSTE_NO_S2"

REASON_DESCRIPTIONS = {
    S2_ABSENT_AFTER_DEADLINE: "item sem linha no S2 depois do prazo (caso de ATRASADO)",
    S2_DIFFERENT_FROM_EXPECTED: (
        "item do S2 com valor ou taxa diferente do esperado (casos de DIVERGENTE_VALOR e "
        "DIVERGENTE_TAXA)"
    ),
    PAYMENT_WITHOUT_CREDIT_AFTER_DEADLINE: (
        "pagamento sem crédito no S3 depois do prazo (caso de ATRASADO)"
    ),
    CREDIT_DIFFERENT_FROM_PAYMENT: (
        "crédito diferente do líquido do pagamento (caso de DIVERGENTE_VALOR)"
    ),
    CREDIT_WITHOUT_PAYMENT: "crédito no S3 sem pagamento no S2 (caso de ORFAO_CREDITO)",
    S2_WITHOUT_CAPTURE: "item do S2 sem captura no S1 (caso de ORFAO_LIQUIDACAO)",
    EVENT_NOT_HANDLED: (
        "evento do S1 que não é autorização ou captura de débito de uma parcela "
        "(cancelamento, estorno, crédito ou captura parcial)"
    ),
    NO_CONTRACT: "captura sem contrato vigente no S4 (lacuna da decisão 1.9 do modelo)",
    CONTRACT_NOT_HANDLED: "contrato com contagem em dias corridos (crédito)",
    OUTSIDE_CALENDAR: "data esperada fora do calendário do S4",
    S2_ADJUSTMENT: "registro de ajuste no S2 (cancelamento ou débito compensado)",
}
