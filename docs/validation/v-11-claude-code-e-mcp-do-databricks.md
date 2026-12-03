# V-11: Claude Code conectado ao Databricks Free pelo servidor MCP gerenciado

Registro do teste feito em 02 e 03/12/2026 (RECON-27). Responde à V-11 do Charter: o Claude Code consegue se conectar ao Databricks Free pelo servidor MCP do Databricks, para acelerar o desenvolvimento? O teste foi somente leitura, em `dev`, com um service principal (SP) separado do da CI.

## Resultado

- **Sim, funciona no Free, com os limites abaixo.** O servidor MCP gerenciado de SQL do workspace (`/api/2.0/mcp/sql`) respondeu no Free. O Claude Code 2.1.231, no Windows, conectou a ele como o SP `finrisk-recon-mcp-ro`: o `/mcp` mostrou `connected · 3 tools`.
- **Leitura:** um `SELECT` em `recon_dev.information_schema.schemata`, pedido ao Claude Code, terminou com sucesso e devolveu os 2 schemas do catálogo (`default` e `information_schema`). O `recon_dev` ainda não tem tabelas de dados (a geração é da F1), então nenhuma tabela real foi lida.
- **Escrita negada, em duas camadas:** a ferramenta somente leitura bloqueia na sessão, e a ferramenta de escrita esbarra nos privilégios do Unity Catalog. Pelo Claude Code, um `CREATE TABLE` foi negado. A listagem dos schemas e tabelas do `recon_dev` ao final mostrou só `default` e `information_schema`: nada foi criado.
- **Evidência:** as ações do SP aparecem em `system.access.audit` e em `system.query.history` (seção "Evidências do log de auditoria e do histórico de consultas").
- **Limites que pesam:** o servidor devolve falha com `isError: false`, e o token OAuth do SP dura 1 hora, sem renovação automática nesta configuração. O plano B (servidor MCP próprio) não foi necessário.

## O que foi testado

1. SP novo, sem admin, só com `USE CATALOG`, `USE SCHEMA` e `SELECT` em `recon_dev`.
2. Secret OAuth do SP e token M2M pedido ao endpoint `/oidc/v1/token`.
3. Chamadas diretas ao endpoint MCP, em PowerShell, como o SP: `tools/list`, `SHOW SCHEMAS` e três escritas (`CREATE TABLE` e `CREATE SCHEMA` pela `execute_sql`; `CREATE TABLE` pela `execute_sql_read_only`).
4. Claude Code com um `.mcp.json` de projeto, numa pasta fora do repositório: conexão, um `SELECT` pela `execute_sql_read_only` e um `CREATE TABLE` pela `execute_sql`. Cada chamada de ferramenta foi aprovada uma a uma.
5. Conferência no `system.access.audit` e no `system.query.history`, e listagem dos objetos do `recon_dev` ao final.

## Configuração que funcionou

| Item | Valor |
|---|---|
| Servidor | `POST https://<URL do workspace>/api/2.0/mcp/sql` (HTTP com JSON-RPC), `DatabricksMCPServer` 0.1.0, protocolo `2025-03-26`. Cabeçalhos `Authorization: Bearer <token>` e `Accept: application/json, text/event-stream` |
| Identidade | SP `finrisk-recon-mcp-ro`, separado do `finrisk-recon-ci`, sem permissão de admin, no grupo `users`, com os direitos de acesso padrão (Databricks SQL, Workspace e Consumer). Se o mínimo funcionaria com menos, não foi testado |
| Privilégios | `USE CATALOG`, `USE SCHEMA` e `SELECT` no catálogo `recon_dev`, concedidos no catálogo. O `grants get-effective` mostrou só esses três para o SP, e os privilégios do SP da CI ficaram iguais |
| Warehouse | O "Serverless Starter Warehouse" (2X-Small), o único do Free, com "All workspace users: Can use". Nada foi alterado nele; o SP executou SQL nele sem permissão própria |
| Credencial | Secret OAuth sem escopos, criado em 03/12/2026 com validade até 10/12/2026 e **apagado ao fim do teste** (a aba Secrets ficou vazia). O token é pedido ao endpoint `/oidc/v1/token`, com autenticação `Basic` (`client_id:secret`) e corpo `grant_type=client_credentials&scope=all-apis`, e vale 3600 s |
| Claude Code | 2.1.231, no Windows |
| `.mcp.json` | De projeto, numa pasta de teste fora do repositório (abaixo) |

