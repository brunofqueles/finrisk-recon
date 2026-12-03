"""Provas de coerência entre S1, S2, S3 e S4 gerados (RECON-35).

Geram vários dias, como o job faria dia após dia, e conferem os arquivos gravados, e não as
funções internas: é o que a Bronze e a Silver vão ler. Dois cenários: dezembro de 2026, com um
fim de semana, e o Carnaval de 2027, com fim de semana e dois feriados seguidos.
"""

import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest

from recon.generator.business_calendar import BUSINESS, is_business_day, settlement_date
from recon.tasks import generate_debit
from recon.tasks.init_landing import SOURCE_VOLUMES

CATALOG = "recon_dev"
PER_DAY = 600
S2_COLUMNS = (
    "record_type payment_id merchant_id nsu authorization_code installment_number adjustment_type "
    "adjustment_seq gross_amount fee_amount net_amount payment_date payment_status resend_flag"
).split()
S3_COLUMNS = "record_type bank_entry_id entry_date amount payment_reference description".split()
S1_FIELDS = {
    "event_id",
    "merchant_id",
    "nsu",
    "authorization_code",
    "event_type",
    "event_seq",
    "event_time",
    "amount",
    "product",
    "brand",
    "installments",
}


def generate_range(root, seed, history_start, first, last):
    for volume in SOURCE_VOLUMES:
        (root / CATALOG / "landing" / volume).mkdir(parents=True, exist_ok=True)
    day = first
    while day <= last:
        generate_debit.generate(
            catalog=CATALOG,
            reference_date=day.isoformat(),
            seed=str(seed),
            transactions_per_day=str(PER_DAY),
            history_start=history_start.isoformat(),
            volumes_root=root,
        )
        day += timedelta(days=1)


def volume_files(root, volume):
    return sorted((root / CATALOG / "landing" / volume).iterdir())


def csv_rows(path):
    return [line.split(";") for line in path.read_text("utf-8").splitlines()]


def read_s1(root):
    events = []
    for path in volume_files(root, "s1_gateway"):
        text = path.read_text("utf-8")
        events += [(path, json.loads(line)) for line in text.splitlines()]
    return events


def read_s2(root):
    """{data: (cabeçalho, itens como dicts, rodapé)} de cada S2 gravado."""
    result = {}
    for path in volume_files(root, "s2_liquidacao"):
        rows = csv_rows(path)
        items = [dict(zip(S2_COLUMNS, row, strict=True)) for row in rows[1:-1]]
        result[date.fromisoformat(rows[0][1])] = (rows[0], items, rows[-1])
    return result


def read_s3(root):
    result = {}
    for path in volume_files(root, "s3_extrato"):
        rows = csv_rows(path)
        entries = [dict(zip(S3_COLUMNS, row, strict=True)) for row in rows[1:-1]]
        result[date.fromisoformat(rows[0][1])] = (rows[0], entries, rows[-1])
    return result


def read_mdr_by_merchant_and_brand(root):
    (path,) = [p for p in volume_files(root, "s4_cadastros") if "contracts" in p.name]
    return {(row[0], row[2]): Decimal(row[5]) for row in csv_rows(path)[1:]}


def key(record):
    return (record["merchant_id"], record["nsu"], record["authorization_code"])


@pytest.fixture(
    scope="module",
    params=[
        pytest.param((date(2026, 12, 1), date(2026, 12, 9)), id="dezembro-2026"),
        pytest.param((date(2027, 2, 1), date(2027, 2, 10)), id="carnaval-2027"),
    ],
)
def generated(request, tmp_path_factory):
    first, last = request.param
    root = tmp_path_factory.mktemp("volumes")
    generate_range(root, 42, first, first, last)
    return {"root": root, "first": first, "last": last}


def test_proof_1_every_s2_item_has_a_matching_s1_capture(generated):
    events = read_s1(generated["root"])
    captured = {key(e): e["amount"] for _, e in events if e["event_type"] == "CAPTURED"}
    authorized = {key(e): e["amount"] for _, e in events if e["event_type"] == "AUTHORIZED"}
    items = [i for _, items, _ in read_s2(generated["root"]).values() for i in items]

    assert items
    for item in items:
        assert Decimal(item["gross_amount"]) == Decimal(captured[key(item)])
        assert Decimal(item["gross_amount"]) == Decimal(authorized[key(item)])


