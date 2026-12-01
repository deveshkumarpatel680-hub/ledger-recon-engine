import argparse
from pathlib import Path
from typing import Any

from recon_db import save_reconciliation_run
from reconciler import reconcile_ledgers
from report_generator import generate_reports


def run_pipeline(
    orders_path: str | Path = "sample_data/internal_orders.csv",
    settlements_path: str | Path = "sample_data/bank_settlements.csv",
    sla_days: int = 1,
    db_path: str | Path = "recon_audit.db",
    output_dir: str | Path = "output",
) -> dict[str, Any]:
    summary, records = reconcile_ledgers(
        orders_path=orders_path,
        settlements_path=settlements_path,
        sla_days=sla_days,
    )
    run_id = save_reconciliation_run(
        db_path=db_path,
        orders_file=str(orders_path),
        settlements_file=str(settlements_path),
        summary=summary,
        records=records,
    )
    artifacts = generate_reports(
        summary=summary,
        records=records,
        output_dir=output_dir,
        run_id=run_id,
    )
    return {
        "run_id": run_id,
        "summary": summary,
        "records": records,
        "artifacts": artifacts,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Two-way payment and ledger reconciliation CLI."
    )
    parser.add_argument(
        "--orders",
        default="sample_data/internal_orders.csv",
        help="Path to internal orders CSV file.",
    )
    parser.add_argument(
        "--settlements",
        default="sample_data/bank_settlements.csv",
        help="Path to bank settlements CSV file.",
    )
    parser.add_argument(
        "--sla-days",
        type=int,
        default=1,
        help="Maximum allowed T+N settlement lag in days (default: 1).",
    )
    parser.add_argument(
        "--db-path",
        default="recon_audit.db",
        help="SQLite database file path for audit history.",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Directory for generated CSV, JSON, and HTML reports.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = run_pipeline(
        orders_path=args.orders,
        settlements_path=args.settlements,
        sla_days=args.sla_days,
        db_path=args.db_path,
        output_dir=args.output_dir,
    )
    summary = result["summary"]
    artifacts = result["artifacts"]

    print("=" * 62)
    print(f"LEDGER RECONCILIATION COMPLETE  |  Audit Run ID: #{result['run_id']}")
    print("=" * 62)
    print(f"Orders Loaded       : {summary['total_orders']}")
    print(f"Settlements Loaded  : {summary['total_settlements']}")
    print(f"Matched Cleanly     : {summary['matched_count']} ({summary['match_rate']}%)")
    print(f"Exceptions Flagged  : {summary['exception_count']}")
    print(f"Expected Net Total  : {summary['expected_net_total']}")
    print(f"Settled Net Total   : {summary['settled_net_total']}")
    print(f"Net Variance        : {summary['net_variance']}")
    print("-" * 62)
    print("Status Breakdown:")
    for status, count in summary["status_breakdown"].items():
        print(f"  - {status:<22}: {count}")
    print("-" * 62)
    print("Generated Artifacts:")
    for label, path in artifacts.items():
        print(f"  - {label.upper():<5}: {path}")
    print("=" * 62)


if __name__ == "__main__":
    main()
    