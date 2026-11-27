# Lições aprendidas: Sprint 3 (23 a 27/11/2026)

Registro feito em 26/11/2026 (RECON-26), a partir da V-10 (RECON-24), e completado na retrospectiva de 27/11/2026. O modelo e as regras de escrita estão em `README.md`.

## O que deu errado

### S03-01 Secret colado na aba Variables do GitHub

- **Contexto:** 25/11, ao atualizar o secret do service principal no GitHub Actions.
- **O que aconteceu:** o novo valor foi colado na aba Variables (na variável `DATABRICKS_CLIENT_ID`) em vez da aba Secrets. A aba Variables mostra o valor em texto puro, e o valor apareceu em um print enviado na conversa.
- **Causa:** fato: as telas de Secrets e de Variables são parecidas, e o título do formulário não foi conferido antes de colar.
- **O que fazemos agora:** segredo só na aba Secrets. Ao salvar, conferir o título do formulário ("Update secret") e a hora em "Last updated". Um valor que apareceu em tela, print ou chat é tratado como exposto: gera-se outro e apaga-se o antigo (S03-13). Regra no runbook, seção 5.

### S03-02 Secret com escopos restritos rejeitado pela CLI

- **Contexto:** 25/11, escolha dos escopos do secret OAuth do service principal.
- **O que aconteceu:** uma análise longa definiu 7 escopos restritos. A CLI rejeitou o secret com `access_denied: Scopes 'all-apis' are not assigned to the client`. A variável `DATABRICKS_SCOPES` foi ignorada, e os escopos não podem ser alterados depois da criação do secret.
- **Causa:** fato: a CLI em M2M pede o escopo `all-apis`. A análise foi feita antes de testar o mecanismo.
- **O que fazemos agora:** testar o mecanismo com um secret descartável antes de analisar escopos ou permissões. Para a CLI e a CI, usar o secret sem escopos e limitar o poder pelas permissões do service principal (achado 1 do registro da V-10).

### S03-03 Afirmações feitas sem conferir a fonte

- **Contexto:** 25 e 26/11, respostas do assistente de IA durante o trabalho.
- **O que aconteceu:** três afirmações saíram sem abrir a fonte. (1) Que o spike tinha um dashboard: o `databricks.yml` só tem o job `hello_recon`. (2) Que o login M2M precisava do cache de token: a falha local vinha do arquivo `~/.databrickscfg` (S03-04). (3) Em 26/11, que pontos do Jira são uma medida relativa: no projeto, 1 ponto = 1 hora estimada (D-09). As histórias RECON-26 e RECON-27 foram criadas com 1 e 2 pontos e corrigidas para 0,5 e 1 no mesmo dia.
- **Causa:** fato: as três respostas foram dadas por inferência, sem abrir o arquivo ou a decisão que as respondia (`databricks.yml`, Charter).
- **O que fazemos agora:** antes de afirmar algo sobre o repositório, o Charter ou uma configuração, abrir a fonte e citar o trecho. O que não foi conferido sai marcado como suposição.

### S03-04 O `~/.databrickscfg` atrapalhou o teste local

- **Contexto:** 25/11, `bundle validate` na máquina local com `DATABRICKS_AUTH_TYPE=oauth-m2m`.
- **O que aconteceu:** com o arquivo de perfil presente, o `validate` falhou mesmo com as variáveis de ambiente corretas. Com `DATABRICKS_CONFIG_FILE` apontando para um caminho inexistente, funcionou. No runner do Actions, que não tem o arquivo, funcionou sem ajuste. Um `token-cache.json` foi criado na pasta `.databricks` durante os testes e removido ao fim.
- **Causa:** fato: a correção e o funcionamento no runner. Suposição: o arquivo de perfil interferia na escolha do método de autenticação.
- **O que fazemos agora:** nos testes locais sem navegador, ocultar o arquivo com `DATABRICKS_CONFIG_FILE` e não usar `--profile`. Procedimento no registro da V-10 e no runbook, seção 3.

### S03-05 Workflow sem `pipefail`