def test_proof_2_fee_and_net_follow_the_contract(generated):
    root = generated["root"]
    brand = {key(e): e["brand"] for _, e in read_s1(root) if e["event_type"] == "CAPTURED"}
    mdr = read_mdr_by_merchant_and_brand(root)
    items = [i for _, items, _ in read_s2(root).values() for i in items]

    assert items
    for item in items:
        gross = Decimal(item["gross_amount"])
        rate = mdr[(item["merchant_id"], brand[key(item)])]
        expected_fee = (gross * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        assert Decimal(item["fee_amount"]) == expected_fee
        assert Decimal(item["net_amount"]) == gross - expected_fee


def test_proof_3_each_s3_credit_equals_the_net_of_its_payment(generated):
    s2 = read_s2(generated["root"])
    s3 = read_s3(generated["root"])

    assert s2.keys() == s3.keys()
    for day, (_, items, _) in s2.items():
        net_by_payment: dict[str, Decimal] = {}
        for item in items:
            net_by_payment[item["payment_id"]] = net_by_payment.get(
                item["payment_id"], Decimal("0")
            ) + Decimal(item["net_amount"])
        credits = {e["payment_reference"]: Decimal(e["amount"]) for e in s3[day][1]}
        assert credits == net_by_payment
        assert len(s3[day][1]) == len(credits)


def test_proof_4_trailers_match_the_detail_lines(generated):
    for read in (read_s2, read_s3):
        for day, (header, rows, trailer) in read(generated["root"]).items():
            amount_column = "net_amount" if read is read_s2 else "amount"
            assert header[:1] == ["H"]
            assert header[1:] == [day.isoformat(), "1"]
            assert trailer[0] == "T"
            assert int(trailer[1]) == len(rows)
            assert Decimal(trailer[2]) == sum((Decimal(r[amount_column]) for r in rows), Decimal(0))


def test_proof_5_payment_date_is_the_settlement_date_by_the_calendar(generated):
    root = generated["root"]
    first, last = generated["first"], generated["last"]
    capture_day = {
        key(e): date.fromisoformat(e["event_time"][:10])
        for _, e in read_s1(root)
        if e["event_type"] == "CAPTURED"
    }
    s2 = read_s2(root)

    business_days = {
        d
        for d in (first + timedelta(n) for n in range((last - first).days + 1))
        if is_business_day(d)
    }
    assert set(s2) == business_days
    seen = {}
    for day, (_, items, _) in s2.items():
        for item in items:
            assert item["payment_date"] == day.isoformat()
            assert settlement_date(capture_day[key(item)], 1, BUSINESS) == day
            seen[key(item)] = day
    expected = {k for k, d in capture_day.items() if settlement_date(d, 1, BUSINESS) <= last}
    assert set(seen) == expected


def test_proof_6_keys_are_unique_and_fields_have_no_separator(generated):
    root = generated["root"]
    events = [e for _, e in read_s1(root)]
    authorized = [e for e in events if e["event_type"] == "AUTHORIZED"]
    s2_items = [i for _, items, _ in read_s2(root).values() for i in items]

    assert len({key(e) for e in authorized}) == len(authorized)
    assert len({(e["merchant_id"], e["nsu"]) for e in authorized}) == len(authorized)
    assert len({e["event_id"] for e in events}) == len(events)
    assert len({key(i) for i in s2_items}) == len(s2_items)
    assert all(set(e) == S1_FIELDS for e in events)
    for volume in ("s2_liquidacao", "s3_extrato", "s4_cadastros"):
        for path in volume_files(root, volume):
            text = path.read_text("utf-8")
            assert "\r" not in text and text.endswith("\n")
    for _, items, _ in read_s2(root).values():
        assert all(len(i) == 14 for i in items)


def test_proof_7_same_seed_same_bytes_and_different_seed_different(tmp_path):
    first, last = date(2026, 12, 1), date(2026, 12, 4)
    roots = {name: tmp_path / name for name in ("a", "b", "c")}
    generate_range(roots["a"], 42, first, first, last)
    generate_range(roots["b"], 42, first, first, last)
    generate_range(roots["c"], 43, first, first, last)

    def snapshot(root):
        return {
            f"{p.parent.name}/{p.name}": p.read_bytes()
            for volume in SOURCE_VOLUMES
            for p in volume_files(root, volume)
        }

    assert snapshot(roots["a"]) == snapshot(roots["b"])
    other = snapshot(roots["c"])
    assert other.keys() == snapshot(roots["a"]).keys()
    assert (
        other["s1_gateway/s1_20261201_000010.json"]
        != snapshot(roots["a"])["s1_gateway/s1_20261201_000010.json"]
    )


def test_s1_has_two_events_per_transaction_in_the_file_of_their_hour(generated):
    root = generated["root"]
    events = read_s1(root)
    by_key: dict[tuple, dict[str, dict]] = {}
    for path, event in events:
        sequence = int(path.name.split("_")[2].split(".")[0])
        assert int(event["event_time"][11:13]) == sequence - 1
        assert path.name.split("_")[1] == event["event_time"][:10].replace("-", "")
        by_key.setdefault(key(event), {})[event["event_type"]] = event

    days = (generated["last"] - generated["first"]).days + 1
    assert len(events) == 2 * PER_DAY * days
    for pair in by_key.values():
        assert set(pair) == {"AUTHORIZED", "CAPTURED"}
        delay = _seconds(pair["CAPTURED"]["event_time"]) - _seconds(
            pair["AUTHORIZED"]["event_time"]
        )
        assert 1 <= delay <= 10
        assert pair["CAPTURED"]["amount"] == pair["AUTHORIZED"]["amount"]
        assert Decimal("5.00") <= Decimal(pair["CAPTURED"]["amount"]) <= Decimal("5000.00")
        assert len(pair["CAPTURED"]["nsu"]) == 12


def _seconds(instant: str) -> int:
    hours, minutes, seconds = (int(part) for part in instant[11:19].split(":"))
    return hours * 3600 + minutes * 60 + seconds