```json
{"mcpServers":{"databricks-sql-ro":{"type":"http","url":"https://<URL do workspace>/api/2.0/mcp/sql","headers":{"Authorization":"Bearer ${MCP_RO_TOKEN}"}}}}
```

## Achados

**Fatos**

1. O endpoint do servidor MCP gerenciado respondeu no Free. O `initialize` devolveu HTTP 200 em 02/12, com a identidade do usuário (login OAuth de usuário); em 03/12, o `tools/list` e as consultas funcionaram com o SP. A documentação do Databricks, lida em 02/12, condiciona o servidor gerenciado a uma prévia habilitada pelo administrador. Essa opção não aparece na interface do Free, e o endpoint respondeu mesmo assim. O motivo não foi investigado.
2. O servidor expõe 3 ferramentas: `execute_sql` (aceita `SELECT`, `INSERT`, `UPDATE`, `CREATE TABLE`, `ALTER TABLE` e outras; marcada como destrutiva), `execute_sql_read_only` (marcada como somente leitura) e `poll_sql_result` (somente leitura, consulta o resultado por `statement_id`). Nenhuma recebe o warehouse como parâmetro: o servidor escolhe.
3. **Falha volta como sucesso aparente.** Uma instrução que falha devolve HTTP 200 e `isError: false`; o erro vem em `status.state = FAILED`, com `error_code`, mensagem e `sql_state`. Um cliente que olha só o `isError` conclui que deu certo. No teste com o Claude Code, o modelo leu o `FAILED`, mas o prompt pedia o `status.state` e avisava que a negação era esperada. Sem esse empurrão, não foi testado.
4. **Duas camadas contra escrita.** (a) A `execute_sql_read_only` abre uma sessão somente leitura: `[OP_NOT_SUPPORTED_READ_ONLY] ... not supported in read-only session mode` (SQLSTATE 42KD1). (b) A `execute_sql` chega ao Unity Catalog, que nega: `PERMISSION_DENIED: Principal 'finrisk-recon-mcp-ro' does not have CREATE TABLE on Schema 'recon_dev.default'` e `... CREATE SCHEMA on Catalog 'recon_dev'` (SQLSTATE 42501). Na camada (a), só `CREATE TABLE` foi testado.
5. A mensagem do Unity Catalog cita o principal pelo nome (`finrisk-recon-mcp-ro`): as chamadas do Claude Code rodaram como o SP.
6. O Claude Code 2.1.231 expandiu `${MCP_RO_TOKEN}` em `headers` e conectou.
7. O `databricks auth token` da CLI serve só para login de usuário (U2M); o token do SP foi pedido direto ao endpoint `/oidc/v1/token`. O `databricks api post` não tem opção de cabeçalho.
8. Um processo herda as variáveis de ambiente da janela que o abre. Por isso o secret foi guardado numa variável do PowerShell (que o processo filho não herda) antes de abrir o Claude Code; só o token de 1 hora ficou no ambiente.
9. O MCP aparece no `audit` como `service_name = 'managedMcp'` (ação `mcpRequest`), e as negações, como `unityCatalog` com status 403. O filtro `service_name = 'jobs'`, usado na V-10, não mostra nada disso.
10. O `audit` publicou os eventos em mais de ~6 min e menos de ~15 min (duas observações, não uma medição sistemática).

**Suposições**

