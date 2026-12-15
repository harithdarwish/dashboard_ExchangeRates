from datetime import datetime
from html import escape
import io
import json
import os
from pathlib import Path
import pprint
import shutil
import sys
import tempfile
from zoneinfo import ZoneInfo
import pandas as pd
import pyarrow.parquet as pq
import requests

# --- STEP 2: DATA SOURCE / CANONICAL STORAGE ---
# Official BNM Open Data direct dataset endpoint (parquet) + official data.gov.my JSON mirror fallback
URL = "https://data.bnm.gov.my/dataset/exchangerates_daily_0900.parquet"
FALLBACK_URL = "https://api.data.gov.my/data-catalogue?id=exchangerates_daily_0900"
START_DATE = "2026-01-01"
DATA_DIR = Path("Downloaded_dataset/dataset")
DATA_PATH = DATA_DIR / "exchangerates_daily_0900.parquet"
REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/octet-stream,application/vnd.apache.parquet,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
JSON_REQUEST_HEADERS = {
    "User-Agent": REQUEST_HEADERS["User-Agent"],
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": REQUEST_HEADERS["Accept-Language"],
}


def _looks_like_html(content_type: str, content: bytes) -> bool:
    ct = (content_type or "").lower()
    head = content[:500].lstrip().lower()
    return (
        "html" in ct
        or head.startswith(b"<!doctype html")
        or head.startswith(b"<html")
        or b"just a moment" in head
    )


def _validate_parquet_file(path: Path) -> pd.DataFrame:
    size = path.stat().st_size
    if size < 12:
        raise ValueError(f"file too small to be parquet ({size} bytes)")
    with path.open("rb") as f:
        head = f.read(4)
        f.seek(-4, os.SEEK_END)
        tail = f.read(4)
    if head != b"PAR1" or tail != b"PAR1":
        raise ValueError(f"missing PAR1 magic bytes (head={head!r}, tail={tail!r})")
    # Parse to ensure the file is readable parquet.
    pf = pq.ParquetFile(path)
    _ = pf.metadata
    return pd.read_parquet(path)


def _download_to_temp(url: str, dest_dir: Path) -> Path:
    print(f"Requesting URL: {url}")
    resp = requests.get(url, headers=REQUEST_HEADERS, timeout=60)
    content_type = resp.headers.get("content-type", "")
    if resp.status_code != 200:
        snippet = (resp.text or "")[:300]
        raise RuntimeError(f"HTTP {resp.status_code} for URL {url}; body (first 300 chars): {snippet}")
    content = resp.content
    if _looks_like_html(content_type, content):
        snippet = content[:300].decode("utf-8", errors="replace")
        raise RuntimeError(f"HTML/challenge response for URL {url} (content-type '{content_type}'): {snippet}")
    if len(content) < 12 or content[:4] != b"PAR1" or content[-4:] != b"PAR1":
        snippet = content[:300].decode("utf-8", errors="replace")
        raise RuntimeError(f"response is not a valid parquet file for URL {url} (content-type '{content_type}'): {snippet}")

    fd, tmp_name = tempfile.mkstemp(prefix=".exchangerates_", suffix=".parquet.tmp", dir=str(dest_dir))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        # Validate temp file before promoting it.
        _validate_parquet_file(tmp_path)
        return tmp_path
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise


