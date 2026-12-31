# Lições aprendidas

Registro do que deu certo e do que deu errado em cada sprint, com a causa e a regra que passamos a seguir. O objetivo é não repetir o erro e manter o que funcionou. As regras do dia a dia ficam no runbook (`docs/runbook/`), com a referência da lição que as originou.

## Quando registrar

- Ao fim de cada sprint, na retrospectiva de sexta, no arquivo `sprint-NN.md`.
- Logo depois de um erro ou incidente que custou tempo, para não depender da memória. A retrospectiva completa o arquivo.

## Modelo de cada lição

O identificador é `S` + número da sprint + sequencial (`S03-01`).

```
### SNN-NN Título curto

- **Contexto:** onde e quando aconteceu.
- **O que aconteceu:** os fatos, em ordem.
- **Causa (ou por que funcionou):** o que se sabe (fato) e o que se supõe (suposição), separados.
- **O que fazemos agora:** a regra ou a ação, com a referência ao runbook, ao registro de validação ou ao ADR.
```

## Regras de escrita

- **Fato** é o que foi observado (tela, log, documentação). **Suposição** é o que não foi confirmado, e sempre vem marcada como tal.
- Nunca registrar valores de segredo, endereço do workspace, identificador de aplicação ou print com esses dados. Basta dizer o que aconteceu.
- Uma lição trata de um assunto. Se tem duas causas, são duas lições.

## Índice

| Arquivo | Período | Lições |
|---|---|---|
| `sprint-03.md` | 23 a 27/11/2026 | S03-01 a S03-22 |
| `sprint-04.md` | 30/11 a 04/12/2026 | S04-01 a S04-23 |
| `sprint-05.md` | 07 a 11/12/2026 | S05-01 a S05-12 |
| `sprint-06.md` | 14 a 18/12/2026 | S06-01 a S06-17 |
| `sprint-07.md` | 28 a 31/12/2026 | S07-01 a S07-08 |
