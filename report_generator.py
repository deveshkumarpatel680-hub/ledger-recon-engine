import csv
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reconciler import ReconRecord

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "OK": 3}


def _severity_badge(severity: str) -> str:
    colors = {
        "CRITICAL": ("#fee2e2", "#991b1b"),
        "HIGH": ("#ffedd5", "#9a3412"),
        "MEDIUM": ("#fef3c7", "#92400e"),
        "OK": ("#dcfce7", "#166534"),
    }
    bg, fg = colors.get(severity, ("#f1f5f9", "#334155"))
    return (
        f'<span style="background:{bg};color:{fg};padding:3px 9px;'
        f'border-radius:999px;font-size:12px;font-weight:600;">'
        f"{html.escape(severity)}</span>"
    )


def generate_reports(
    summary: dict[str, Any],
    records: list[ReconRecord],
    output_dir: str | Path = "output",
    run_id: int | None = None,
) -> dict[str, Path]:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    csv_path = out_path / "reconciliation_report.csv"
    json_path = out_path / "reconciliation_summary.json"
    html_path = out_path / "reconciliation_dashboard.html"

    # 1. Write full CSV audit export
    fieldnames = [
        "txn_ref",
        "order_id",
        "settlement_id",
        "status",
        "severity",
        "order_date",
        "settlement_date",
        "settlement_lag_days",
        "expected_gross",
        "settled_gross",
        "expected_fee",
        "bank_fee",
        "net_expected",
        "net_settled",
        "net_variance",
        "currency",
        "notes",
    ]
    with csv_path.open(mode="w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for rec in records:
            writer.writerow(rec.to_dict())

    # 2. Write structured JSON summary + exception payload
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    exceptions = [r for r in records if r.status != "MATCHED"]
    exceptions_sorted = sorted(
        exceptions,
        key=lambda r: (SEVERITY_ORDER.get(r.severity, 9), r.txn_ref),
    )

    payload = {
        "run_id": run_id,
        "generated_at": generated_at,
        "summary": summary,
        "exceptions": [r.to_dict() for r in exceptions_sorted],
        "records": [r.to_dict() for r in records],
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # 3. Write HTML operations dashboard
    status_pills = "".join(
        f'<div class="pill"><span>{html.escape(status)}</span><strong>{count}</strong></div>'
        for status, count in summary.get("status_breakdown", {}).items()
    )

    exception_rows_html = ""
    if exceptions_sorted:
        for r in exceptions_sorted:
            lag_display = f"T+{r.settlement_lag_days}" if r.settlement_lag_days is not None else "—"
            exception_rows_html += (
                "<tr>"
                f"<td><strong>{html.escape(r.txn_ref)}</strong></td>"
                f"<td>{html.escape(r.order_id or '—')}</td>"
                f"<td>{html.escape(r.settlement_id or '—')}</td>"
                f"<td><code>{html.escape(r.status)}</code></td>"
                f"<td>{_severity_badge(r.severity)}</td>"
                f"<td>{html.escape(lag_display)}</td>"
                f"<td class='num'>{html.escape(r.net_expected)}</td>"
                f"<td class='num'>{html.escape(r.net_settled)}</td>"
                f"<td class='num var'>{html.escape(r.net_variance)}</td>"
                f"<td>{html.escape(r.notes)}</td>"
                "</tr>"
            )
    else:
        exception_rows_html = (
            "<tr><td colspan='10' style='text-align:center;color:#166534;padding:18px;'>"
            "No exceptions detected. All transactions reconciled cleanly."
            "</td></tr>"
        )

    all_rows_html = "".join(
        "<tr>"
        f"<td>{html.escape(r.txn_ref)}</td>"
        f"<td>{html.escape(r.order_id or '—')}</td>"
        f"<td>{html.escape(r.settlement_id or '—')}</td>"
        f"<td><code>{html.escape(r.status)}</code></td>"
        f"<td>{_severity_badge(r.severity)}</td>"
        f"<td class='num'>{html.escape(r.expected_gross)}</td>"
        f"<td class='num'>{html.escape(r.settled_gross)}</td>"
        f"<td class='num'>{html.escape(r.expected_fee)}</td>"
        f"<td class='num'>{html.escape(r.bank_fee)}</td>"
        f"<td class='num'>{html.escape(r.net_variance)}</td>"
        "</tr>"
        for r in records
    )

    run_label = f"Run #{run_id}" if run_id is not None else "Latest Run"
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Ledger Reconciliation Dashboard — {html.escape(run_label)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 28px; }}
    .container {{ max-width: 1240px; margin: 0 auto; }}
    header {{ display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid #e2e8f0; padding-bottom: 14px; margin-bottom: 24px; }}
    h1 {{ font-size: 22px; margin: 0; }}
    .meta {{ color: #64748b; font-size: 13px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 22px; }}
    .card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px 18px; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }}
    .card .label {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; color: #64748b; }}
    .card .value {{ font-size: 24px; font-weight: 700; margin-top: 6px; }}
    .card .sub {{ font-size: 12px; color: #475569; margin-top: 4px; }}
    .pills {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 24px; }}
    .pill {{ background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 12px; font-size: 13px; display: flex; gap: 8px; align-items: center; }}
    h2 {{ font-size: 16px; margin: 24px 0 10px; color: #1e293b; }}
    table {{ width: 100%; border-collapse: collapse; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; overflow: hidden; font-size: 13px; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #e2e8f0; text-align: left; }}
    th {{ background: #f1f5f9; font-weight: 600; color: #334155; }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    td.var {{ font-weight: 600; color: #b91c1c; }}
    code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 4px; font-size: 12px; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>Payment &amp; Ledger Reconciliation Dashboard ({html.escape(run_label)})</h1>
      <div class="meta">SLA Window: T+{summary['sla_days']} &bull; Generated: {html.escape(generated_at)}</div>
    </header>

    <div class="kpi-grid">
      <div class="card">
        <div class="label">Reconciliation Match Rate</div>
        <div class="value">{summary['match_rate']}%</div>
        <div class="sub">{summary['matched_count']} matched / {summary['total_evaluated']} evaluated</div>
      </div>
      <div class="card">
        <div class="label">Open Exceptions</div>
        <div class="value" style="color:#b91c1c;">{summary['exception_count']}</div>
        <div class="sub">Orders: {summary['total_orders']} &bull; Settlements: {summary['total_settlements']}</div>
      </div>
      <div class="card">
        <div class="label">Net Settlement Comparison</div>
        <div class="value">{html.escape(summary['settled_net_total'])}</div>
        <div class="sub">Expected Net: {html.escape(summary['expected_net_total'])}</div>
      </div>
      <div class="card">
        <div class="label">Cumulative Net Variance</div>
        <div class="value" style="color:#b91c1c;">{html.escape(summary['net_variance'])}</div>
        <div class="sub">Gross Settled: {html.escape(summary['settled_gross_total'])}</div>
      </div>
    </div>

    <div class="pills">{status_pills}</div>

    <h2>Actionable Exceptions Queue (Sorted by Severity)</h2>
    <table>
      <thead>
        <tr>
          <th>Txn Ref</th>
          <th>Order ID</th>
          <th>Settlement ID</th>
          <th>Status</th>
          <th>Severity</th>
          <th>Lag</th>
          <th class="num">Expected Net</th>
          <th class="num">Settled Net</th>
          <th class="num">Variance</th>
          <th>Audit Note</th>
        </tr>
      </thead>
      <tbody>{exception_rows_html}</tbody>
    </table>

    <h2>Complete Ledger Reconciliation Audit</h2>
    <table>
      <thead>
        <tr>
          <th>Txn Ref</th>
          <th>Order ID</th>
          <th>Settlement ID</th>
          <th>Status</th>
          <th>Severity</th>
          <th class="num">Exp Gross</th>
          <th class="num">Stl Gross</th>
          <th class="num">Exp Fee</th>
          <th class="num">Bank Fee</th>
          <th class="num">Net Variance</th>
        </tr>
      </thead>
      <tbody>{all_rows_html}</tbody>
    </table>
  </div>
</body>
</html>
"""
    html_path.write_text(html_content, encoding="utf-8")

    return {
        "csv": csv_path,
        "json": json_path,
        "html": html_path,
    }