def _download_json_to_temp(url: str, dest_dir: Path) -> Path:
    print(f"Requesting URL: {url}")
    resp = requests.get(url, headers=JSON_REQUEST_HEADERS, timeout=60)
    content_type = resp.headers.get("content-type", "")
    if resp.status_code != 200:
        snippet = (resp.text or "")[:300]
        raise RuntimeError(f"HTTP {resp.status_code} for URL {url}; body (first 300 chars): {snippet}")
    content = resp.content
    if _looks_like_html(content_type, content):
        snippet = content[:300].decode("utf-8", errors="replace")
        raise RuntimeError(f"HTML/challenge response for URL {url} (content-type '{content_type}'): {snippet}")
    try:
        payload = resp.json()
    except Exception as e:
        snippet = content[:300].decode("utf-8", errors="replace")
        raise RuntimeError(f"response is not valid JSON for URL {url}: {e}; body (first 300 chars): {snippet}") from e
    records = payload
    if isinstance(payload, dict):
        records = payload.get("data", payload.get("results"))
    if not isinstance(records, list) or not records:
        snippet = content[:300].decode("utf-8", errors="replace")
        raise RuntimeError(f"JSON response missing data rows for URL {url}; body (first 300 chars): {snippet}")
    df = pd.DataFrame(records)

    fd, tmp_name = tempfile.mkstemp(prefix=".exchangerates_", suffix=".parquet.tmp", dir=str(dest_dir))
    tmp_path = Path(tmp_name)
    try:
        df.to_parquet(tmp_path, index=False)
        _validate_parquet_file(tmp_path)
        return tmp_path
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise


def fetch_or_load_dataset(url: str, data_path: Path, fallback_url: str | None = None) -> pd.DataFrame | None:
    os.makedirs(str(data_path.parent), exist_ok=True)
    tmp_path = None
    sources = [(url, _download_to_temp, "parquet")]
    if fallback_url:
        sources.append((fallback_url, _download_json_to_temp, "json"))
    for source_url, downloader, kind in sources:
        try:
            tmp_path = downloader(source_url, data_path.parent)
            os.replace(str(tmp_path), str(data_path))
            print(f"Downloaded and atomically overwrote dataset: {data_path} (source: {source_url}, format: {kind})")
            df = _validate_parquet_file(data_path)
            print(f"Connection Success! Dataset loaded from {data_path} ({len(df)} rows). Source URL: {source_url}")
            return df
        except Exception as e:
            print(f"Remote fetch failed for URL {source_url}: {e}")
            if tmp_path and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            tmp_path = None
    if data_path.exists():
        print(f"Falling back to existing local dataset: {data_path}")
        try:
            df = _validate_parquet_file(data_path)
            print(f"Fallback Success! Dataset loaded from {data_path} ({len(df)} rows).")
            return df
        except Exception as local_err:
            print(f"Fallback failed: existing dataset is invalid/unreadable ({data_path}): {local_err}")
            return None
    print(f"No local fallback dataset found at {data_path}")
    return None


