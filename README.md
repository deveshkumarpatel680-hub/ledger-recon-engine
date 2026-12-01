# Ledger Reconciliation Engine (`ledger-recon-engine`)

A deterministic two-way payment and ledger reconciliation system built with Python (`Decimal` precision), SQLite, and `pytest`. The pipeline matches internal order ledgers against acquiring bank settlement batches, enforces configurable `T+N` settlement SLAs, logs audit runs to SQLite, and exports CSV, JSON, and HTML exception dashboards.

---

## Dashboard Previews

### KPI Summary & Actionable Exceptions Queue
![Ledger Reconciliation KPI Summary](screenshots/dashboard_kpis.png)

### Complete Ledger Audit Breakdown
![Complete Ledger Audit Tables](screenshots/dashboard_audit_tables.png)

---

## Key Capabilities & Exception Taxonomy

All monetary calculations use Python's `decimal.Decimal` type to eliminate binary floating-point rounding drift during fee and net payout comparisons. Each transaction reference (`txn_ref`) is evaluated in strict precedence order:

| Status Code | Severity | Detection Rule |
| :--- | :--- | :--- |
| `ORPHAN_BANK_CREDIT` | `HIGH` | Bank settlement entry exists with no corresponding internal order record. |
| `MISSING_SETTLEMENT` | `CRITICAL` | Internal order exists with no matching entry in the bank settlement batch. |
| `DUPLICATE_SETTLEMENT` | `CRITICAL` | Multiple bank settlement entries map to a single internal order (`txn_ref`). |
| `CURRENCY_MISMATCH` | `HIGH` | Order currency code differs from settled bank currency code. |
| `GROSS_AMOUNT_MISMATCH` | `HIGH` | Settled gross amount does not equal expected order gross amount. |
| `FEE_DISCREPANCY` | `HIGH` | Bank fee deducted or net settled payout differs from expected fee/net figures. |
| `SLA_BREACH` | `MEDIUM` | Clean financial match, but settlement lag (`settlement_date - order_date`) exceeds `T+N` SLA. |
| `MATCHED` | `OK` | 1-to-1 match across currency, gross amount, fees, net payout, and `T+N` SLA window. |

---

## Project Structure

```text
ledger-recon-engine/
├── sample_data/
│   ├── internal_orders.csv       # Sample merchant/gateway order ledger
│   └── bank_settlements.csv      # Sample acquiring bank settlement batch
├── tests/
│   └── test_reconciler.py        # Unit & end-to-end integration tests
├── screenshots/
│   ├── dashboard_kpis.png        # HTML report KPI & exception queue preview
│   └── dashboard_audit_tables.png # HTML report full ledger audit preview
├── reconciler.py                 # Decimal matching & T+N SLA evaluation engine
├── recon_db.py                   # SQLite run history & discrepancy audit store
├── report_generator.py           # CSV, JSON, and HTML dashboard generator
├── main.py                       # CLI pipeline entrypoint
├── requirements.txt              # Project dependencies (pytest)
└── README.md                     # Architecture, setup, and usage guide
```

---

## Quickstart & CLI Usage

### 1. Clone & Set Up Environment
```bash
git clone [https://github.com/deveshkumarpatel680-hub/ledger-recon-engine.git](https://github.com/deveshkumarpatel680-hub/ledger-recon-engine.git)
cd ledger-recon-engine
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
```

### 2. Run Reconciliation on Sample Ledgers
```bash
python main.py
```

### 3. Custom CLI Options
```bash
python main.py --orders sample_data/internal_orders.csv --settlements sample_data/bank_settlements.csv --sla-days 1 --db-path recon_audit.db --output-dir output
```

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--orders` | `sample_data/internal_orders.csv` | Path to internal order ledger CSV. |
| `--settlements` | `sample_data/bank_settlements.csv` | Path to bank settlement batch CSV. |
| `--sla-days` | `1` | Maximum allowed `T+N` settlement lag in calendar days. |
| `--db-path` | `recon_audit.db` | SQLite database file path for persistent audit history. |
| `--output-dir` | `output` | Output directory for CSV, JSON, and HTML reports. |

---

## Running Tests

Execute the full `pytest` suite covering sample batch reconciliation, currency/gross mismatches, custom SLA windows, `Decimal` precision edge cases, SQLite persistence, and end-to-end artifact generation:

```bash
python -m pytest -v
```

---

## SQLite Audit Schema

Every pipeline execution records run-level metrics and non-matched exceptions in `recon_audit.db`:

* **`recon_runs`**: Stores `run_id`, UTC timestamp, input file paths, `sla_days`, record counts, `match_rate`, `expected_net_total`, `settled_net_total`, and `net_variance`.
* **`recon_discrepancies`**: Stores every flagged exception linked via `run_id` (`ON DELETE CASCADE`) with `txn_ref`, `status`, `severity`, `settlement_lag_days`, expected vs. settled amounts, `net_variance`, and audit notes.