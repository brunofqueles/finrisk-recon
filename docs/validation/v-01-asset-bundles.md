# V-01: Asset Bundles e Terraform no Free Edition

Registro da validação V-01 (RECON-16), feita em 12/11/2026 no Databricks Free Edition, com o CLI v1.26.0 no Windows. O bundle de teste está em `spikes/v01-bundle/`.

## Resultado

- O CLI autentica por OAuth (login no navegador) e as chamadas de API funcionam com esse login.
- Um único bundle com três targets (`dev` em `mode: development`; `qa` e `prod` em `mode: production`) valida, publica e executa no mesmo workspace.
- O catálogo de cada ambiente é escolhido por variável do bundle (`recon_dev`, `recon_qa`, `recon_prod`). A tabela de teste foi criada no catálogo correto nos três casos. Isso mostra que um catálogo por ambiente é tecnicamente viável (insumo da D-03).
- O modo `production` foi aceito sem `run_as` nem `permissions`, desde que o `root_path` seja explícito. O `root_path` com `${workspace.current_user.userName}` passou na validação (`bundle validate`).
- O job, sem configuração de cluster, rodou em compute serverless e terminou com sucesso nos três ambientes (durações observadas: cerca de 42 s, 51 s e 19 s).
- Em modo `production` o nome do job não recebe prefixo. Por isso o nome inclui o target (`hello-recon-${bundle.target}`).
- Um novo deploy atualiza o job existente (1 alterado) e envia só os arquivos modificados.
- O `bundle destroy` remove o job e a pasta do bundle no workspace. Tabelas e catálogos permanecem, pois não são recursos do bundle.
- Em 24/11/2026, a pasta `.bundle/finrisk-recon-v01/` do workspace ainda tinha `qa` e `prod` (conteúdo não inspecionado) e já não tinha `dev`. A causa não foi investigada.
- Os catálogos `recon_dev`, `recon_qa` e `recon_prod` foram criados pelo próprio job (`CREATE CATALOG IF NOT EXISTS`) em 12/11/2026 e removidos no mesmo dia, às 13:51 (Brasília), por `databricks catalogs delete --force` no CLI, conforme `system.access.audit`. Eles não existem mais; a RECON-17 define o layout definitivo.
- Nenhum binário do Terraform nem arquivo `.tfstate` apareceu em `.databricks`. O estado ficou em `resources.json`, `deployment.json` e `sync-snapshots`. Pela ausência do Terraform, o CLI parece ter usado o motor de deploy direto. É inferência, não confirmada na documentação.

## Não testado

- Provedor Terraform do Databricks usado diretamente contra o Free.
- Autenticação sem navegador (token ou service principal) e execução em CI (V-10).
- `run_as`, `permissions`, agendamentos e pipelines declarativos no bundle.
- Limites de jobs e cotas (V-04 e V-05).

## Evidência

- Código: `spikes/v01-bundle/`.
- `system.access.audit`, consulta de 24/11/2026: criação dos catálogos em 12/11/2026 pelo job e remoção em seguida pelo CLI.
