"""Testes dos contratos de dados das fontes S1 a S4 (RECON-53), sem Spark."""

import dataclasses
import json
import re
from pathlib import Path

import pytest

from recon.pipeline import contracts
from recon.pipeline.sources import (
    CONTROL_TYPES,
    S1_GATEWAY_EVENTS,
    S1_SOURCES,
    S2_S3_SOURCES,
    S3_BANK_ENTRIES,
    S4_SOURCES,
    TYPE_FORMATS,
    Column,
)

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data_contracts"
ALL_SOURCES = (*S1_SOURCES, *S2_S3_SOURCES, *S4_SOURCES)
NAMES = ("s1_gateway", "s2_liquidacao", "s3_extrato", "s4_cadastros")


def entities():
    """Cada entidade do `sources.py` com o seu contrato, na ordem do contrato."""
    built = contracts.build_contracts()
    by_name = {
        entity["name"]: entity for contract in built.values() for entity in contract["entities"]
    }
    return [(source, by_name[source.entity]) for source in ALL_SOURCES]


def entity_of(source):
    return next(entity for candidate, entity in entities() if candidate is source)


# --- arquivos versionados --------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_committed_file_is_exactly_the_generated_contract(name):
    committed = (FOLDER / f"{name}.json").read_text(encoding="utf-8")

    assert committed == contracts.render(contracts.build_contracts()[name]), (
        f"data_contracts/{name}.json diverge do sources.py: regenere com "
        '`$env:PYTHONPATH = "src"; python -m recon.pipeline.contracts`'
    )


def test_folder_has_only_the_four_contracts_and_the_readme():
    assert {path.name for path in FOLDER.iterdir()} == {f"{n}.json" for n in NAMES} | {"README.md"}


def test_committed_files_are_utf8_without_bom():
    # O fim de linha não entra aqui: no Windows o `git` entrega CRLF na cópia de trabalho, e o
    # teste de divergência acima lê em modo texto, que unifica o fim de linha.
    for name in NAMES:
        raw = (FOLDER / f"{name}.json").read_bytes()

        assert not raw.startswith(b"\xef\xbb\xbf")
        raw.decode("utf-8")


def test_generated_from_points_to_a_file_that_exists():
    for contract in contracts.build_contracts().values():
        assert (ROOT / contract["generated_from"]).is_file()


def test_one_contract_per_source_named_after_its_landing_volume():
    built = contracts.build_contracts()

    assert tuple(built) == NAMES
    assert [contract["source"] for contract in built.values()] == ["S1", "S2", "S3", "S4"]
    assert all(contract["landing_volume"] == name for name, contract in built.items())


def test_s4_contract_has_its_three_entities_in_order():
    s4 = contracts.build_contracts()["s4_cadastros"]

    assert [entity["name"] for entity in s4["entities"]] == ["merchants", "contracts", "calendar"]
    assert [len(contracts.build_contracts()[n]["entities"]) for n in NAMES] == [1, 1, 1, 3]


def test_every_contract_has_a_version_in_major_minor_patch_form():
    assert set(contracts.CONTRACT_VERSIONS) == set(NAMES)
    for contract in contracts.build_contracts().values():
        assert re.fullmatch(r"\d+\.\d+\.\d+", contract["contract_version"])


def test_a_new_volume_without_a_version_fails_loudly(monkeypatch):
    monkeypatch.setattr(contracts, "CONTRACT_VERSIONS", {"s1_gateway": "1.0.0"})

    with pytest.raises(KeyError):
        contracts.build_contracts()


