# V-02 e V-03: catálogos, schemas e Volumes; streaming com checkpoint

**Jira:** RECON-14 · **Testado em:** 11/11/2026 · **Evidência:** notebook `teste_v02_v03`, que está no workspace e não no repositório

## Resultado

**Catálogos, schemas e Volumes (V-02)**
- O Free Edition cria catálogo, schema e Volume. Isso viabiliza um catálogo por ambiente, decisão registrada no ADR-0001.
- O catálogo de teste era `recon_validacao`, com o schema `teste` e o Volume `landing`. Foi removido em 12/11/2026, às 13:51 (Brasília), junto com os catálogos da V-01, conforme `system.access.audit`.

**Volumes e streaming (V-03)**
- A gravação e a leitura de arquivos JSON em Volume funcionam.
- O streaming com checkpoint em Volume e `Trigger.AvailableNow` funciona, e o checkpoint evita reprocessar o que já foi lido.
- O streaming sem trigger falha na serverless, com o erro `INFINITE_STREAMING_TRIGGER_NOT_SUPPORTED`.

## Implicações para o projeto

- Um catálogo por ambiente é tecnicamente viável (D-03 e ADR-0001).
- Landing de arquivos e checkpoints de streaming podem ficar em Volumes.
- O streaming do RECON será incremental, por micro-lotes com `Trigger.AvailableNow`, e não contínuo.

## Não testado

- Permissões por catálogo ou por ambiente: a conta do Free tem um único usuário, então o isolamento entre ambientes é só lógico.
- O notebook de evidência não está versionado no repositório; o registro de origem é o comentário da RECON-14.

## Evidência

- Jira RECON-14, comentário de 11/11/2026: V-02 OK e V-03 OK.
- `system.access.audit`, consulta de 24/11/2026: criação do `recon_validacao` em 11/11/2026 e remoção em 12/11/2026.
- `docs/architecture/adr/0001-ambientes-catalogo-por-ambiente.md`: decisão que usa este resultado.
