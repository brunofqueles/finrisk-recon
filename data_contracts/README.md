# Contratos de dados das fontes S1 a S4

Um contrato por fonte, com os campos, tipos, obrigatoriedade, domínios de valores e chaves do que a fonte envia. Cada arquivo leva o nome do Volume onde a fonte entrega os arquivos (`landing`):

| Arquivo | Fonte | Entidades |
|---|---|---|
| `s1_gateway.json` | S1, eventos do gateway (JSON Lines) | `events` |
| `s2_liquidacao.json` | S2, liquidação da adquirente (CSV) | `settlement_lines` |
| `s3_extrato.json` | S3, extrato bancário (CSV) | `bank_entries` |
| `s4_cadastros.json` | S4, cadastros e contratos comerciais (CSV) | `merchants`, `contracts`, `calendar` |

## Estes arquivos são gerados

A definição de verdade é `src/recon/pipeline/sources.py`, a mesma que o DDL e a ingestão usam hoje. Os arquivos daqui são a cópia versionada dela, **não se editam à mão**. O teste `tests/unit/test_contracts.py` compara cada arquivo com o contrato gerado e falha no CI se algum divergir. A ingestão ainda lê o `sources.py`, não estes arquivos: ler os contratos direto é um passo que esta versão não dá.

Para regenerar depois de mudar o `sources.py`, na raiz do repositório, no PowerShell:

```powershell
$env:PYTHONPATH = "src"; python -m recon.pipeline.contracts
```

O comando grava os quatro arquivos com fim de linha LF. Depois, `git diff data_contracts` mostra o que mudou no contrato.

## Como ler um contrato

No topo: `contract_version`, `source`, `landing_volume`, `generated_from`, `entities` e `not_covered`.

Em cada entidade:

| Campo | O que diz |
|---|---|
| `name`, `file_prefix` | Nome da entidade e prefixo do nome do arquivo (`s2`, `s4_merchants`...). |
| `file_format`, `separator` | `csv` (separador `;`) ou `json` (uma linha JSON por evento). |
| `header_line` | Só no S4: a primeira linha de cada arquivo, com os nomes das colunas. |
| `record_types`, `control_record_types` | S2 e S3: o primeiro campo da linha é o tipo do registro. Os tipos `H` e `T` (cabeçalho e rodapé) não são dados. |
| `columns` | As colunas, na ordem em que o `sources.py` as declara. |
| `grain` | A identidade de negócio do registro (a chave do grão, RN-01). |
| `derived_keys` | Chaves que a ingestão calcula e que o grão usa: `transaction_key` (RN-01) e, no S2, `origin_key`. |
| `rules` | Regras entre campos: no S2, a RN-10 (líquido = bruto − taxa nos itens). |

Em cada coluna:

| Campo | O que diz |
|---|---|
| `position` | Só em CSV: posição do campo na linha, de 1 em diante. No JSON Lines o campo vem pelo nome. |
| `name`, `type` | Nome e tipo SQL com que a Silver guarda a coluna. |
| `required` | `true`: o campo não pode vir vazio. `false`: pode. |
| `required_in` | Com `required: false`, o campo é obrigatório nesses tipos de registro (no S2, por exemplo, só nos itens `I`). |
| `domain` | Os únicos valores aceitos. |
| `pattern` | Expressão regular do formato do texto aceito para o tipo. **Só confere o formato**: `2026-13-45` passa no padrão de data. |

## Versão

`contract_version` é mudada à mão em `CONTRACT_VERSIONS` (`src/recon/pipeline/contracts.py`), por fonte: MAJOR quando uma coluna sai, muda de nome ou de tipo, ou passa a ser obrigatória; MINOR quando entra uma coluna opcional; PATCH nos demais ajustes que não mudam o que a fonte envia. **Nenhum teste obriga a mudança de versão**: quem muda o `sources.py` decide, e o `git diff` dos contratos mostra o que mudou.

## O que os contratos não cobrem

Está em `not_covered` em cada arquivo:

- **Linhas `H` e `T` do S2 e do S3:** campos e totais de controle. Quem assume o controle de totais é uma decisão do modelo de dados ainda em aberto.
- **Padrão completo do nome do arquivo** (data e sequência): o contrato guarda só o prefixo.
- **Conteúdo que define duplicidade e nomes das tabelas:** detalhes da ingestão, não da fonte.
- **Descrições de negócio por coluna:** ficam para o dicionário de dados (D1), que reaproveita estes contratos.

A validação da estrutura na entrada (G2) e as regras campo a campo na Silver (G3) são histórias à parte.
