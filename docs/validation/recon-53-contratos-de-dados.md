# RECON-53: contratos de dados das fontes S1 a S4, gerados do `sources.py`

Registro do trabalho de 31/12/2026 (RECON-53). A história versiona um contrato de dados por fonte em `data_contracts/` (campos, tipos, obrigatoriedade, domínios de valores e chaves), a primeira metade do critério de aceite 8 do Charter. Os contratos são gerados a partir de `src/recon/pipeline/sources.py`, a definição que o DDL e a ingestão já usam, e um teste do CI impede que os arquivos divirjam dele.

## Resultado

- **Quatro contratos versionados**, um por fonte, com o nome do Volume de chegada: `s1_gateway.json`, `s2_liquidacao.json`, `s3_extrato.json` e `s4_cadastros.json`. São 6 entidades e 48 colunas (o S4 tem 3 entidades). O `data_contracts/README.md` explica o formato, como regenerar e a regra de versão.
- **Os arquivos são gerados, e a divergência falha no CI.** `recon.pipeline.contracts` monta o contrato a partir do `sources.py`, e o teste compara cada arquivo com o contrato gerado (texto igual, sem olhar o fim de linha).
- **53 testes novos; a suíte completa tem 537 testes e todos passaram** numa execução minha fora do CI (Spark 4.2.0, Java 21, Python 3.13, `ruff` 0.17.6 sem avisos). O resultado do CI está no Pull Request.
- **39 alterações propositais no gerador, todas pegas pelos testes, em dois modos.** No modo A, com os arquivos versionados como estão, o teste de divergência pega qualquer mudança na saída (39 de 39). No modo B, com os arquivos regenerados pelo gerador alterado (o teste de divergência passa por construção), os demais testes pegam 39 de 39. Na primeira rodada do modo B, 2 escaparam (o caminho `generated_from` errado e a saída toda expandida em vez de uma coluna por linha); acrescentei um teste novo, reforcei outro e repeti. Exemplos: a posição começar em 0, perder o `required_in`, o domínio ou o `pattern`, inverter `required`, trocar o prefixo `PAYMENT:`, trocar bruto e taxa na RN-10, gravar com CRLF e apontar a pasta padrão para o lugar errado.
- **O critério 8 do Charter fica cumprido só na primeira metade** (contratos versionados), em leitura minha; ver o Achado 1.

## O que o contrato diz

| Parte | Conteúdo |
|---|---|
| Topo | `contract_version`, `source` (S1 a S4), `landing_volume`, `generated_from`, `entities` e `not_covered` |
| Entidade | nome, formato (`csv` ou `json`), prefixo do nome do arquivo, separador, linha de cabeçalho (só S4), tipos de registro e tipos de controle `H` e `T` (S2 e S3) |
| Coluna | posição (só CSV), nome, tipo, `required`, `required_in`, `domain` e `pattern` (o formato do texto aceito para o tipo) |
| Chaves | `grain`; `derived_keys` com a `transaction_key` (RN-01, S1 e S2) e a `origin_key` (S2, com `PAYMENT:<payment_id>` quando não há transação) |
| Regras | RN-10 no S2: nos itens `I`, o líquido é o bruto menos a taxa |

## O que foi testado

1. **Divergência.** Cada arquivo de `data_contracts/` é igual ao contrato gerado hoje do `sources.py`; a pasta só tem os quatro JSON e o README. Se alguém mudar o `sources.py` sem regenerar, o CI falha com a instrução para regenerar.
2. **Coerência com o `sources.py`, nas 6 entidades.** Nomes, ordem, tipo, obrigatoriedade, `required_in` e domínio das colunas; `pattern` igual ao `TYPE_FORMATS` e só nas colunas que não são texto; posição de 1 em diante só em CSV; grão apontando para coluna ou chave derivada; cabeçalho só no S4; tipos de registro e `H`/`T` só no S2 e no S3; chaves derivadas do S1 e do S2; RN-10 só no S2.
3. **Reação a mudanças.** Um valor novo de domínio, uma coluna nova e um tipo trocado mudam o contrato gerado (testado com cópias alteradas das fontes, sem tocar no `sources.py`).
4. **JSON gerado.** Volta ao mesmo contrato ao ser lido; mantém a ordem das chaves; termina com um LF e não tem CR; acentos em UTF-8; uma coluna por linha; saída estável entre chamadas; gravação em pasta temporária; a função `main` grava a pasta indicada e relata cada arquivo.
5. **Metadados.** UTF-8 sem BOM; `generated_from` aponta para um arquivo que existe; toda fonte tem versão `MAJOR.MINOR.PATCH`, e uma fonte nova sem versão falha com `KeyError`.
6. **Cópia de trabalho com CRLF**, como no Windows com `autocrlf`: troquei o fim de linha dos quatro JSON e os 53 testes passaram. Isso pegou um teste meu que lia os bytes e falharia no Windows; ele foi trocado por um que só confere UTF-8 sem BOM.

## Decisões e premissas