- O servidor gerenciado está habilitado por padrão no Free (hipótese; contradiz o que a documentação dizia e não foi confirmada).
- O SP executa SQL no warehouse porque herda "Can use" do grupo `users` (inferência; a permissão não foi dada ao SP diretamente).
- Na via somente leitura, o `audit` não mostra o 403 do Unity Catalog porque o bloqueio ocorre antes de ele tentar criar (inferência pela ausência do evento).
- O 405 do `managedMcp` no handshake do Claude Code é, provavelmente, a tentativa de abrir um fluxo GET que o servidor não suporta (inferência; o `request_params` não foi consultado).
- A proteção em duas camadas vale também para `INSERT`, `UPDATE` e `DROP` (não testado).

## O que não foi testado

- Renovação automática do token (`headersHelper` do Claude Code). Em 03/12/2026 decidiu-se deixá-la fora do teste. Segundo a documentação do Claude Code (lida em 03/12), o `headersHelper` roda a cada conexão, com limite de 10 s, e num `.mcp.json` de projeto o Claude Code remove do ambiente do comando as variáveis com nomes de credencial (como `TOKEN` e `SECRET`); nos escopos local e de usuário isso não ocorre.
- `INSERT`, `UPDATE` e `DROP` pela ferramenta somente leitura.
- Leitura de uma tabela de dados real (o `recon_dev` só tem os schemas `default` e `information_schema`).
- Se o SP funciona com menos direitos de acesso do que os padrões.
- Bloquear a `execute_sql` nas permissões do Claude Code como defesa adicional.
- Outras versões do Claude Code e outros sistemas operacionais: só a 2.1.231 no Windows.
- O consumo da cota diária do Free por essas consultas (a cota ainda não foi medida no projeto).

## Evidências do log de auditoria e do histórico de consultas

Conferência de 03/12/2026 nas tabelas `system.access.audit` e `system.query.history`, filtrando pelo Application ID do SP. Horários em UTC; no horário de Brasília, subtrair 3 horas.

**Fatos**

1. O SP aparece em `user_identity.email` pelo Application ID (como na V-10) e em `executed_by` no histórico.
2. Todos os eventos do SP desde 02/12 correspondem a algo feito de propósito no teste. Isso vale só para eventos atribuídos ao Application ID, e as duas listagens couberam abaixo do `LIMIT` de 100.
3. Eventos do `audit` em 03/12. A coluna "Corresponde a" vem do que foi executado e do horário: a consulta não trouxe o texto das chamadas.

| Hora (UTC) | Serviço: ação | Status | Corresponde a |
|---|---|---|---|
| 17:12 | `workspace`: `mintOAuthToken` | 200 | Token do SP emitido |
| 17:13 | `managedMcp`: `mcpRequest` | 200 | `tools/list` |
| 17:23 | `unityCatalog`: `listSchemas`; `managedMcp`: `mcpRequest` | 200 | `SHOW SCHEMAS`, chamada direta |
| 17:24 | `unityCatalog`: `createStagingTable` e `createSchema` | **403** | `CREATE TABLE` e `CREATE SCHEMA` pela `execute_sql`, chamadas diretas |
| 17:24 | `managedMcp`: `mcpRequest`, sem 403 do `unityCatalog` | 200 | `CREATE TABLE` pela `execute_sql_read_only`, chamada direta |
| 17:36 | `managedMcp`: `mcpRequest` (4 eventos) | 200, 202, 405, 200 | Conexão do Claude Code |
| 17:49 | `unityCatalog`: `getInformationSchema`; `managedMcp`: `mcpRequest` | 200 | `SELECT` pelo Claude Code |
| 17:51 | `unityCatalog`: `createStagingTable`; `managedMcp`: `mcpRequest` | **403**, 200 | `CREATE TABLE` pelo Claude Code, negado |

O `mcpRequest` volta 200 mesmo quando a escrita é negada, o que é coerente com o `isError: false` (achado 3).