- **Contexto:** passo de identidade do workflow da V-10, `databricks current-user me -o json | jq ...`.
- **O que aconteceu:** na revisão do workflow, notou-se que o shell padrão do `run` no Linux é `bash -e {0}`, sem `pipefail`. Um erro da CLI no início do pipe poderia deixar o passo verde. O run #1 imprimiu `finrisk-recon-ci`, então isso não ocorreu. A correção foi `defaults.run.shell: bash` (commit `aa76d5c`).
- **Causa:** fato (documentação do GitHub): sem `shell`, o comando é `bash -e {0}`; com `shell: bash`, é `bash -eo pipefail {0}`.
- **O que fazemos agora:** todo workflow define `shell: bash` em `defaults.run`. Um passo de prova de autenticação precisa falhar de verdade quando a CLI falha.

### S03-06 CLI em versões diferentes no local e na CI

- **Contexto:** 25/11, primeiro run no Actions.
- **O que aconteceu:** a CLI local era a v1.26.0 e a do Actions, a v1.28.0, porque `databricks/setup-cli@main` instala a mais recente.
- **Causa:** fato: as versões não estão fixadas.
- **O que fazemos agora:** fixar as versões da CLI e das actions no épico E2 (pendência). Até lá, registrar a versão em cada teste; o workflow já imprime a da CLI.

### S03-07 Comandos colados juntos no PowerShell

- **Contexto:** passo a passo no terminal, durante a Sprint 3.
- **O que aconteceu:** ao colar vários comandos sem o Enter entre eles, o terminal os juntou numa linha só.
- **Causa:** fato: sem o Enter, os comandos foram concatenados.
- **O que fazemos agora:** um comando por colagem, esperando o `PS>` voltar antes do próximo (runbook, seção 5).

### S03-08 A CLI v1.26.0 não imprimiu "Deployment complete!"

- **Contexto:** teste local de deploy do spike, com a CLI v1.26.0, na Sprint 3.
- **O que aconteceu:** esperava-se a frase "Deployment complete!" como sinal de sucesso, e a v1.26.0 não a imprimiu.
- **Causa:** fato: a frase não apareceu na v1.26.0. Suposição: ela depende da versão da CLI.
- **O que fazemos agora:** confirmar o efeito (o job criado, `databricks bundle summary`) e o código de saída, e não uma frase da saída.

### S03-09 VS Code com a árvore desatualizada

- **Contexto:** 25/11, criação do arquivo do workflow.
- **O que aconteceu:** o comando `code <arquivo>` não abriu o arquivo. O VS Code estava atualizando para a versão 1.148 e mostrava a aba de notas da versão, e o Explorer exibia uma árvore sem a pasta `.github`. Com o arquivo criado pelo PowerShell e o repositório aberto por `code .`, o Explorer mostrou tudo.
- **Causa:** suposição: a atualização em andamento.
- **O que fazemos agora:** se o Explorer parecer desatualizado ou o `code` não abrir o arquivo, abrir o repositório inteiro com `code .`, na raiz.

### S03-10 Conversa longa passou do limite de contexto

- **Contexto:** 25 e 26/11, V-10 e documentação numa mesma conversa.
- **O que aconteceu:** a conversa excedeu o limite de contexto e foi compactada em um resumo, e o trabalho seguiu a partir dele.
- **Causa:** fato: o contexto da conversa ficou longo demais.
- **O que fazemos agora:** a nota de estado (`estado_atual_finrisk.md`, no Project) é atualizada ao fim de cada etapa, com decisões, pendências e datas. A conversa continua até a sprint mudar, e um chat novo abre na troca de sprint (combinado por Bruno em 25/11).

### S03-18 Técnica de idempotência com falha lógica, achada antes do ADR

- **Contexto:** 27/11, escolha da técnica de regravação da Silver para o ADR-0003 (RECON-19).
- **O que aconteceu:** o assistente recomendou um `INSERT` com anti-join por (chave, hash do conteúdo) contra a versão atual, e a comparação lado a lado dizia que ela cobria o caso A, B, A. Ao conferir o ADR contra a RN-11, o cenário de reprocessar uma janela que já tem duas versões da mesma chave (conteúdo A no dia 1, B no dia 2) mostrou que o A seria inserido de novo como versão 3, deixando a versão atual errada. Isso foi achado antes de o ADR ser escrito, e a técnica passou a ser o anti-join por (chave, identificador do registro de origem).
- **Causa:** fato: a comparação testou só o caso de voltar a um conteúdo antigo (A, B, A), e não o reprocessamento de uma janela com duas versões.
- **O que fazemos agora:** antes de recomendar uma técnica de idempotência, testá-la em três cenários: reprocessar a mesma janela, reprocessar uma janela antiga depois de uma versão nova e voltar a um conteúdo antigo. A análise do ADR-0003 é raciocínio, e não foi testada no Databricks; deve virar teste automatizado quando a Silver existir.

