"""Gerador de dados sintéticos das fontes S1 a S4 (RECON-35).

Os dados de um dia são uma função pura de (semente, data): a mesma entrada gera os mesmos bytes,
o que torna a geração idempotente (RN-11) e o QA reprodutível. Só biblioteca padrão.
"""
