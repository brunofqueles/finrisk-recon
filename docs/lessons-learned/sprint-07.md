# Lições aprendidas: Sprint 7 (28 a 31/12/2026)

Registro feito na rotina de 31/12/2026 (RECON-68), no último dia da sprint. Os fatos vêm dos registros em `docs/validation/`, dos comentários do Jira, do Git e da API pública do GitHub; o que não foi conferido sai marcado como suposição. O modelo e as regras de escrita estão em `README.md`.

## O que deu errado

### S07-01 O CI do PR #46 ficou quase 3 h na fila

- **Contexto:** 30/12, PR #46 (RECON-58, tabela de execuções completa).
- **O que aconteceu:** a primeira tentativa do CI ficou 1h17 em fila, sem runner atribuído, e foi cancelada. A segunda tentativa, disparada logo depois, esperou 1h41 antes de começar e rodou em 6 min 31 s. O CI ficou verde à noite de 30/12 e o merge saiu em 31/12. O assistente propôs cancelar e rodar de novo como saída, e não adiantou. Nas outras PRs da sprint, o CI inteiro levou de 4 min 10 s a 7 min 56 s.
- **Causa:** fato: o job ficou aguardando runner (pela API pública do GitHub: status `queued` e nome do runner nulo). A causa da fila não foi confirmada. Suposição: falta de runner hospedado disponível no GitHub (não consultei a página de status do GitHub). Suposição: a espera empurrou o fechamento da RECON-58 para o dia seguinte; o Bruno não disse se pararia de qualquer forma.
- **O que fazemos agora:** a regra "merge só com CI verde" (S04-02) continua. Se um job passar de 15 min em `queued` (limite que eu escolhi, bem acima dos 4 a 8 min do CI nesta sprint), conferir pela API se há runner atribuído e dizer ao Bruno que é fila, e não falha do código. Não propor cancelar e rodar de novo como saída: aqui a segunda tentativa esperou mais que a primeira. Registrar a espera no comentário final da história.

### S07-02 Contei os arquivos da PR de cabeça

- **Contexto:** 30/12, abertura do PR #46 (RECON-58).
- **O que aconteceu:** o assistente informou 22 arquivos para a PR. A PR tem 21 (API do GitHub: 21 arquivos, +1.323 e −72). O número veio de memória, e o `git diff --stat` estava à mão.
- **Causa:** fato: contagem feita sem reler a fonte, o mesmo padrão da S06-08 (contagem do `git status`).
- **O que fazemos agora:** número de arquivos, de linhas ou de testes só sai de um comando (`git diff --stat`, `git status --short`, a saída do `pytest`), e a mensagem diz de onde veio. A regra da S06-08 já existia e não evitou a repetição.

### S07-03 Horas informadas sem dizer o que contam, pela terceira sprint seguida

- **Contexto:** fechamento da RECON-58, da RECON-56 e da RECON-53, todas em 31/12.
- **O que aconteceu:** na RECON-58, o Bruno informou 2h00 como o total de 30 e 31/12. O assistente leu como só da RECON-58 e avisou na mensagem, mas o comentário final só diz "somando 30 e 31/12" e não registra essa leitura. Na RECON-56, o número veio sem dizer se incluía outro trabalho; o assistente leu como só da RECON-56 e a suposição ficou escrita no comentário final. Na RECON-53, o Bruno marcou "Inclui outro trabalho" e, perguntado qual era e quanto era só da RECON-53, respondeu "0h50" de novo, sem nomear o outro trabalho; a leitura (só da RECON-53) ficou escrita no comentário final.
- **Causa:** fato: a pergunta de horas aceitava um número único, e a opção "Inclui outro trabalho" não obrigava a dizer qual trabalho nem quanto. Suposição: repetir a mesma pergunta, sem mudar a forma, devolve a mesma resposta (não testado).
- **O que fazemos agora:** vale a regra da S06-05. Acrescenta-se que toda leitura do assistente sobre o que o número conta entra no comentário final (a RECON-58 não registrou). Proposta, a testar na RECON-69: pedir dois números separados, as horas só desta história e as horas de outro trabalho incluídas (0h00 se não houver, com o nome do trabalho se houver).

### S07-04 O comentário de início afirmou uma dependência sem ler o código

- **Contexto:** 31/12, início da RECON-53 (contratos de dados).
- **O que aconteceu:** o comentário de início disse que o critério 8 do Charter só se completa com a RECON-54 e a RECON-55. Ao ler o `silver.py`, o assistente viu que a Silver já aplica o contrato (número de campos, obrigatoriedade, formato, domínio e a RN-10) e que uma linha inválida derruba a tarefa. O que falta é a ingestão ler os arquivos de contrato e registrar o resultado por regra (RECON-54, RECON-55 e a quarentena da C2). A afirmação foi corrigida no comentário final. Se isso fecha o critério 8 é decisão do Bruno e segue em aberto.
- **Causa:** fato: a afirmação foi escrita antes da leitura do código, o mesmo padrão da S03-03 e da S06-01.
- **O que fazemos agora:** antes de escrever, num comentário ou numa descrição, que uma história depende de outra ou que algo não está coberto, abrir o código e as histórias envolvidas. Vale também para o comentário de início, que fica no Jira; se errar, a correção vai no comentário final, como foi feito.