### S03-19 Decisão registrada sem o motivo

- **Contexto:** 27/11, registro do ADR-0004 (RECON-23).
- **O que aconteceu:** a decisão de PySpark com DataFrame API, e `spark.sql` só para DDL, constava no comentário da RECON-19 de 11/11/2026 sem o motivo. Ao escrever o ADR não havia motivo documentado, e foi preciso explicar a diferença entre SQL e DataFrame API para escolher os motivos em conjunto (escopo do Charter, testabilidade e parâmetros). O ADR diz que esses motivos foram assumidos em 27/11.
- **Causa:** fato: o comentário listava as decisões sem o porquê.
- **O que fazemos agora:** a decisão é registrada com o motivo na hora em que é tomada, no comentário do Jira ou no ADR. Um ADR escrito depois marca o que foi assumido depois.

### S03-20 Passo sem o comando de entrar na pasta

- **Contexto:** 27/11, primeiro passo no PowerShell do ADR-0003.
- **O que aconteceu:** o passo pedia para ir à pasta do projeto e não trazia o comando. O caminho foi digitado sozinho, e o PowerShell tentou executá-lo como se fosse um programa. Como o caminho tem um espaço no nome do usuário, ele leu só até o espaço e respondeu que o termo não é reconhecido.
- **Causa:** fato: faltaram o `cd` e as aspas em volta do caminho.
- **O que fazemos agora:** todo passo traz o comando completo e pronto para colar, e o caminho com espaço vai entre aspas (junto com a regra da S03-07, um comando por colagem).

### S03-22 Sprint planejada abaixo da capacidade

- **Contexto:** fechamento da Sprint 3, 27/11.
- **O que aconteceu:** a capacidade da sprint era de 25 h (5 h por dia, Charter), e o plano somava 19 h estimadas (18 pontos originais e 1 ponto de escopo novo, RECON-26 e RECON-28). Foram entregues 15 pontos, com 13,6 h registradas, incluindo 0,5 h da retrospectiva (RECON-26). A RECON-18 (4 pontos) passou para a Sprint 4. A diferença de 11,4 h entre a capacidade e as horas registradas se decompõe em 6 h de plano abaixo da capacidade, 4 h da RECON-18 não entregue e 1,4 h de histórias abaixo da estimativa.
- **Causa:** fato: a decomposição acima. O Bruno atribui a diferença a histórias mais rápidas, e a conta mostra que isso responde por 1,4 h das 11,4 h.
- **O que fazemos agora:** ao planejar a sprint, comparar o total estimado com a capacidade (5 h por dia útil) e decidir de propósito a folga. Quando o planejado termina antes do fim da sprint, o trabalho seguinte do backlog da release entra, dentro do escopo do R1 (regra de escopo do Charter). O planejamento da Sprint 4, na segunda, aplica isso.

## O que deu certo

### S03-11 Conferir "Last updated" antes de rodar

- **Contexto:** 25/11, depois de atualizar o secret no GitHub.
- **O que aconteceu:** a dica "Last updated" do secret mostrou a hora da criação original (16:03), e não a da atualização. Isso revelou que o novo valor não tinha entrado ali (S03-01).
- **Por que funcionou:** fato: a dica mostra a hora exata da última alteração.
- **O que fazemos agora:** conferir a dica toda vez que se troca um secret, antes de rodar o workflow.

### S03-12 Testar local antes do CI

- **Contexto:** 25/11, validação da autenticação.
- **O que aconteceu:** a autenticação foi testada na máquina local antes do GitHub Actions. Os problemas dos escopos (S03-02) e do arquivo de perfil (S03-04) apareceram aí. O primeiro run no Actions terminou com sucesso em 16 s.
- **Por que funcionou:** fato: o teste local isolou o mecanismo, sem as variáveis do pipeline.
- **O que fazemos agora:** testar o mecanismo local e só depois levá-lo ao pipeline.

### S03-13 Rotação rápida do secret exposto

