# ADR-0006: Git folder do Databricks, com credencial própria e papel de conveniência

- **Status:** Aceita
- **Data:** 2026-11-27
- **História no Jira:** RECON-23
- **Decisão relacionada no Charter:** nenhuma (D-NN); validação V-06

## Contexto

Verificado na V-06 (11/11/2026, `docs/validation/v-06-git-folder.md`):

- Clone de repositório privado, commit, push e pull funcionam a partir da Git folder do Databricks Free Edition.
- A Git folder foi criada com a credencial padrão do workspace. Para usar o token fine-grained (restrito ao `finrisk-recon`, com Contents: Read and write), é preciso escolhê-lo em Git settings, no dropdown "Git credential" da Git folder.
- A primeira tentativa com o token falhou com "Invalid Git provider credential". Depois de regenerar o token e recadastrar a credencial, o pull funcionou.
- A credencial padrão não deve ser trocada, pois é usada por jobs e pelas outras Git folders do workspace.

Verificado nos documentos do projeto: a Git folder é uma cópia do repositório e não se atualiza sozinha, e o runbook manda fazer o Pull quando o que mudou roda ou será aberto no Databricks (`docs/runbook/`, seção 4). O ADR-0001 define que código, definição de jobs, dashboards e parâmetros chegam aos ambientes via bundle.

Não testado: qualquer atualização automática da Git folder e a execução de jobs a partir dela. A V-06 testou só o Pull manual.

## Decisão

1. A Git folder usa uma credencial própria: um token fine-grained restrito ao repositório `finrisk-recon`. A credencial padrão do workspace não é alterada.
2. O papel da Git folder é de conveniência: uma cópia do repositório para consulta e edição pontual, atualizada por Pull manual. Nenhum job de produção roda a partir dela, e o código chega aos ambientes pelo bundle (ADR-0001).

## Alternativas consideradas

- Trocar a credencial padrão do workspace: descartada, porque ela é usada por jobs e por outras Git folders (V-06).
- Git folder como runtime de produção, atualizada pelo Actions com um service principal que tenha credencial Git própria: não foi escolhida, porque o ADR-0001 já define o bundle como caminho do código. Nada disso foi testado no Free Edition.
- Jobs rodando direto do Git, sem Git folder de produção: não foi avaliada no projeto.

## Consequências

- Positivas: o token alcança só o repositório do projeto, e a credencial padrão e os seus outros usos ficam intactos.
- Negativas ou custos: a Git folder fica atrás da `main` sempre que ninguém faz o Pull (o runbook já lista "Databricks aparentemente desatualizado" como armadilha), e a regra de quando fazer o Pull depende de a pessoa lembrar. Recadastrar a credencial é manual, e a V-06 teve uma falha até o token ser regenerado.
- Em aberto: automatizar a atualização da Git folder seria uma história nova, com estimativa do Bruno. A mecânica do deploy por ambiente é do épico E2.

## Evidência

- `docs/validation/v-06-git-folder.md`: teste de clone, commit, push e pull, e o comportamento da credencial.
- `docs/runbook/`, seção 4: a Git folder é uma cópia que não se atualiza sozinha, e quando fazer o Pull.
- `docs/architecture/adr/0001-ambientes-catalogo-por-ambiente.md`: o que sobe de ambiente, via bundle.
