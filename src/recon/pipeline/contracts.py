"""Contratos de dados das fontes S1 a S4 (RECON-53).

O `sources.py` continua sendo a única definição que o DDL e a ingestão usam. Este módulo deriva
dele o contrato de cada fonte (campos, tipos, obrigatoriedade, domínios e chaves) e grava os
arquivos de `data_contracts/`, um por fonte, com o nome do Volume de chegada. Os arquivos são
gerados: não se editam à mão. Um teste compara cada arquivo com o contrato gerado e falha no CI
se algum divergir do `sources.py`. Não importa pyspark.

Regenerar depois de mudar o `sources.py` (na raiz do repositório, no PowerShell):

    $env:PYTHONPATH = "src"; python -m recon.pipeline.contracts

A versão de cada contrato (`CONTRACT_VERSIONS`) é mudada à mão; nenhum teste obriga a mudança.
"""

import json
import sys
from pathlib import Path

from recon.pipeline.sources import (
    CONTROL_TYPES,
    S1_SOURCES,
    S2_S3_SOURCES,
    S4_SOURCES,
    SEPARATOR,
    TYPE_FORMATS,
    Column,
    Source,
)

DEFAULT_FOLDER = Path(__file__).resolve().parents[3] / "data_contracts"

GENERATED_FROM = "src/recon/pipeline/sources.py"

# Um contrato por Volume de chegada (S1: s1_gateway, S2: s2_liquidacao, S3: s3_extrato e S4:
# s4_cadastros). Versão MAJOR.MINOR.PATCH, mudada à mão: MAJOR quando uma coluna sai, muda de nome
# ou de tipo, ou passa a ser obrigatória; MINOR quando entra uma coluna opcional; PATCH nos demais
# ajustes que não mudam o que a fonte envia.
CONTRACT_VERSIONS = {
    "s1_gateway": "1.0.0",
    "s2_liquidacao": "1.0.0",
    "s3_extrato": "1.0.0",
    "s4_cadastros": "1.0.0",
}

# Prefixo da chave de origem de um ajuste do S2 sem transação (o mesmo literal está em silver.py).
ORIGIN_FALLBACK_PREFIX = "PAYMENT:"

NOT_COVERED = (
    "padrão completo do nome do arquivo (data e sequência): o contrato guarda só o prefixo",
    "conteúdo que define duplicidade e nomes das tabelas (detalhes da ingestão, não da fonte)",
    "descrições de negócio por coluna (dicionário de dados)",
)
NOT_COVERED_CONTROL_RECORDS = (
    "layout das linhas H e T (campos e totais de controle): decisão do modelo ainda em aberto"
)


def column_contract(column: Column, position: int | None) -> dict:
    """Uma coluna: posição (só em CSV), tipo, obrigatoriedade, domínio e formato do texto."""
    result: dict = {}
    if position is not None:
        result["position"] = position
    result["name"] = column.name
    result["type"] = column.sql_type
    result["required"] = column.required
    if column.required_in:
        result["required_in"] = list(column.required_in)
    if column.domain:
        result["domain"] = list(column.domain)
    pattern = TYPE_FORMATS.get(column.sql_type)
    if pattern:
        result["pattern"] = pattern
    return result


def derived_keys(source: Source) -> list[dict]:
    """Chaves que a ingestão calcula (RN-01) e que o grão pode usar."""
    keys: list[dict] = []
    if source.transaction_key_from:
        keys.append(
            {
                "name": "transaction_key",
                "rule": "RN-01",
                "components": list(source.transaction_key_from),
                "null_when_any_component_is_null": True,
            }
        )
    if source.origin_fallback:
        keys.append(
            {
                "name": "origin_key",
                "value": "transaction_key",
                "fallback_when_null": f"{ORIGIN_FALLBACK_PREFIX}<{source.origin_fallback}>",
            }
        )
    return keys


