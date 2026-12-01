import csv
import json
import sqlite3
from pathlib import Path

import pytest

from main import run_pipeline
from recon_db import get_recent_runs, save_reconciliation_run
from reconciler import reconcile_ledgers


def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> Path:
    with path.open(mode="w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def test_sample_dataset_reconciliation() -> None:
    summary, records = reconcile_ledgers(
        orders_path="sample_data/internal_orders.csv",
        settlements_path="sample_data/bank_settlements.csv",
        sla_days=1,
    )

    assert summary["total_orders"] == 7
    assert summary["total_settlements"] == 8
    assert summary["total_evaluated"] == 8
    assert summary["matched_count"] == 3
    assert summary["exception_count"] == 5
    assert summary["match_rate"] == 37.5
    assert summary["net_variance"] == "-197.00"

    by_ref = {r.txn_ref: r for r in records}
    assert by_ref["TXN-1001"].status == "MATCHED"
    assert by_ref["TXN-1002"].status == "MATCHED"
    assert by_ref["TXN-1003"].status == "FEE_DISCREPANCY"
    assert by_ref["TXN-1003"].net_variance == "-50.00"
    assert by_ref["TXN-1004"].status == "MISSING_SETTLEMENT"
    assert by_ref["TXN-1004"].severity == "CRITICAL"
    assert by_ref["TXN-1005"].status == "DUPLICATE_SETTLEMENT"
    assert by_ref["TXN-1005"].net_variance == "1764.00"
    assert by_ref["TXN-1006"].status == "MATCHED"
    assert by_ref["TXN-1007"].status == "SLA_BREACH"
    assert by_ref["TXN-1007"].settlement_lag_days == 4
    assert by_ref["TXN-9999"].status == "ORPHAN_BANK_CREDIT"


def test_gross_amount_and_currency_mismatches(tmp_path: Path) -> None:
    orders_csv = _write_csv(
        tmp_path / "orders.csv",
        ["txn_ref", "order_id", "order_date", "gross_amount", "expected_fee", "net_expected", "currency"],
        [
            ["TXN-201", "ORD-201", "2026-11-25", "1000.00", "20.00", "980.00", "INR"],
            ["TXN-202", "ORD-202", "2026-11-25", "500.00", "10.00", "490.00", "INR"],
        ],
    )
    settlements_csv = _write_csv(
        tmp_path / "settlements.csv",
        ["settlement_id", "txn_ref", "settlement_date", "settled_gross", "bank_fee", "net_settled", "currency"],
        [
            ["STL-201", "TXN-201", "2026-11-26", "950.00", "20.00", "930.00", "INR"],
            ["STL-202", "TXN-202", "2026-11-26", "500.00", "10.00", "490.00", "USD"],
        ],
    )

    _, records = reconcile_ledgers(orders_csv, settlements_csv, sla_days=1)
    by_ref = {r.txn_ref: r for r in records}

    assert by_ref["TXN-201"].status == "GROSS_AMOUNT_MISMATCH"
    assert by_ref["TXN-201"].severity == "HIGH"
    assert by_ref["TXN-202"].status == "CURRENCY_MISMATCH"
    assert by_ref["TXN-202"].severity == "HIGH"


def test_custom_sla_window_clears_late_settlement() -> None:
    summary, records = reconcile_ledgers(
        orders_path="sample_data/internal_orders.csv",
        settlements_path="sample_data/bank_settlements.csv",
        sla_days=4,
    )
    by_ref = {r.txn_ref: r for r in records}

    assert by_ref["TXN-1007"].status == "MATCHED"
    assert summary["matched_count"] == 4
    assert summary["exception_count"] == 4


def test_decimal_precision_avoids_float_rounding_errors(tmp_path: Path) -> None:
    orders_csv = _write_csv(
        tmp_path / "orders.csv",
        ["txn_ref", "order_id", "order_date", "gross_amount", "expected_fee", "net_expected", "currency"],
        [["TXN-301", "ORD-301", "2026-11-25", "19.99", "0.40", "19.59", "INR"]],
    )
    settlements_csv = _write_csv(
        tmp_path / "settlements.csv",
        ["settlement_id", "txn_ref", "settlement_date", "settled_gross", "bank_fee", "net_settled", "currency"],
        [["STL-301", "TXN-301", "2026-11-25", "19.99", "0.40", "19.59", "INR"]],
    )

    summary, records = reconcile_ledgers(orders_csv, settlements_csv, sla_days=1)

    assert records[0].status == "MATCHED"
    assert records[0].net_variance == "0.00"
    assert summary["net_variance"] == "0.00"


def test_missing_input_file_raises_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        reconcile_ledgers(
            orders_path="sample_data/does_not_exist.csv",
            settlements_path="sample_data/bank_settlements.csv",
        )


def test_sqlite_audit_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "test_recon.db"
    summary, records = reconcile_ledgers(
        orders_path="sample_data/internal_orders.csv",
        settlements_path="sample_data/bank_settlements.csv",
    )

    run_id = save_reconciliation_run(
        db_path=db_file,
        orders_file="sample_data/internal_orders.csv",
        settlements_file="sample_data/bank_settlements.csv",
        summary=summary,
        records=records,
    )

    runs = get_recent_runs(db_file, limit=5)
    assert len(runs) == 1
    assert runs[0]["run_id"] == run_id
    assert runs[0]["exception_count"] == 5

    with sqlite3.connect(db_file) as conn:
        stored_exceptions = conn.execute(
            "SELECT COUNT(*) FROM recon_discrepancies WHERE run_id = ?;",
            (run_id,),
        ).fetchone()[0]
    assert stored_exceptions == 5


def test_end_to_end_pipeline_and_reports(tmp_path: Path) -> None:
    db_file = tmp_path / "pipeline.db"
    out_dir = tmp_path / "reports"

    result = run_pipeline(
        orders_path="sample_data/internal_orders.csv",
        settlements_path="sample_data/bank_settlements.csv",
        sla_days=1,
        db_path=db_file,
        output_dir=out_dir,
    )

    assert result["run_id"] == 1
    csv_path = result["artifacts"]["csv"]
    json_path = result["artifacts"]["json"]
    html_path = result["artifacts"]["html"]

    assert csv_path.exists()
    assert json_path.exists()
    assert html_path.exists()

    with csv_path.open(mode="r", encoding="utf-8") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert len(csv_rows) == 8

    json_data = json.loads(json_path.read_text(encoding="utf-8"))
    assert json_data["summary"]["matched_count"] == 3
    assert len(json_data["exceptions"]) == 5

    html_text = html_path.read_text(encoding="utf-8")
    assert "Payment &amp; Ledger Reconciliation Dashboard (Run #1)" in html_text
    assert "FEE_DISCREPANCY" in html_text
    