# --- o contrato reflete o sources.py ---------------------------------------------------------


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda source: source.table_name)
def test_columns_follow_sources_in_order_with_type_required_and_domain(source):
    entity = entity_of(source)

    columns = entity["columns"]
    assert [c["name"] for c in columns] == [c.name for c in source.columns]
    assert [c["type"] for c in columns] == [c.sql_type for c in source.columns]
    assert [c["required"] for c in columns] == [c.required for c in source.columns]
    assert [c.get("required_in", []) for c in columns] == [
        list(c.required_in) for c in source.columns
    ]
    assert [c.get("domain", []) for c in columns] == [list(c.domain) for c in source.columns]


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda source: source.table_name)
def test_pattern_is_the_text_format_of_the_type_and_only_for_typed_columns(source):
    entity = entity_of(source)

    for column, contract in zip(source.columns, entity["columns"], strict=True):
        assert contract.get("pattern") == TYPE_FORMATS.get(column.sql_type)
        assert ("pattern" in contract) == (column.sql_type != "STRING")


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda source: source.table_name)
def test_grain_refers_to_columns_or_derived_keys(source):
    entity = entity_of(source)
    known = {c["name"] for c in entity["columns"]} | {
        key["name"] for key in entity.get("derived_keys", [])
    }

    assert entity["grain"] == list(source.grain)
    assert set(entity["grain"]) <= known


def test_csv_columns_have_position_from_one_and_json_columns_have_none():
    for source, entity in entities():
        positions = [c.get("position") for c in entity["columns"]]
        if source.file_format == "csv":
            assert positions == list(range(1, len(source.columns) + 1))
        else:
            assert positions == [None] * len(source.columns)


def test_file_layout_comes_from_each_source():
    for source, entity in entities():
        assert entity["file_format"] == source.file_format
        assert entity["file_prefix"] == source.file_prefix
        assert ("separator" in entity) == (source.file_format == "csv")


def test_only_s4_entities_have_the_header_line_and_it_is_the_column_names():
    for source, entity in entities():
        if source in S4_SOURCES:
            assert (
                entity["header_line"] == source.header == ";".join(c.name for c in source.columns)
            )
        else:
            assert "header_line" not in entity


def test_record_types_and_control_types_only_in_s2_and_s3():
    for source, entity in entities():
        if source in S2_S3_SOURCES:
            assert entity["record_types"] == list(source.record_types)
            assert entity["control_record_types"] == list(CONTROL_TYPES) == ["H", "T"]
        else:
            assert "record_types" not in entity
            assert "control_record_types" not in entity


def test_s1_has_transaction_key_without_origin_key():
    entity = dict((s.entity, e) for s, e in entities())["events"]

    assert entity["derived_keys"] == [
        {
            "name": "transaction_key",
            "rule": "RN-01",
            "components": ["merchant_id", "nsu", "authorization_code"],
            "null_when_any_component_is_null": True,
        }
    ]
    assert entity["grain"] == ["transaction_key", "event_type", "event_seq"]


def test_s2_has_transaction_key_origin_key_fallback_and_rn10():
    entity = dict((s.entity, e) for s, e in entities())["settlement_lines"]

    assert [key["name"] for key in entity["derived_keys"]] == ["transaction_key", "origin_key"]
    assert entity["derived_keys"][1] == {
        "name": "origin_key",
        "value": "transaction_key",
        "fallback_when_null": "PAYMENT:<payment_id>",
    }
    assert entity["rules"] == [
        {
            "id": "RN-10",
            "type": "net_equals_gross_minus_fee",
            "record_type": "I",
            "gross": "gross_amount",
            "fee": "fee_amount",
            "net": "net_amount",
        }
    ]


def test_s3_and_s4_have_no_derived_keys_and_no_rules():
    for source, entity in entities():
        if source in (S3_BANK_ENTRIES, *S4_SOURCES):
            assert "derived_keys" not in entity
            assert "rules" not in entity


def test_s2_conditional_columns_are_optional_but_required_in_their_record_type():
    entity = dict((s.entity, e) for s, e in entities())["settlement_lines"]
    columns = {c["name"]: c for c in entity["columns"]}

    assert columns["gross_amount"]["required"] is False
    assert columns["gross_amount"]["required_in"] == ["I"]
    assert columns["adjustment_type"]["required_in"] == ["A"]
    assert columns["net_amount"]["required"] is True
    assert "required_in" not in columns["net_amount"]


def test_not_covered_lists_control_records_only_for_s2_and_s3():
    built = contracts.build_contracts()

    for name, contract in built.items():
        mentions = [text for text in contract["not_covered"] if "linhas H e T" in text]
        assert bool(mentions) == (name in ("s2_liquidacao", "s3_extrato"))
        assert len(contract["not_covered"]) == len(contracts.NOT_COVERED) + len(mentions)