def entity_contract(source: Source) -> dict:
    """O contrato de uma entidade: o arquivo, as colunas, o grão, as chaves derivadas e as regras."""
    is_csv = source.file_format == "csv"
    entity: dict = {
        "name": source.entity,
        "file_format": source.file_format,
        "file_prefix": source.file_prefix,
    }
    if is_csv:
        entity["separator"] = SEPARATOR
        if not source.record_types:
            # Só as entidades do S4 começam o arquivo com a linha de nomes das colunas.
            entity["header_line"] = source.header
    if source.record_types:
        entity["record_types"] = list(source.record_types)
        entity["control_record_types"] = list(CONTROL_TYPES)
    entity["columns"] = [
        column_contract(column, position if is_csv else None)
        for position, column in enumerate(source.columns, start=1)
    ]
    entity["grain"] = list(source.grain)
    keys = derived_keys(source)
    if keys:
        entity["derived_keys"] = keys
    if source.net_check:
        check = source.net_check
        entity["rules"] = [
            {
                "id": "RN-10",
                "type": "net_equals_gross_minus_fee",
                "record_type": check.record_type,
                "gross": check.gross,
                "fee": check.fee,
                "net": check.net,
            }
        ]
    return entity


def build_contracts() -> dict[str, dict]:
    """Os contratos, na ordem S1, S2, S3 e S4, por nome de Volume de chegada."""
    grouped: dict[str, list[Source]] = {}
    for source in (*S1_SOURCES, *S2_S3_SOURCES, *S4_SOURCES):
        grouped.setdefault(source.volume, []).append(source)
    contracts = {}
    for volume, sources in grouped.items():
        not_covered = list(NOT_COVERED)
        if any(source.record_types for source in sources):
            not_covered.insert(0, NOT_COVERED_CONTROL_RECORDS)
        contracts[volume] = {
            "contract_version": CONTRACT_VERSIONS[volume],
            "source": sources[0].code.upper(),
            "landing_volume": volume,
            "generated_from": GENERATED_FROM,
            "entities": [entity_contract(source) for source in sources],
            "not_covered": not_covered,
        }
    return contracts


# Listas simples mais longas que isso vão uma por linha (por exemplo, `not_covered`).
LINE_LIMIT = 120


def _is_scalar(value) -> bool:
    return value is None or isinstance(value, str | int | float | bool)


def _is_flat(value) -> bool:
    """Objeto só com valores simples ou listas de valores simples: cabe numa linha."""
    return isinstance(value, dict) and all(
        _is_scalar(item) or (isinstance(item, list) and all(_is_scalar(i) for i in item))
        for item in value.values()
    )


def _inline(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _format(value, depth: int) -> str:
    pad = "  " * depth
    if isinstance(value, dict):
        if _is_flat(value):
            return _inline(value)
        rows = [f"{pad}  {_inline(key)}: {_format(item, depth + 1)}" for key, item in value.items()]
        return "{\n" + ",\n".join(rows) + f"\n{pad}}}"
    if isinstance(value, list):
        if all(_is_scalar(item) for item in value) and len(pad) + len(_inline(value)) <= LINE_LIMIT:
            return _inline(value)
        rows = [f"{pad}  {_format(item, depth + 1)}" for item in value]
        return "[\n" + ",\n".join(rows) + f"\n{pad}]"
    return _inline(value)


def render(contract: dict) -> str:
    """JSON legível: uma coluna por linha, listas curtas na própria linha, terminado em LF."""
    return _format(contract, 0) + "\n"


def write_contracts(folder: Path = DEFAULT_FOLDER) -> list[Path]:
    """Grava um arquivo `<volume>.json` por fonte, sempre com fim de linha LF."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, contract in build_contracts().items():
        path = folder / f"{name}.json"
        path.write_text(render(contract), encoding="utf-8", newline="\n")
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    folder = Path(args[0]) if args else DEFAULT_FOLDER
    for path in write_contracts(folder):
        print(f"gravado: {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