def build_dashboard_html(df_2026: pd.DataFrame, start_date: str, default_view: str = "summary", usd_series: pd.Series | None = None) -> str:
    generated_myt = datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).strftime(
        "%Y-%m-%d %H:%M:%S MYT"
    )

    # --- table data (desc, as provided) ---
    months_present: list[str] = []
    rows_list: list[str] = []
    for _, row in df_2026.iterrows():
        date_str = str(row["date"]) if "date" in df_2026.columns and pd.notna(row["date"]) else ""
        month_prefix = date_str[:2] if len(date_str) >= 2 else ""
        if month_prefix and month_prefix not in months_present:
            months_present.append(month_prefix)
        cells = []
        for col in df_2026.columns:
            val = row[col]
            if pd.isna(val):
                cell_str = "-"
            elif col == "date":
                cell_str = escape(str(val))
            elif isinstance(val, float):
                cell_str = f"{val:.4f}"
            else:
                cell_str = escape(str(val))
            cells.append(f"<td>{cell_str}</td>")
        rows_list.append(
            f'<tr class="highlight-2026" data-month="{escape(month_prefix)}">{"".join(cells)}</tr>'
        )
    rows_html = "\n".join(rows_list)

    start_year = start_date[:4]
    month_options_html = ['<option value="ALL">All months</option>']
    for m in months_present:
        label = f"{datetime.strptime(m, '%m').strftime('%b')} {start_year}"
        month_options_html.append(f'<option value="{escape(m)}">{escape(label)}</option>')
    options_html = "\n              ".join(month_options_html)

    headers_html_list: list[str] = []
    for col in df_2026.columns:
        col_str = escape(str(col))
        if col == "date":
            headers_html_list.append(
                f"""<th>
          <div class="date-header">
            <span>{col_str}</span>
            <select id="dateMonthFilter" class="date-select" aria-label="Filter by month">
              {options_html}
            </select>
          </div>
        </th>"""
            )
        else:
            headers_html_list.append(f"<th>{col_str}</th>")
    headers_html = "\n        ".join(headers_html_list)

    # --- chart/metrics data (chronological) ---
    chrono_df = df_2026.iloc[::-1].reset_index(drop=True)
    labels = chrono_df["date"].astype(str).tolist()
    currency_cols = [c for c in chrono_df.columns if c != "date"]

    palette = [
        "#38bdf8", "#f97316", "#22c55e", "#eab308",
        "#a855f7", "#ec4899", "#14b8a6", "#f43f5e", "#84cc16",
    ]

    raw_series = {}
    indexed_series = {}
    summaries = {}
    for col in currency_cols:
        vals = [None if pd.isna(v) else round(float(v), 4) for v in chrono_df[col]]
        raw_series[col] = vals
        first_valid = next((v for v in vals if v is not None and v != 0), None)
        if first_valid is not None:
            indexed_series[col] = [None if v is None else round((v / first_valid) * 100, 2) for v in vals]
        else:
            indexed_series[col] = vals
        valid_vals = [v for v in vals if v is not None]
        if valid_vals:
            start_v = valid_vals[0]
            latest_v = valid_vals[-1]
            pct = ((latest_v / start_v) - 1) * 100 if start_v else 0.0
            summaries[col] = {
                "start": start_v, "latest": latest_v, "pct": round(pct, 2),
                "min": min(valid_vals), "max": max(valid_vals),
            }
        else:
            summaries[col] = {"start": None, "latest": None, "pct": 0.0, "min": None, "max": None}

    start_label = labels[0] if labels else start_date
    latest_label = labels[-1] if labels else "-"

    # --- summary table ---
    summary_rows = []
    for col in currency_cols:
        s = summaries[col]
        pct = s["pct"]
        pct_sign = "+" if pct >= 0 else ""
        pct_class = "up" if pct >= 0 else "down"
        start_s = f"{s['start']:.4f}" if s["start"] is not None else "-"
        latest_s = f"{s['latest']:.4f}" if s["latest"] is not None else "-"
        min_s = f"{s['min']:.4f}" if s["min"] is not None else "-"
        max_s = f"{s['max']:.4f}" if s["max"] is not None else "-"
        summary_rows.append(
            f"<tr><td>{escape(col)}</td><td>{start_s}</td><td>{latest_s}</td>"
            f'<td class="{pct_class}">{pct_sign}{pct:.2f}%</td><td>{min_s}</td><td>{max_s}</td></tr>'
        )
    summary_rows_html = "\n          ".join(summary_rows)

    # --- travel takeaway (dynamic, from live calculated values; Asian currencies only) ---
    ranked = [(c, summaries[c]["pct"]) for c in currency_cols if summaries.get(c, {}).get("start") is not None]
    negatives = sorted([(c, p) for c, p in ranked if p < 0], key=lambda x: x[1])  # most negative first

    country_names = {
        "THB": "Thailand",
        "JPY": "Japan",
        "SGD": "Singapore",
        "IDR": "Indonesia",
        "VND": "Vietnam",
        "KRW": "South Korea",
        "CNY": "China",
        "SAR": "Saudi Arabia",
    }

    if not negatives:
        takeaway_html = (
            "No tracked Asian currency is down versus its first available 2026 rate yet, "
            "so there’s no clear MYR-stretching discount based on year-to-date moves right now."
        )
    else:
        countries = [f'<span class="down">{escape(country_names.get(c, c))}</span>' for c, _ in negatives]
        places = ", ".join(countries)
        takeaway_html = (
            f"Check flights and hotels first in {places}. MYR gives us more value overall in 2026, "
            f"so they're great places to price out today for a trip."
        )

    # --- 100 MYR converter tiles (Asian) + USD benchmark (separate, not in charts/table/takeaway) ---
    # BNM rates in this dataset are MYR per 1 foreign currency unit (no per-100 scaling needed).
    unit_multiplier = {
        "SGD": 1, "THB": 1, "IDR": 1, "VND": 1, "JPY": 1, "KRW": 1, "CNY": 1, "SAR": 1, "USD": 1
    }
    tile_order = ["SGD", "THB", "IDR", "VND", "JPY", "KRW", "CNY", "SAR"]
    tiles_html = []
    for col in tile_order:
        s = summaries.get(col)
        if not s or s["latest"] is None or s["latest"] == 0:
            converted_str = "-"
            pct_class = "flat"
            pct_label = "n/a"
        else:
            converted = 100.0 / (s["latest"] * unit_multiplier.get(col, 1))
            converted_str = f"{converted:,.2f}"
            pct = s["pct"]
            pct_class = "down" if pct < 0 else ("up" if pct > 0 else "flat")
            pct_label = f"{'+' if pct >= 0 else ''}{pct:.2f}% YTD"
        tiles_html.append(
            f"""<div class="fx-tile">
        <div class="fx-head">{escape(col)}</div>
        <div class="fx-val">{converted_str}</div>
        <div class="fx-sub">{pct_label}</div>
      </div>"""
        )
    fx_tiles_html = "\n      ".join(tiles_html)

    usd_card_html = """<div class="fx-tile fx-usd">
        <div class="fx-head">USD</div>
        <div class="fx-val">-</div>
        <div class="fx-sub">USD not available</div>
      </div>"""
    if usd_series is not None and not usd_series.dropna().empty:
        usd_vals = [float(v) for v in usd_series.dropna().tolist() if float(v) != 0]
        if usd_vals:
            usd_latest = usd_vals[-1]
            usd_100 = 100.0 / (usd_latest * unit_multiplier.get("USD", 1))
            usd_card_html = f"""<div class="fx-tile fx-usd">
        <div class="fx-head">USD</div>
        <div class="fx-val">{usd_100:,.2f}</div>
        <div class="fx-sub">1 USD = {usd_latest:.4f} MYR</div>
      </div>"""

    # --- per-currency chart cards ---
    grid_cards_html = []
    for col in currency_cols:
        s = summaries[col]
        pct = s["pct"]
        pct_sign = "+" if pct >= 0 else ""
        pct_class = "up" if pct >= 0 else "down"
        start_s = f"{s['start']:.4f}" if s["start"] is not None else "-"
        latest_s = f"{s['latest']:.4f}" if s["latest"] is not None else "-"
        min_s = f"{s['min']:.4f}" if s["min"] is not None else "-"
        max_s = f"{s['max']:.4f}" if s["max"] is not None else "-"
        grid_cards_html.append(
            f"""<div class="mini-card">
      <div class="mini-head">
        <h3>{escape(col)}</h3>
        <span class="pct {pct_class}">{pct_sign}{pct:.2f}%</span>
      </div>
      <div class="mini-meta">Start {start_s} | Latest {latest_s} | 2026 Min {min_s} / Max {max_s}</div>
      <div class="mini-box"><canvas id="chart-{escape(col)}"></canvas></div>
    </div>"""
        )
    grid_html = "\n    ".join(grid_cards_html)

    summary_active = "active" if default_view == "summary" else ""
    chart_active = "active" if default_view == "chart" else ""
    table_active = "active" if default_view == "table" else ""
    summary_show = "" if default_view == "summary" else " hidden"
    chart_show = "" if default_view == "chart" else " hidden"
    table_show = "" if default_view == "table" else " hidden"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MYR Exchange Rates : Middle Rate - Jan 2026 onward</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; background: #0f172a; color: #e2e8f0; }}
    h1 {{ font-size: 1.4rem; margin-bottom: 6px; }}
    .meta {{ color: #94a3b8; font-size: 0.9rem; margin-bottom: 14px; }}
    .view-nav {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }}
    .view-btn {{ background: #1e293b; color: #e2e8f0; border: 1px solid #475569; border-radius: 6px; padding: 8px 14px; font-size: 0.88rem; cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; }}
    .view-btn.active {{ background: #0284c7; border-color: #0284c7; color: #ffffff; font-weight: bold; }}
    .view-link {{ color: #cbd5e1; }}
    .view-section {{ margin-top: 8px; }}
    .hidden {{ display: none; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    .section-title {{ font-size: 1.05rem; margin: 6px 0 12px; color: #cbd5e1; }}
    .conclusion {{ color: #e2e8f0; line-height: 1.6; margin: 0; }}
    .table-wrap {{ overflow-x: auto; -webkit-overflow-scrolling: touch; border: 1px solid #334155; border-radius: 6px; }}
    table {{ width: 100%; border-collapse: collapse; background: #1e293b; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #334155; text-align: left; white-space: nowrap; }}
    th {{ background: #0f172a; position: sticky; top: 0; z-index: 2; }}
    tr:hover {{ background-color: #1e3a8a; }}
    .up {{ color: #4ade80; font-weight: bold; }}
    .down {{ color: #f87171; font-weight: bold; }}
    .date-header {{ display: inline-flex; align-items: center; gap: 8px; flex-wrap: nowrap; }}
    .date-select {{ background: #1e293b; color: #e2e8f0; border: 1px solid #475569; border-radius: 5px; padding: 4px 8px; font-size: 0.82rem; cursor: pointer; max-width: 100%; }}
    .date-select:hover, .date-select:focus {{ outline: none; border-color: #38bdf8; }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
    .mode-btn {{ background: #1e293b; color: #e2e8f0; border: 1px solid #475569; border-radius: 6px; padding: 6px 12px; font-size: 0.85rem; cursor: pointer; }}
    .mode-btn.active {{ background: #0284c7; border-color: #0284c7; color: #ffffff; font-weight: bold; }}
    .chart-box {{ position: relative; height: 440px; width: 100%; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }}
    .mini-card {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 12px; }}
    .mini-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 4px; }}
    .mini-head h3 {{ margin: 0; font-size: 1rem; color: #e2e8f0; }}
    .pct {{ font-size: 0.85rem; font-weight: bold; }}
    .mini-meta {{ color: #94a3b8; font-size: 0.75rem; margin-bottom: 8px; line-height: 1.4; }}
    .mini-box {{ position: relative; height: 220px; width: 100%; }}
    .fx-grid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin-top: 14px; }}
    .fx-tile {{ background: #111827; border: 1px solid #334155; border-radius: 8px; padding: 14px 10px; min-width: 0; text-align: center; }}
    .fx-head {{ color: #94a3b8; font-size: 0.8rem; margin-bottom: 8px; letter-spacing: 0.02em; }}
    .fx-val {{ font-size: 1.7rem; font-weight: 700; line-height: 1.1; word-break: break-word; color: #f8fafc; }}
    .fx-val .fx-code {{ font-size: 0.85rem; font-weight: 600; color: #cbd5e1; margin-left: 4px; }}
    .fx-sub {{ margin-top: 8px; font-size: 0.75rem; color: #94a3b8; }}
    .fx-sub2 {{ margin-top: 4px; font-size: 0.78rem; color: #cbd5e1; }}
    .fx-val.up {{ color: #f87171; }}
    .fx-val.down {{ color: #4ade80; }}
    .fx-val.flat {{ color: #fbbf24; }}
    .fx-usd {{ grid-column: 5; grid-row: 1 / span 2; display: flex; flex-direction: column; justify-content: center; align-self: stretch; gap: 8px; min-height: 0; height: 100%; padding: 20px 16px; box-sizing: border-box; background: #121b2a; border-color: #3b4a63; }}
    .fx-usd .fx-val {{ color: #f8fafc; font-size: 2rem; }}
    .fx-usd .fx-sub {{ margin-top: 0; color: #9fb0c7; font-size: 0.82rem; }}
    @media (max-width: 1100px) {{
      .fx-grid {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
      .fx-usd {{ grid-column: 1 / -1; grid-row: auto; min-height: 140px; height: auto; }}
    }}
    @media (max-width: 700px) {{
      .fx-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .fx-val {{ font-size: 1.4rem; }}
    }}
    @media (max-width: 600px) {{
      body {{ margin: 12px; }}
      h1 {{ font-size: 1.15rem; }}
      .chart-box {{ height: 320px; }}
      .mini-box {{ height: 200px; }}
      th, td {{ padding: 8px 10px; font-size: 0.9rem; }}
    }}
  </style>
</head>
<body data-updated="{escape(generated_myt)}">
  <h1>MYR Exchange Rates : Middle Rate - Jan 2026 onward</h1>
  <div class="meta">Updated: {escape(generated_myt)} | Latest: {escape(latest_label)} | Start: {escape(start_label)}</div>

  <div class="view-nav">
    <button type="button" class="view-btn {summary_active}" data-view="summary" onclick="showView('summary')">Summary</button>
    <button type="button" class="view-btn {chart_active}" data-view="chart" onclick="showView('chart')">Line Chart</button>
    <button type="button" class="view-btn {table_active}" data-view="table" onclick="showView('table')">Table View</button>
    <a class="view-btn view-link" href="https://data.bnm.gov.my/data-catalogue/exchangerates_daily_0900" target="_blank" rel="noopener noreferrer">Source</a>
  </div>

  <section id="view-summary" class="view-section{summary_show}">
    <div class="card">
      <h2 class="section-title">2026 Travel Takeaway</h2>
      <p class="conclusion">{takeaway_html}</p>
      <div class="meta" style="margin: 14px 0 0;">What 100 MYR converts to today (latest available 2026 middle rate)</div>
      <div class="fx-grid">
      {fx_tiles_html}
      {usd_card_html}
      </div>
    </div>
    <div class="card">
      <h2 class="section-title">2026 Summary (vs. first available 2026 rate)</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Currency</th><th>Start ({escape(start_label)})</th><th>Latest ({escape(latest_label)})</th><th>% Change</th><th>2026 Min</th><th>2026 Max</th></tr>
          </thead>
          <tbody>
          {summary_rows_html}
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <section id="view-chart" class="view-section{chart_show}">
    <div class="meta">Points: {len(labels)} (Click legend items to hide/show currencies)</div>
    <div class="card">
      <h2 class="section-title">Combined Trend (Normalized, Base = 100)</h2>
      <div class="chart-box"><canvas id="ratesChart"></canvas></div>
    </div>
    <h2 class="section-title">1 Graph Per Currency (2026) — Actual MYR Rate</h2>
    <div class="grid">
    {grid_html}
    </div>
  </section>

  <section id="view-table" class="view-section{table_show}">
    <div class="meta" id="metaInfo">Rows shown: {len(df_2026)} | Updated: {escape(generated_myt)}</div>
    <div class="table-wrap">
      <table class="bnm-table" id="bnmTable">
        <thead>
          <tr>
        {headers_html}
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>
    </div>
  </section>

  <script>
    const labels = {json.dumps(labels)};
    const currencyCols = {json.dumps(currency_cols)};
    const palette = {json.dumps(palette)};
    const rawSeries = {json.dumps(raw_series)};
    const indexedSeries = {json.dumps(indexed_series)};

    function showView(name) {{
      ['summary','chart','table'].forEach(v => {{
        document.getElementById('view-' + v).classList.toggle('hidden', v !== name);
        const btn = document.querySelector('.view-btn[data-view=\"' + v + '\"]');
        if (btn) btn.classList.toggle('active', v === name);
      }});
    }}

    const ctx = document.getElementById("ratesChart").getContext("2d");
    const chart = new Chart(ctx, {{
      type: "line",
      data: {{
        labels,
        datasets: currencyCols.map((col, idx) => ({{
          label: col,
          data: indexedSeries[col],
          borderColor: palette[idx % palette.length],
          backgroundColor: palette[idx % palette.length],
          borderWidth: 2,
          pointRadius: 1.5,
          pointHoverRadius: 5,
          tension: 0.2,
          fill: false
        }}))
      }},
      options: {{
        responsive: true, maintainAspectRatio: false,
        interaction: {{ mode: "index", intersect: false }},
        plugins: {{ legend: {{ labels: {{ color: "#e2e8f0" }} }} }},
        scales: {{
          x: {{ ticks: {{ color: "#94a3b8", maxTicksLimit: 14 }}, grid: {{ color: "#334155" }} }},
          y: {{ ticks: {{ color: "#94a3b8" }}, grid: {{ color: "#334155" }} }}
        }}
      }}
    }});

    currencyCols.forEach((col, idx) => {{
      const c = document.getElementById("chart-" + col);
      if (!c) return;
      const color = palette[idx % palette.length];
      new Chart(c.getContext("2d"), {{
        type: "line",
        data: {{ labels, datasets: [{{ label: col, data: rawSeries[col], borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.2, fill: false }}] }},
        options: {{
          responsive: true, maintainAspectRatio: false,
          interaction: {{ mode: "index", intersect: false }},
          plugins: {{ legend: {{ display: false }} }},
          scales: {{
            x: {{ ticks: {{ color: "#94a3b8", maxTicksLimit: 6, maxRotation: 0 }}, grid: {{ color: "#334155" }} }},
            y: {{ ticks: {{ color: "#94a3b8", maxTicksLimit: 5 }}, grid: {{ color: "#334155" }} }}
          }}
        }}
      }});
    }});

    // table month filter
    (function() {{
      const monthSelect = document.getElementById("dateMonthFilter");
      const rows = document.querySelectorAll("#bnmTable tbody tr");
      const metaEl = document.getElementById("metaInfo");
      const updatedText = document.body.dataset.updated || "";
      function applyMonthFilter(selectedMonth) {{
        let visibleCount = 0;
        rows.forEach((row) => {{
          const rowMonth = row.getAttribute("data-month") || "";
          const show = selectedMonth === "ALL" || rowMonth === selectedMonth;
          row.style.display = show ? "" : "none";
          if (show) visibleCount += 1;
        }});
        if (metaEl) metaEl.textContent = `Rows shown: ${{visibleCount}} | Updated: ${{updatedText}}`;
      }}
      if (monthSelect) monthSelect.addEventListener("change", (e) => applyMonthFilter(e.target.value));
    }})();
  </script>
</body>
</html>
"""


def build_html_chart(df_2026: pd.DataFrame, start_date: str, usd_series: pd.Series | None = None) -> str:
    palette = [
        "#38bdf8",
        "#f97316",
        "#22c55e",
        "#eab308",
        "#a855f7",
        "#ec4899",
        "#14b8a6",
        "#f43f5e",
        "#84cc16",
    ]
    _ = palette  # ensures >=8 distinct colors available for chart rendering
    return build_dashboard_html(df_2026, start_date, default_view="chart", usd_series=usd_series)


# --- STEP 3: GET TO KNOW THE DATA (COLUMNS & LATEST ROW) ---
temp_bnm_data = fetch_or_load_dataset(URL, DATA_PATH, FALLBACK_URL)

if temp_bnm_data is not None:
    print("\n--- STEP 3: SCHEMA & SAMPLE ---")
    print(f"Total columns: {len(temp_bnm_data.columns)}")
    print("Columns:", list(temp_bnm_data.columns))
    print("\nLatest raw row:")
    pprint.pprint(temp_bnm_data.tail(1).to_dict(orient="records")[0])

    # --- STEP 4: CHECK TOTAL ROWS & STORE TEMPORARY TABLE ---
    total_rows, total_cols = temp_bnm_data.shape
    print("\n--- STEP 4: ROW & COLUMN CHECK ---")
    print(f"Total rows: {total_rows} | Total columns: {total_cols}")

    working_df = temp_bnm_data.copy()
    # normalize schema (data.gov.my JSON uses lowercase column names)
    working_df.columns = [str(c).strip() if str(c).lower() in {"date", "rate_type"} else str(c).strip().upper() for c in working_df.columns]
    if "DATE" in working_df.columns:
        working_df = working_df.rename(columns={"DATE": "date"})
    if "RATE_TYPE" in working_df.columns:
        working_df = working_df.rename(columns={"RATE_TYPE": "rate_type"})
    working_df["date"] = pd.to_datetime(working_df["date"], errors="raise")
    if "rate_type" in working_df.columns:
        working_df["rate_type"] = working_df["rate_type"].astype(str).str.lower().str.strip()
    working_df = working_df.sort_values([c for c in ["date", "rate_type"] if c in working_df.columns]).reset_index(drop=True)

    print(
        f"Date range: {working_df['date'].min().date()} to {working_df['date'].max().date()}"
    )
    print("\n--- PREVIEW (TOP 2) ---")
    print(working_df.head(2))
    print("\n... middle rows hidden ...\n")
    print("--- PREVIEW (BOTTOM 2) ---")
    print(working_df.tail(2))

    # --- STEP 5: BUILD A CLEAN TABLE (FILTER RATE TYPE, DATE >= 2026-01-01 & SELECT COLUMNS) ---
    target_cols = ["date", "SGD", "THB", "IDR", "VND", "JPY", "KRW", "CNY", "SAR"]
    available_cols = [c for c in target_cols if c in working_df.columns]

    # Filter to 'middle' rate and dates from 2026-01-01 onward
    filtered_df = working_df[
        (working_df["rate_type"] == "middle")
        & (working_df["date"] >= pd.Timestamp(START_DATE))
    ][available_cols].copy()

    filtered_df = filtered_df.sort_values("date", ascending=False).reset_index(drop=True)
    filtered_df["date"] = filtered_df["date"].dt.strftime("%m-%d")

    print(f"\n--- STEP 5: CLEAN TABLE PREVIEW (MIDDLE RATE, {START_DATE}+) ---")
    print(
        f"Filtered table shape: {filtered_df.shape[0]} rows x {filtered_df.shape[1]} columns"
    )
    print(filtered_df.head(10).to_string(index=False))

    # USD series for Summary benchmark only (not included in charts/table/takeaway)
    usd_series = None
    if "USD" in working_df.columns:
        usd_df = working_df[
            (working_df["rate_type"] == "middle")
            & (working_df["date"] >= pd.Timestamp(START_DATE))
        ][["date", "USD"]].copy()
        usd_df = usd_df.sort_values("date").reset_index(drop=True)
        usd_series = usd_df["USD"]

    # --- STEP 6: EXPORT STANDALONE HTML (DASHBOARD: SUMMARY FIRST) ---
    Path("site").mkdir(exist_ok=True)
    index_html_output = build_dashboard_html(filtered_df, START_DATE, default_view="summary", usd_series=usd_series)
    Path("site/index.html").write_text(index_html_output, encoding="utf-8")
    Path("index.html").write_text(index_html_output, encoding="utf-8")

    js_src = Path("filter.js")
    if js_src.exists():
        shutil.copy2(js_src, Path("site/filter.js"))

    print("\n--- STEP 6: HTML DASHBOARD EXPORT COMPLETE ---")
    print("Wrote site/index.html, index.html, and site/filter.js (Summary view default)")

    # --- STEP 7: BUILD TIME SERIES GRAPH PAGE (CHART VIEW DEFAULT) ---
    chart_html_output = build_dashboard_html(filtered_df, START_DATE, default_view="chart", usd_series=usd_series)
    print("\n--- STEP 7: GRAPH BUILD COMPLETE ---")

    # --- STEP 8: EXPORT STANDALONE GRAPH TO HTML ---
    Path("site/chart.html").write_text(chart_html_output, encoding="utf-8")
    Path("chart.html").write_text(chart_html_output, encoding="utf-8")
    print("\n--- STEP 8: GRAPH HTML EXPORT COMPLETE ---")
    print("Wrote site/chart.html and chart.html")
else:
    print("Error: Could not load BNM dataset.")
    sys.exit(1)
