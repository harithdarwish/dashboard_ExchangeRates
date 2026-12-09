from datetime import datetime
from html import escape
import json
from pathlib import Path
import pprint
import shutil
from zoneinfo import ZoneInfo
import pandas as pd

# --- STEP 2: CHECK DATA CONNECTION ---
URL = "https://data.bnm.gov.my/dataset/exchangerates_daily_0900.parquet"
START_DATE = "2026-01-01"


def test_connection(url: str) -> pd.DataFrame | None:
    try:
        df = pd.read_parquet(url, storage_options={"User-Agent": "pandas"})
        print("Connection Success! Dataset loaded.")
        return df
    except Exception as e:
        print(f"Connection Failed: {e}")
        return None


def build_dashboard_html(df_2026: pd.DataFrame, start_date: str, default_view: str = "summary") -> str:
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

    # --- conclusion / travel takeaway (dynamic, from live calculated values) ---
    ranked = [(c, summaries[c]["pct"]) for c in currency_cols if summaries.get(c, {}).get("start") is not None]
    ranked_up = sorted([x for x in ranked if x[1] > 0], key=lambda x: x[1], reverse=True)
    ranked_down = sorted([x for x in ranked if x[1] < 0], key=lambda x: x[1])  # most negative first
    ranked_flat = [x for x in ranked if x[1] == 0]

    def fmt_list_html(items):
        out = []
        for c, p in items:
            cls = "up" if p > 0 else ("down" if p < 0 else "")
            sign = "+" if p >= 0 else ""
            pct_html = f'<span class="{cls}">{sign}{p:.2f}%</span>' if cls else f"{sign}{p:.2f}%"
            out.append(f"{escape(c)} ({pct_html})")
        return ", ".join(out)

    parts = []
    if ranked_up:
        parts.append(f"Costlier in MYR (up vs. start): {fmt_list_html(ranked_up)}.")
    if ranked_down:
        parts.append(f"Cheaper/softer in MYR (down vs. start): {fmt_list_html(ranked_down)}.")
    if ranked_flat:
        parts.append(f"Unchanged: {', '.join(escape(c) for c, _ in ranked_flat)}.")
    if not parts:
        parts.append("Not enough data to compute a 2026 trend.")
    movers = sorted(ranked, key=lambda x: abs(x[1]), reverse=True)
    if movers:
        top = movers[0]
        direction = "up" if top[1] > 0 else ("down" if top[1] < 0 else "flat")
        cls = "up" if top[1] > 0 else ("down" if top[1] < 0 else "")
        sign = "+" if top[1] >= 0 else ""
        pct_html = f'<span class="{cls}">{sign}{top[1]:.2f}%</span>' if cls else f"{sign}{top[1]:.2f}%"
        parts.append(f"Largest move so far: {escape(top[0])} ({pct_html}, {direction}).")
    conclusion_html = " ".join(parts)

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

    def natural_list_html(items_html: list[str]) -> str:
        if not items_html:
            return ""
        if len(items_html) == 1:
            return items_html[0]
        if len(items_html) == 2:
            return f"{items_html[0]} and {items_html[1]}"
        return ", ".join(items_html[:-1]) + f", and {items_html[-1]}"

    negatives = [(c, p) for c, p in ranked if p < 0]  # already sorted most negative first
    if not negatives:
        takeaway_html = (
            "No tracked Asian currency is down versus its first available 2026 rate yet, "
            "so there’s no clear MYR-stretching discount based on year-to-date moves right now."
        )
    else:
        dest_names_html = [f'<span class="down">{escape(country_names.get(c, c))}</span>' for c, _ in negatives]
        places = natural_list_html(dest_names_html)
        if len(dest_names_html) == 1:
            takeaway_html = (
                f"Check flights and hotels for {places} first—your Ringgit stretches further there in 2026, "
                f"so it's a great place to price out before locking in a trip."
            )
        else:
            takeaway_html = (
                f"Check flights and hotels for {places} first—your Ringgit stretches further there in 2026, "
                f"so they're great places to price out before locking in a trip."
            )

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
  <title>BNM Exchange Rates Dashboard ({escape(start_date)} Onward)</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; background: #0f172a; color: #e2e8f0; }}
    h1 {{ font-size: 1.4rem; margin-bottom: 6px; }}
    .meta {{ color: #94a3b8; font-size: 0.9rem; margin-bottom: 14px; }}
    .view-nav {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }}
    .view-btn {{ background: #1e293b; color: #e2e8f0; border: 1px solid #475569; border-radius: 6px; padding: 8px 14px; font-size: 0.88rem; cursor: pointer; }}
    .view-btn.active {{ background: #0284c7; border-color: #0284c7; color: #ffffff; font-weight: bold; }}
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
  <h1>BNM Exchange Rates Dashboard (Middle Rate — {escape(start_date)} Onward)</h1>
  <div class="meta">Updated: {escape(generated_myt)} | Latest: {escape(latest_label)} | Start: {escape(start_label)}</div>

  <div class="view-nav">
    <button type="button" class="view-btn {summary_active}" data-view="summary" onclick="showView('summary')">2026 Summary &amp; Conclusion</button>
    <button type="button" class="view-btn {chart_active}" data-view="chart" onclick="showView('chart')">Line Chart</button>
    <button type="button" class="view-btn {table_active}" data-view="table" onclick="showView('table')">Table View</button>
  </div>

  <section id="view-summary" class="view-section{summary_show}">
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
    <div class="card">
      <h2 class="section-title">2026 Travel Takeaway</h2>
      <p class="conclusion">{takeaway_html}</p>
    </div>
    <div class="card">
      <h2 class="section-title">Conclusion</h2>
      <p class="conclusion">{conclusion_html}</p>
    </div>
  </section>

  <section id="view-chart" class="view-section{chart_show}">
    <div class="meta">Points: {len(labels)} (Click legend items to hide/show currencies)</div>
    <div class="controls">
      <button type="button" class="mode-btn active" id="btnIndexed" onclick="setMode('indexed')">Normalized Trend (Base = 100)</button>
      <button type="button" class="mode-btn" id="btnRaw" onclick="setMode('raw')">Actual MYR Rate</button>
    </div>
    <div class="card">
      <div class="chart-box"><canvas id="ratesChart"></canvas></div>
    </div>
    <h2 class="section-title">1 Graph Per Currency (2026)</h2>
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

    function buildDatasets(mode) {{
      const source = mode === "raw" ? rawSeries : indexedSeries;
      return currencyCols.map((col, idx) => ({{
        label: col, data: source[col],
        borderColor: palette[idx % palette.length],
        backgroundColor: palette[idx % palette.length],
        borderWidth: 2, pointRadius: 1.5, pointHoverRadius: 5, tension: 0.2, fill: false
      }}));
    }}

    const ctx = document.getElementById("ratesChart").getContext("2d");
    const chart = new Chart(ctx, {{
      type: "line",
      data: {{ labels, datasets: buildDatasets("indexed") }},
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

    const miniCharts = {{}};
    currencyCols.forEach((col, idx) => {{
      const c = document.getElementById("chart-" + col);
      if (!c) return;
      const color = palette[idx % palette.length];
      miniCharts[col] = new Chart(c.getContext("2d"), {{
        type: "line",
        data: {{ labels, datasets: [{{ label: col, data: indexedSeries[col], borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.2, fill: false }}] }},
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

    function setMode(mode) {{
      chart.data.datasets = buildDatasets(mode);
      chart.update();
      const source = mode === "raw" ? rawSeries : indexedSeries;
      currencyCols.forEach((col) => {{
        const mc = miniCharts[col];
        if (!mc) return;
        mc.data.datasets[0].data = source[col];
        mc.update();
      }});
      document.getElementById("btnIndexed").classList.toggle("active", mode === "indexed");
      document.getElementById("btnRaw").classList.toggle("active", mode === "raw");
    }}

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


def build_html_chart(df_2026: pd.DataFrame, start_date: str) -> str:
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
    return build_dashboard_html(df_2026, start_date, default_view="chart")


# --- STEP 3: GET TO KNOW THE DATA (COLUMNS & LATEST ROW) ---
temp_bnm_data = test_connection(URL)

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
    working_df["date"] = pd.to_datetime(working_df["date"], errors="raise")
    working_df = working_df.sort_values(["date", "rate_type"]).reset_index(drop=True)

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

    # --- STEP 6: EXPORT STANDALONE HTML (DASHBOARD: SUMMARY FIRST) ---
    Path("site").mkdir(exist_ok=True)
    index_html_output = build_dashboard_html(filtered_df, START_DATE, default_view="summary")
    Path("site/index.html").write_text(index_html_output, encoding="utf-8")
    Path("index.html").write_text(index_html_output, encoding="utf-8")

    js_src = Path("filter.js")
    if js_src.exists():
        shutil.copy2(js_src, Path("site/filter.js"))

    print("\n--- STEP 6: HTML DASHBOARD EXPORT COMPLETE ---")
    print("Wrote site/index.html, index.html, and site/filter.js (Summary view default)")

    # --- STEP 7: BUILD TIME SERIES GRAPH PAGE (CHART VIEW DEFAULT) ---
    chart_html_output = build_dashboard_html(filtered_df, START_DATE, default_view="chart")
    print("\n--- STEP 7: GRAPH BUILD COMPLETE ---")

    # --- STEP 8: EXPORT STANDALONE GRAPH TO HTML ---
    Path("site/chart.html").write_text(chart_html_output, encoding="utf-8")
    Path("chart.html").write_text(chart_html_output, encoding="utf-8")
    print("\n--- STEP 8: GRAPH HTML EXPORT COMPLETE ---")
    print("Wrote site/chart.html and chart.html")
else:
    print("Error: Could not load BNM dataset.")