## O que deu certo

### S07-05 A prova de linhagem em job mostrou que o par só aparece quando a tarefa grava

- **Contexto:** 30 e 31/12, RECON-56 (linhagem do Volume à Gold em job).
- **O que aconteceu:** em 30/12, as tabelas de sistema de linhagem mostraram a cadeia Volume → Bronze → Silver → view `_current` → Gold para o S1, o S2 e o S3, com o job como entidade. O S4 gravou 0 linhas nas 6 tabelas nessa execução (`rows_written` 0 na `ops.executions`) e não deixou par de linhagem; o código só chama `insertInto` se houver linha nova. O S4 foi provado em duas datas: Volume → Bronze → Silver em 08/12 e Silver → view → Gold em 30/12.
- **Por que funcionou:** fato: a coincidência entre "não gravou" e "sem par" foi medida. Suposição: a causa é a linhagem ser registrada na escrita (inferência minha, sem forçar uma gravação vazia para testar).
- **O que fazemos agora:** para provar a linhagem de uma tarefa em job, usar uma execução que grave dado novo, ou provar em mais de uma data e dizer qual data prova qual ligação. Uma repetição idempotente (RN-11) não deixa par. Registro: `docs/validation/recon-56-linhagem-em-jobs.md`.

### S07-06 Simular a cópia de trabalho com CRLF achou um teste que falharia no Windows

- **Contexto:** 31/12, RECON-53, antes da entrega dos arquivos.
- **O que aconteceu:** a cópia de trabalho do Bruno usa CRLF (`autocrlf` no Windows) e o Git guarda LF no blob. Antes da entrega, o assistente trocou o fim de linha dos quatro JSON de contrato para CRLF na cópia da nuvem e rodou os 53 testes novos: um teste meu, que lia os bytes e esperava LF, falharia no Windows. Foi trocado por um que só confere UTF-8 sem BOM, e o teste de divergência lê em modo texto. Depois do merge, a API do GitHub mostrou o módulo e os quatro JSON sem CR no blob.
- **Por que funcionou:** fato: a simulação reproduziu o ambiente de entrega, que o Linux da nuvem não reproduz (o mesmo tipo de lacuna da S06-07). Suposição: outro teste que leia bytes de arquivo versionado tem o mesmo risco.
- **O que fazemos agora:** testes que leem arquivos versionados leem em modo texto ou aceitam CRLF. Ao entregar arquivos de dados, rodar os testes numa cópia com CRLF antes de levar para a pasta do Bruno e, depois, rodar na cópia dele.

### S07-07 Alterações propositais continuaram achando buracos: 2 de 39 escaparam na primeira rodada

- **Contexto:** 29 a 31/12, RECON-42, RECON-58 e RECON-53.
- **O que aconteceu:** na RECON-42, 16 alterações no módulo e 7 estragos no gabarito e na Gold de mentira foram todos pegos. Na RECON-58, 23 alterações foram todas pegas. Na RECON-53, 39 alterações foram feitas em dois modos; no modo B, 2 escaparam na primeira rodada (o caminho `generated_from` errado e a saída toda expandida em vez de uma coluna por linha). Entraram um teste novo e um teste reforçado, a rodada foi repetida e as 39 foram pegas.
- **Por que funcionou:** fato: a rodada mostrou dois testes que faltavam. Isso não prova comportamento no Databricks (S06-07 e S06-16).
- **O que fazemos agora:** manter a rodada curta antes do commit em módulo novo. Se algo escapar, escrever o teste, repetir a rodada e registrar o que escapou, e não só o resultado final.

### S07-08 A varredura antes de tornar o repositório público achou o que um repositório privado escondia

- **Contexto:** 28 e 29/12, RECON-74.
- **O que aconteceu:** a varredura, só de leitura, cobriu o histórico do Git (107 commits), as 44 PRs (títulos, descrições e comentários), os 37 logs de CI que existiam e a árvore da `main` (109 arquivos). Não achou token, endereço de workspace, identificador de aplicação, e-mail extra nem caminho local, exceto em 3 execuções do spike da V-10 (25 e 26/11) no Actions: os logs imprimiam o endereço do workspace (9 vezes) e o identificador do principal do CI (13 vezes), com o secret mascarado. As 3 execuções foram apagadas com a aprovação do Bruno (a opção "Delete workflow run" funcionou; "Delete all logs" não) e conferidas depois: 35 execuções de CI, o workflow da V-10 com 0 e as 3 páginas com 404.
- **Por que funcionou:** fato: a varredura incluiu os logs, e eram eles que tinham os identificadores. Suposição: o histórico de edição das descrições e dos comentários das PRs não foi conferido.
- **O que fazemos agora:** antes de tornar um repositório público, varrer histórico, PRs, logs de CI e árvore, só em leitura, e tratar os logs de spikes como parte da superfície pública. Apagar só com a aprovação do Bruno. Registro: `docs/validation/v-10-autenticacao-e-github-actions.md`.