- **Formato: JSON gerado do `sources.py`** (decisão do Bruno, 31/12). Sem dependência nova (o projeto não usa `pyyaml`) e uma só fonte de verdade, o código já validado no Databricks. Descartados: YAML escrito à mão com teste de paridade (dependência nova e a mesma informação em dois lugares) e o contrato como fonte do `sources.py` (mexe no caminho que roda e passa dos 2 pontos; estimativa minha de 3 a 4 h, não medida).
- **Um contrato por fonte, com o nome do Volume de chegada.** O S4 reúne as 3 entidades num arquivo.
- **`position` só em CSV.** A Silver lê os campos de cada linha pela posição (`split_fields`, `enumerate(..., start=1)`) e exige que o número de campos seja o das colunas; no JSON Lines o campo vem pelo nome.
- **`pattern` é o formato do texto aceito hoje pela Silver** (`TYPE_FORMATS`), e não prova que o valor existe: `2026-13-45` passa no padrão de data.
- **Fora do contrato, e dito no próprio arquivo (`not_covered`):** o layout das linhas `H` e `T` do S2 e do S3 (o `sources.py` não o tem, e quem assume o controle de totais é uma decisão do modelo ainda em aberto); o padrão completo do nome do arquivo (o `Source` guarda só o prefixo); o conteúdo que define duplicidade e os nomes das tabelas (detalhes da ingestão); as descrições de negócio por coluna (dicionário de dados).
- **A versão do contrato é mudada à mão** (`CONTRACT_VERSIONS`), por fonte. Nenhum teste obriga a mudança quando o layout muda.

## Achados

1. **A Silver já aplica o contrato; o que falta é ler os arquivos e registrar o resultado.** Em `silver.py`, cada linha é conferida quanto ao número de campos, à obrigatoriedade (inclusive `required_in`), ao formato do tipo, ao domínio e à RN-10, e uma linha inválida derruba a tarefa, com exemplos das linhas e do que está errado. Como os arquivos são idênticos ao `sources.py` por teste, a definição que a ingestão aplica é a que está versionada. O que não existe: a ingestão ler os arquivos de contrato, tratar o arquivo ou registro fora do contrato sem derrubar a tarefa e registrar o resultado por regra (as histórias G2 e G3, e a quarentena da C2). Eu escrevi, no comentário de início desta história, que o critério 8 só se completaria com a G2 e a G3; a leitura acima é mais precisa, e se isso fecha o critério 8 ou não é decisão do Bruno.
2. **O `Source` não diz se um CSV tem linha de cabeçalho.** O contrato escreve `header_line` quando o CSV não tem tipos de registro, porque hoje só as entidades do S4 são assim (a docstring de `Source.header` diz que só o S4 tem). Uma fonte CSV nova sem tipo de registro e sem cabeçalho receberia `header_line` por engano.
3. **O prefixo `PAYMENT:` está em dois lugares.** O `contracts.py` o repete e o `silver.py` usa o mesmo literal; nenhum teste liga os dois. Mudar um sem o outro não é pego.
4. **Só o S2 tem obrigatoriedade condicional** (`required_in`): 8 das 48 colunas, que dependem do tipo de registro (`I` ou `A`). As outras 5 entidades não têm nenhuma.

## O que não foi testado

- Que os contratos descrevam os arquivos reais que o gerador escreve, diretamente: o contrato vem do `sources.py`, e os testes existentes (`test_s1_sources`, `test_s2_s3_sources` e `test_s4_sources`, pelos títulos: layout ou cabeçalhos iguais aos do gerador) conferem o `sources.py` com o gerador; a cadeia fecha por transitividade, e não li esses testes um a um nesta história.
- O comando de regeneração no PowerShell do Bruno: foi rodado só no Linux.
- O CI do Pull Request (Python 3.12 no runner; a minha execução foi em Python 3.13).
- Que os JSON cheguem ao `main` com fim de linha LF no blob: o teste lê em modo texto e não distingue CRLF de LF (é de propósito, por causa do `autocrlf`).
- A leitura dos contratos por qualquer código do projeto: nada os lê ainda.

## Implicações para o projeto

- **G2, G3 e D1 podem partir destes arquivos.** A G2 (estrutura na entrada) e a G3 (regras campo a campo) leem o contrato em vez de redigitar colunas e domínios, e o dicionário de dados (D1) reaproveita nome, tipo, obrigatoriedade e domínio, e acrescenta a descrição.
- **O layout de `H` e `T` e a decisão sobre o controle de totais** ficam fora até alguém assumir os totais (candidatas: C1 ou G2).
- **Mudar o `sources.py` agora exige regenerar os contratos**; o teste avisa se for esquecido.

## Como repetir e manter

Na raiz do repositório, no PowerShell (não conferido no PowerShell do Bruno):

```powershell
$env:PYTHONPATH = "src"; python -m recon.pipeline.contracts
```

Depois, `git diff data_contracts` mostra o que mudou. A versão de cada contrato se muda em `CONTRACT_VERSIONS`, em `src/recon/pipeline/contracts.py`: MAJOR quando uma coluna sai, muda de nome ou de tipo, ou passa a ser obrigatória; MINOR quando entra uma coluna opcional; PATCH nos demais ajustes que não mudam o que a fonte envia.
