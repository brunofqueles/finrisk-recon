# V-06: Git folder do Databricks

Registro do teste de commit e push feito a partir do Git folder do Databricks Free Edition em 11/11/2026.

## Resultado

- Clone de repositório privado, commit, push e pull funcionam a partir do Git folder.
- O Git folder foi criado com a credencial padrão do workspace. Para usar o token fine-grained (restrito ao `finrisk-recon`, Contents: Read and write), é preciso escolhê-lo em Git settings, no dropdown "Git credential" do Git folder.
- A primeira tentativa com o token falhou com "Invalid Git provider credential". Depois de regenerar o token e recadastrar a credencial, o pull funcionou.
- A credencial padrão não deve ser trocada, pois é usada por jobs e pelos outros Git folders.