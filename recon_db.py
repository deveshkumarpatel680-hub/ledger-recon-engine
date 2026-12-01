import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reconciler import ReconRecord


def init_db(db_path: str | Path = "recon_audit.db") -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recon_runs (
                run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_timestamp TEXT NOT NULL,
                orders_file TEXT NOT NULL,
                settlements_file TEXT NOT NULL,
                sla_days INTEGER NOT NULL,
                total_orders INTEGER NOT NULL,
                total_settlements INTEGER NOT NULL,
                matched_count INTEGER NOT NULL,
                exception_count INTEGER NOT NULL,
                match_rate REAL NOT NULL,
                expected_net_total TEXT NOT NULL,
                settled_net_total TEXT NOT NULL,
                net_variance TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recon_discrepancies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                txn_ref TEXT NOT NULL,
                order_id TEXT,
                settlement_id TEXT,
                status TEXT NOT NULL,
                severity TEXT NOT NULL,
                order_date TEXT,
                settlement_date TEXT,
                settlement_lag_days INTEGER,
                expected_gross TEXT NOT NULL,
                settled_gross TEXT NOT NULL,
                expected_fee TEXT NOT NULL,
                bank_fee TEXT NOT NULL,
                net_expected TEXT NOT NULL,
                net_settled TEXT NOT NULL,
                net_variance TEXT NOT NULL,
                currency TEXT NOT NULL,
                notes TEXT NOT NULL,
                FOREIGN KEY (run_id) REFERENCES recon_runs(run_id) ON DELETE CASCADE
            );
            """
        )
        conn.commit()


def save_reconciliation_run(
    db_path: str | Path,
    orders_file: str,
    settlements_file: str,
    summary: dict[str, Any],
    records: list[ReconRecord],
) -> int:
    init_db(db_path)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        cursor = conn.execute(
            """
            INSERT INTO recon_runs (
                run_timestamp, orders_file, settlements_file, sla_days,
                total_orders, total_settlements, matched_count, exception_count,
                match_rate, expected_net_total, settled_net_total, net_variance
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                timestamp,
                str(orders_file),
                str(settlements_file),
                summary["sla_days"],
                summary["total_orders"],
                summary["total_settlements"],
                summary["matched_count"],
                summary["exception_count"],
                summary["match_rate"],
                summary["expected_net_total"],
                summary["settled_net_total"],
                summary["net_variance"],
            ),
        )
        run_id = int(cursor.lastrowid)

        exception_rows = [
            (
                run_id,
                r.txn_ref,
                r.order_id,
                r.settlement_id,
                r.status,
                r.severity,
                r.order_date,
                r.settlement_date,
                r.settlement_lag_days,
                r.expected_gross,
                r.settled_gross,
                r.expected_fee,
                r.bank_fee,
                r.net_expected,
                r.net_settled,
                r.net_variance,
                r.currency,
                r.notes,
            )
            for r in records
            if r.status != "MATCHED"
        ]

        conn.executemany(
            """
            INSERT INTO recon_discrepancies (
                run_id, txn_ref, order_id, settlement_id, status, severity,
                order_date, settlement_date, settlement_lag_days,
                expected_gross, settled_gross, expected_fee, bank_fee,
                net_expected, net_settled, net_variance, currency, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            exception_rows,
        )
        conn.commit()
        return run_id


def get_recent_runs(db_path: str | Path, limit: int = 5) -> list[dict[str, Any]]:
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM recon_runs ORDER BY run_id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    