# --- o contrato muda quando o sources.py muda ------------------------------------------------


def changed_contract(source, replacement):
    return contracts.entity_contract(dataclasses.replace(source, columns=replacement))


def test_a_new_domain_value_changes_the_contract():
    columns = tuple(
        Column(
            "event_type", "STRING", domain=("AUTHORIZED", "CAPTURED", "CANCELLED", "REFUNDED", "X")
        )
        if c.name == "event_type"
        else c
        for c in S1_GATEWAY_EVENTS.columns
    )

    changed = changed_contract(S1_GATEWAY_EVENTS, columns)

    assert changed != contracts.entity_contract(S1_GATEWAY_EVENTS)
    assert contracts.render({"entities": [changed]}) != contracts.render(
        {"entities": [contracts.entity_contract(S1_GATEWAY_EVENTS)]}
    )


def test_a_new_optional_column_changes_the_contract():
    columns = (*S3_BANK_ENTRIES.columns, Column("extra", "STRING", required=False))

    changed = changed_contract(S3_BANK_ENTRIES, columns)

    assert [c["name"] for c in changed["columns"]][-1] == "extra"
    assert changed != contracts.entity_contract(S3_BANK_ENTRIES)


def test_a_type_change_changes_the_contract_and_its_pattern():
    columns = tuple(
        Column("amount", "INT") if c.name == "amount" else c for c in S3_BANK_ENTRIES.columns
    )

    changed = {c["name"]: c for c in changed_contract(S3_BANK_ENTRIES, columns)["columns"]}

    assert changed["amount"]["type"] == "INT"
    assert changed["amount"]["pattern"] == TYPE_FORMATS["INT"]


# --- JSON gerado -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_rendered_json_parses_back_to_the_same_contract(name):
    contract = contracts.build_contracts()[name]

    assert json.loads(contracts.render(contract)) == contract


def test_render_keeps_key_order_and_ends_with_one_lf():
    text = contracts.render(contracts.build_contracts()["s3_extrato"])

    assert list(json.loads(text)) == [
        "contract_version",
        "source",
        "landing_volume",
        "generated_from",
        "entities",
        "not_covered",
    ]
    assert text.endswith("}\n") and not text.endswith("\n\n")
    assert "\r" not in text


def test_render_puts_one_column_per_line_and_short_lists_inline():
    text = contracts.render(contracts.build_contracts()["s3_extrato"])
    lines = text.splitlines()

    one_line_columns = [line for line in lines if '"position":' in line and '"name":' in line]
    assert len(one_line_columns) == len(S3_BANK_ENTRIES.columns)
    assert '      "record_types": ["E"],' in lines
    assert any(line.startswith('    "layout das linhas H e T') for line in lines)


def test_render_is_stable_between_calls():
    contract = contracts.build_contracts()["s2_liquidacao"]

    assert contracts.render(contract) == contracts.render(contract)


def test_render_keeps_accents_as_utf8():
    text = contracts.render(contracts.build_contracts()["s3_extrato"])

    assert "decisão do modelo" in text and "\\u" not in text


def test_write_contracts_writes_the_four_files_with_lf(tmp_path):
    paths = contracts.write_contracts(tmp_path / "out")

    assert [path.name for path in paths] == [f"{n}.json" for n in NAMES]
    for path in paths:
        assert b"\r" not in path.read_bytes()
        assert path.read_text(encoding="utf-8") == contracts.render(
            contracts.build_contracts()[path.stem]
        )


def test_main_writes_to_the_folder_given_and_reports_each_file(tmp_path, capsys):
    status = contracts.main([str(tmp_path)])

    assert status == 0
    assert capsys.readouterr().out.splitlines() == [f"gravado: {n}.json" for n in NAMES]
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(f"{n}.json" for n in NAMES)


def test_default_folder_is_data_contracts_at_the_repository_root():
    assert contracts.DEFAULT_FOLDER == FOLDER


def test_every_source_of_the_three_tuples_appears_in_exactly_one_contract():
    in_contracts = [
        entity["name"] for c in contracts.build_contracts().values() for entity in c["entities"]
    ]

    assert in_contracts == [source.entity for source in ALL_SOURCES]