- **Contexto:** 25/11, depois do incidente da S03-01.
- **O que aconteceu:** o secret exposto foi apagado no Databricks e um novo foi gerado e colado na aba correta no mesmo dia. A lista de secrets do service principal ficou com um só.
- **Por que funcionou:** fato: a lista foi conferida depois da troca.
- **O que fazemos agora:** segredo exposto é rotacionado na hora, e confere-se que só o novo existe. O secret atual vence em 23/02/2027 (rotação descrita no registro da V-10).

### S03-14 Gatilho `push` temporário e teste do `workflow_dispatch` na `main`

- **Contexto:** 25 e 26/11, teste do workflow antes e depois do merge.
- **O que aconteceu:** segundo a documentação do GitHub, o botão "Run workflow" só aparece com o arquivo na branch padrão. O workflow ganhou um gatilho `push` temporário na branch da história, o que permitiu os runs #1 e #2 antes do merge. O gatilho saiu no PR, e o `workflow_dispatch` foi testado na `main` (run #3, 21 s, sucesso).
- **Por que funcionou:** fato: a documentação e os três runs verdes.
- **O que fazemos agora:** em workflow novo, usar `push` temporário na branch da história, removê-lo antes do merge e testar o gatilho manual na `main`.

### S03-15 Cada teste desfaz o que cria

- **Contexto:** 25/11, workflow e testes locais.
- **O que aconteceu:** o workflow termina com o passo `destroy`, que roda mesmo se um passo anterior falhar (`if: always()` com o deploy não ignorado). O `token-cache.json` do teste local foi removido ao fim.
- **Por que funcionou:** fato: o passo existe e os runs ficaram verdes. Em 26/11 isso foi confirmado no Databricks: a busca por `hello-recon` em Jobs & Pipelines veio vazia, e o log de auditoria mostra um `delete` depois de cada `create` do SP (registro da V-10).
- **O que fazemos agora:** todo teste termina com limpeza e com a conferência de que o ambiente voltou ao estado inicial.

### S03-16 Parar no tempo previsto e deixar o estado registrado

- **Contexto:** 25/11, 2h50 de trabalho na RECON-24 e 20 minutos restantes no dia.
- **O que aconteceu:** o teste foi interrompido e o estado foi gravado na nota do Project, com os achados, as pendências e o plano do passo seguinte. O trabalho seguiu no dia 26/11.
- **Por que funcionou:** suposição: o registro do estado evitou refazer verificações já feitas. O que se observou foi a nota completa e o trabalho retomado sem perda de achados.
- **O que fazemos agora:** ao fim de cada bloco, parar, registrar o estado e as pendências, e só então encerrar.

### S03-17 Ler a área Annotations do run

- **Contexto:** 25/11, run #1.
- **O que aconteceu:** o run #1 avisou que o Node.js 20 está obsoleto no `actions/checkout@v4`. A versão foi trocada para `@v5` (Node 24), e os runs #2 e #3 saíram sem avisos.
- **Por que funcionou:** fato: o aviso ficou na área Annotations, e a página do run foi lida além do status verde.
- **O que fazemos agora:** ler a área Annotations de cada run e tratar os avisos.

### S03-21 Abrir a documentação antes de escrever os ADRs

- **Contexto:** 27/11, ADR-0003 a ADR-0007.
- **O que aconteceu:** as páginas de documentação citadas (`MERGE`, `REPLACE WHERE`, Auto Loader, `COPY INTO` e o guia do Spark SQL) foram abertas antes de entrar nos ADRs, e cada afirmação saiu com o que a página diz e o que ela não diz. A página do `REPLACE WHERE` avisa que uma origem vazia pode apagar linhas, e a do `MERGE` avisa que uma linha de destino com mais de uma correspondência pode falhar. A do Auto Loader não diz o que acontece com o checkpoint apagado, e a do `COPY INTO` não explica como controla os arquivos já carregados. Os ADRs marcam tudo isso como não testado no projeto.
- **Por que funcionou:** fato: as ressalvas das páginas entraram nas alternativas e nas consequências, por exemplo no descarte da Gold por `REPLACE WHERE` em janela de datas.
- **O que fazemos agora:** manter a regra da S03-03: abrir a página antes de citar, e registrar como lacuna o que ela não diz.