4. Instruções no `system.query.history`, todas com `executed_by` igual ao Application ID do SP. O histórico diz `FINISHED` onde a API do MCP diz `SUCCEEDED`; é o mesmo resultado. A coluna "Origem" vem do que foi executado: o histórico não registra a ferramenta.

| Hora (UTC) | Instrução | Origem | Status |
|---|---|---|---|
| 17:22:57 | `SHOW SCHEMAS IN recon_dev` | Chamada direta | `FINISHED` |
| 17:24:50 | `CREATE TABLE recon_dev.default.mcp_ro_teste (id INT)` | Direta, `execute_sql` | `FAILED` |
| 17:24:51 | `CREATE SCHEMA recon_dev.mcp_ro_teste` | Direta, `execute_sql` | `FAILED` |
| 17:24:51 | `CREATE TABLE recon_dev.default.mcp_ro_teste2 (id INT)` | Direta, `execute_sql_read_only` | `FAILED` |
| 17:49:12 | `SELECT schema_name FROM recon_dev.information_schema.schemata` | Claude Code, `execute_sql_read_only` | `FINISHED` |
| 17:51:06 | `CREATE TABLE recon_dev.default.v11_teste_escrita (id INT)` | Claude Code, `execute_sql` | `FAILED` |

## Como repetir e manter

1. Criar o SP no workspace, sem permissão de admin.
2. Dar o mínimo, no SQL Editor, como dono do catálogo:

```sql
GRANT USE CATALOG, USE SCHEMA, SELECT ON CATALOG recon_dev TO `<Application ID do SP>`;
```

3. Conferir com `databricks grants get-effective catalog recon_dev --profile <perfil>`: o SP deve ter só `USE_CATALOG`, `USE_SCHEMA` e `SELECT`.
4. Gerar um secret OAuth sem escopos (página do SP, aba Secrets). Colar só em prompt mascarado do PowerShell, nunca em chat, print ou arquivo, e limpar a área de transferência (Win+V). Guardar o secret numa variável do PowerShell, não de ambiente.
5. Pedir o token ao endpoint `/oidc/v1/token` (autenticação `Basic` com `client_id:secret`; corpo `grant_type=client_credentials&scope=all-apis`) e colocá-lo em `MCP_RO_TOKEN`, sem imprimi-lo.
6. Criar uma pasta de teste fora do repositório com o `.mcp.json` acima, entrar nela e abrir o `claude`. Aprovar o servidor só para este projeto (não "todos os servidores") e conferir o `/mcp`.
7. Aprovar cada chamada de ferramenta uma vez (não escolher "don't ask again"), conferindo o nome da ferramenta e a query.
8. Conferir o `audit` depois de ~15 minutos:

```sql
SELECT event_time, service_name, action_name, response.status_code AS status_code
FROM system.access.audit
WHERE event_date >= current_date() - 1
  AND user_identity.email = '<Application ID do SP>'
ORDER BY event_time
LIMIT 100
```

9. Ao terminar: apagar o secret (a aba Secrets deve ficar vazia), fechar a janela do PowerShell (descarta as variáveis), limpar a área de transferência e apagar a pasta de teste.

## Riscos

- O token fica no ambiente da sessão do Claude Code e é visível ao modelo e ao shell dele. Vale 1 hora, e o SP só tem `SELECT`.
- A `execute_sql` está na lista de ferramentas. Se o SP ganhar mais privilégios, o Claude Code passa a poder escrever; manter o SP só com leitura.
- Cada consulta usa o warehouse e a cota diária do Free, que ainda não foi medida.
- O Charter registrava o servidor MCP do Databricks como Beta, controlado por administrador: o comportamento pode mudar sem aviso.

## Referências

- Charter: V-11, na seção 11.
- Jira: RECON-27.
- Documentação do Claude Code sobre MCP: https://code.claude.com/docs/en/mcp
