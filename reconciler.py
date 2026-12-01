import csv
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any


@dataclass
class ReconRecord:
    txn_ref: str
    order_id: str | None
    settlement_id: str | None
    status: str
    severity: str
    order_date: str | None
    settlement_date: str | None
    settlement_lag_days: int | None
    expected_gross: str
    settled_gross: str
    expected_fee: str
    bank_fee: str
    net_expected: str
    net_settled: str
    net_variance: str
    currency: str
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _to_decimal(value: str | None) -> Decimal:
    if value is None or str(value).strip() == "":
        return Decimal("0.00")
    return Decimal(str(value).strip())


def _fmt(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'))}"


def load_csv_rows(file_path: str | Path) -> list[dict[str, str]]:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    with path.open(mode="r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [{k.strip(): (v.strip() if v is not None else "") for k, v in row.items()} for row in reader]


def reconcile_ledgers(
    orders_path: str | Path,
    settlements_path: str | Path,
    sla_days: int = 1,
) -> tuple[dict[str, Any], list[ReconRecord]]:
    orders = load_csv_rows(orders_path)
    settlements = load_csv_rows(settlements_path)

    orders_by_ref: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in orders:
        orders_by_ref[row["txn_ref"]].append(row)

    settlements_by_ref: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in settlements:
        settlements_by_ref[row["txn_ref"]].append(row)

    all_refs = sorted(set(orders_by_ref.keys()) | set(settlements_by_ref.keys()))
    records: list[ReconRecord] = []

    expected_gross_total = Decimal("0.00")
    settled_gross_total = Decimal("0.00")
    expected_net_total = Decimal("0.00")
    settled_net_total = Decimal("0.00")
    status_counts: dict[str, int] = defaultdict(int)

    for ref in all_refs:
        ord_list = orders_by_ref.get(ref, [])
        stl_list = settlements_by_ref.get(ref, [])

        # Case 1: Bank settlement exists with no internal order
        if not ord_list and stl_list:
            stl = stl_list[0]
            s_gross = sum((_to_decimal(x["settled_gross"]) for x in stl_list), Decimal("0.00"))
            s_fee = sum((_to_decimal(x["bank_fee"]) for x in stl_list), Decimal("0.00"))
            s_net = sum((_to_decimal(x["net_settled"]) for x in stl_list), Decimal("0.00"))
            settled_gross_total += s_gross
            settled_net_total += s_net

            stl_ids = ", ".join(x["settlement_id"] for x in stl_list)
            record = ReconRecord(
                txn_ref=ref,
                order_id=None,
                settlement_id=stl_ids,
                status="ORPHAN_BANK_CREDIT",
                severity="HIGH",
                order_date=None,
                settlement_date=stl["settlement_date"],
                settlement_lag_days=None,
                expected_gross="0.00",
                settled_gross=_fmt(s_gross),
                expected_fee="0.00",
                bank_fee=_fmt(s_fee),
                net_expected="0.00",
                net_settled=_fmt(s_net),
                net_variance=_fmt(s_net),
                currency=stl.get("currency", "INR"),
                notes="Bank credit received without a matching internal order record.",
            )
            records.append(record)
            status_counts[record.status] += 1
            continue

        order = ord_list[0]
        e_gross = _to_decimal(order["gross_amount"])
        e_fee = _to_decimal(order["expected_fee"])
        e_net = _to_decimal(order["net_expected"])
        expected_gross_total += e_gross
        expected_net_total += e_net

        # Case 2: Internal order has no bank settlement
        if not stl_list:
            record = ReconRecord(
                txn_ref=ref,
                order_id=order["order_id"],
                settlement_id=None,
                status="MISSING_SETTLEMENT",
                severity="CRITICAL",
                order_date=order["order_date"],
                settlement_date=None,
                settlement_lag_days=None,
                expected_gross=_fmt(e_gross),
                settled_gross="0.00",
                expected_fee=_fmt(e_fee),
                bank_fee="0.00",
                net_expected=_fmt(e_net),
                net_settled="0.00",
                net_variance=_fmt(Decimal("0.00") - e_net),
                currency=order.get("currency", "INR"),
                notes="Internal order missing from bank settlement batch.",
            )
            records.append(record)
            status_counts[record.status] += 1
            continue

        s_gross = sum((_to_decimal(x["settled_gross"]) for x in stl_list), Decimal("0.00"))
        s_fee = sum((_to_decimal(x["bank_fee"]) for x in stl_list), Decimal("0.00"))
        s_net = sum((_to_decimal(x["net_settled"]) for x in stl_list), Decimal("0.00"))
        settled_gross_total += s_gross
        settled_net_total += s_net

        stl_ids = ", ".join(x["settlement_id"] for x in stl_list)
        latest_stl_date = max(x["settlement_date"] for x in stl_list)
        lag_days = (date.fromisoformat(latest_stl_date) - date.fromisoformat(order["order_date"])).days
        net_var = s_net - e_net

        # Case 3: Duplicate settlements for a single transaction reference
        if len(stl_list) > 1:
            record = ReconRecord(
                txn_ref=ref,
                order_id=order["order_id"],
                settlement_id=stl_ids,
                status="DUPLICATE_SETTLEMENT",
                severity="CRITICAL",
                order_date=order["order_date"],
                settlement_date=latest_stl_date,
                settlement_lag_days=lag_days,
                expected_gross=_fmt(e_gross),
                settled_gross=_fmt(s_gross),
                expected_fee=_fmt(e_fee),
                bank_fee=_fmt(s_fee),
                net_expected=_fmt(e_net),
                net_settled=_fmt(s_net),
                net_variance=_fmt(net_var),
                currency=order.get("currency", "INR"),
                notes=f"Duplicate payout detected ({len(stl_list)} settlement entries for 1 order).",
            )
            records.append(record)
            status_counts[record.status] += 1
            continue

        stl = stl_list[0]
        ord_curr = order.get("currency", "INR")
        stl_curr = stl.get("currency", "INR")

        # Case 4: 1-to-1 evaluation (Currency -> Gross -> Fee/Net -> SLA -> Matched)
        if ord_curr != stl_curr:
            status = "CURRENCY_MISMATCH"
            severity = "HIGH"
            notes = f"Currency mismatch: order in {ord_curr}, bank settled in {stl_curr}."
        elif s_gross != e_gross:
            status = "GROSS_AMOUNT_MISMATCH"
            severity = "HIGH"
            notes = f"Gross amount mismatch: expected {_fmt(e_gross)}, settled {_fmt(s_gross)}."
        elif s_fee != e_fee or s_net != e_net:
            status = "FEE_DISCREPANCY"
            severity = "HIGH"
            fee_diff = s_fee - e_fee
            notes = f"Fee variance of {_fmt(fee_diff)} (expected fee {_fmt(e_fee)}, charged {_fmt(s_fee)})."
        elif lag_days > sla_days:
            status = "SLA_BREACH"
            severity = "MEDIUM"
            notes = f"Settled in T+{lag_days} days, exceeding T+{sla_days} settlement SLA."
        else:
            status = "MATCHED"
            severity = "OK"
            notes = f"Reconciled cleanly within T+{lag_days} SLA."

        record = ReconRecord(
            txn_ref=ref,
            order_id=order["order_id"],
            settlement_id=stl["settlement_id"],
            status=status,
            severity=severity,
            order_date=order["order_date"],
            settlement_date=stl["settlement_date"],
            settlement_lag_days=lag_days,
            expected_gross=_fmt(e_gross),
            settled_gross=_fmt(s_gross),
            expected_fee=_fmt(e_fee),
            bank_fee=_fmt(s_fee),
            net_expected=_fmt(e_net),
            net_settled=_fmt(s_net),
            net_variance=_fmt(net_var),
            currency=ord_curr,
            notes=notes,
        )
        records.append(record)
        status_counts[record.status] += 1

    matched_count = status_counts.get("MATCHED", 0)
    total_evaluated = len(records)
    exception_count = total_evaluated - matched_count
    match_rate = round((matched_count / total_evaluated) * 100, 2) if total_evaluated else 0.0

    summary: dict[str, Any] = {
        "sla_days": sla_days,
        "total_orders": len(orders),
        "total_settlements": len(settlements),
        "total_evaluated": total_evaluated,
        "matched_count": matched_count,
        "exception_count": exception_count,
        "match_rate": match_rate,
        "expected_gross_total": _fmt(expected_gross_total),
        "settled_gross_total": _fmt(settled_gross_total),
        "expected_net_total": _fmt(expected_net_total),
        "settled_net_total": _fmt(settled_net_total),
        "net_variance": _fmt(settled_net_total - expected_net_total),
        "status_breakdown": dict(sorted(status_counts.items())),
    }

    return summary, records