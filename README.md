# MYR Exchange Rates: Middle Rate - Jan 2026 onward

An automated static data pipeline and web dashboard that transforms Bank Negara Malaysia (BNM) daily middle exchange rates into actionable foreign currency conversion insights for 2026.

---

## 1. Objective

The primary engineering objective is to develop an automated, lightweight data pipeline that retrieves, filters, normalizes, and transforms Bank Negara Malaysia (BNM) daily middle exchange rate data into a static web dashboard.

The pipeline focuses exclusively on daily exchange rate records satisfying the following conditions:

- `rate_type == "middle"`
- `date >= "2026-01-01"`

Rather than displaying raw foreign exchange (FX) data, the project translates exchange rate movements into practical purchasing power information by calculating the equivalent foreign currency received for every **100 MYR**.

### User-Facing Objective

The dashboard provides a comparative view of Malaysian Ringgit purchasing power across eight Asian travel currencies:

| Currency Code | Country / Region |
|---|---|
| SGD | Singapore |
| THB | Thailand |
| IDR | Indonesia |
| VND | Vietnam |
| JPY | Japan |
| KRW | South Korea |
| CNY | China |
| SAR | Saudi Arabia |

Additionally, USD is included as a global benchmark to provide an international reference point for MYR performance.

The dashboard focuses on three key indicators:

1. **100 MYR Conversion Equivalent:** The amount of foreign currency obtainable with 100 MYR using the latest available middle exchange rate.
2. **Year-to-Date (YTD) Percentage Change:** The percentage movement in the effective MYR exchange rate since the beginning of 2026.
3. **Automated Travel Insights:** Dynamically generated observations identifying Asian currencies against which MYR has appreciated.

### Engineering Approach

The project adopts a serverless static architecture.

Instead of maintaining a backend application, API server, or relational database, Python handles data processing and generates static HTML, JavaScript, and chart-ready datasets.

The resulting dashboard is deployed through GitHub Actions and hosted using GitHub Pages.

This approach provides automated updates while keeping infrastructure requirements and operational overhead minimal.

---

## 2. System Architecture & Data Pipeline

### 2.1 Overall Architecture

The project follows a linear Extract, Transform, Load (ETL) workflow, followed by static website generation and deployment.

```text
        BANK NEGARA MALAYSIA (BNM)
        Daily Exchange Rate Dataset
                    |
                    v
          dataExchageRates.py
                    |
                    v
           DATA INGESTION
          Read Raw BNM Dataset
                    |
                    v
           DATA FILTERING
          rate_type == middle
          date >= 2026-01-01
                    |
                    v
         UNIT NORMALIZATION
       Apply Currency Multipliers
                    |
                    v
          DATA TRANSFORMATION
       +------------------------+
       | 100 MYR Equivalents    |
       | YTD Percentage Change  |
       | Base = 100 Index       |
       +------------------------+
                    |
                    v
        AUTOMATED INSIGHT ENGINE
       Identify MYR Appreciation
       Rank Asian Travel Currencies
       Generate Travel Takeaway
                    |
                    v
          STATIC SITE GENERATION
       +------------------------+
       | site/index.html        |
       | index.html             |
       | site/filter.js         |
       | site/chart.html        |
       | chart.html             |
       +------------------------+
                    |
                    v
          GITHUB ACTIONS CI/CD
             run.sh
                    |
                    v
             GITHUB PAGES
                    |
                    v
          STATIC WEB DASHBOARD
       Summary | Line Chart | Table
```

### 2.2 Ingestion & Filtering (`dataExchageRates.py`)

The Python script `dataExchageRates.py` serves as the main data processing component.

It reads the raw daily exchange rate dataset published by Bank Negara Malaysia and isolates the records required for the dashboard.

**Data ingestion**

The pipeline uses Python and Pandas to load and manipulate the source dataset.

The processing sequence consists of:

1. Reading the raw BNM exchange rate dataset.
2. Parsing the date column into a consistent datetime format.
3. Filtering records according to the required rate type.
4. Restricting the dataset to records from 1 January 2026 onward.
5. Selecting the required currency records and target columns.

**Filtering conditions**

```python
df = df[
    (df["rate_type"] == "middle") &
    (df["date"] >= "2026-01-01")
]
```

The resulting dataset contains only the relevant daily middle exchange rates for the 2026 reporting period.

**Target columns**

| Column | Purpose |
|---|---|
| `date` | Exchange rate observation date |
| `currency_code` | ISO currency identifier |
| `rate` | Published exchange rate |
| `rate_type` | Exchange rate classification |

The pipeline subsequently isolates the eight Asian travel currencies and USD for their respective dashboard components.

### 2.3 Unit Normalization & Conversion Logic

One important data engineering consideration is that exchange rates are not necessarily quoted using the same foreign currency unit.

Some currencies are quoted per one unit, while others are quoted per 100 units.

Using the published rate directly without accounting for this difference would produce inaccurate conversion equivalents.

**Currency unit multiplier**

The pipeline implements an explicit currency-to-unit-multiplier mapping.

| Currency | Unit Multiplier | Interpretation |
|---|---:|---|
| SGD | 1 | Rate per 1 SGD |
| THB | 1 | Rate per 1 THB |
| IDR | 100 | Rate per 100 IDR |
| VND | 100 | Rate per 100 VND |
| JPY | 100 | Rate per 100 JPY |
| KRW | 100 | Rate per 100 KRW |
| CNY | 1 | Rate per 1 CNY |
| SAR | 1 | Rate per 1 SAR |
| USD | 1 | Rate per 1 USD |

*The multiplier mapping must match the actual unit convention in the BNM source data. It should be validated against the published dataset whenever the source format changes.*

**Conversion formula**

First, normalize the published rate into MYR per one foreign currency unit:

```python
normalized_rate = latest_rate / unit_multiplier
```

Then calculate the foreign currency equivalent of 100 MYR:

\[
100\ MYR\ Equivalent =
\frac{100}{latest\_rate / unit\_multiplier}
\]

Python implementation:

```python
myr_equivalent = 100 / (
    latest_rate / unit_multiplier
)
```

For example, if the effective exchange rate is 3.30 MYR per SGD:

\[
100 / 3.30 = 30.3030\ SGD
\]

This means 100 MYR is equivalent to approximately 30.30 SGD.

**YTD percentage change**

The dashboard calculates the percentage movement between the first available observation in the 2026 dataset and the latest available observation.

\[
YTD\ Change(\%) =
\frac{Latest\ Value - Start\ Value}
{Start\ Value} \times 100
\]

Python implementation:

```python
pct_change = (
    (latest_val - start_val) / start_val
) * 100
```

The calculation uses normalized MYR-per-one-unit rates to ensure consistent comparisons across currencies.

Interpretation:

- `pct_change < 0`: MYR has appreciated against the foreign currency.
- `pct_change > 0`: MYR has depreciated against the foreign currency.
- `pct_change == 0`: No change relative to the starting observation.

The first available observation on or after 1 January 2026 acts as the baseline. This avoids assuming that a rate observation exists for every calendar day.

### 2.4 Automated Insight Generation

The pipeline includes a deterministic rule-based insight engine to translate numerical exchange rate movements into understandable travel observations.

Rather than manually writing market commentary, Python generates the takeaway from the calculated YTD percentage changes.

**Rule engine workflow**

1. Exclude USD from the Asian travel currency analysis.
2. Identify Asian currencies with `pct_change < 0`.
3. Sort qualifying currencies by the magnitude of MYR appreciation.
4. Map currency codes to their corresponding country names.
5. Construct a dynamic travel takeaway string.

Example filtering:

```python
appreciated_currencies = [
    currency
    for currency in asian_currencies
    if currency["pct_change"] < 0
]
```

Example sorting:

```python
appreciated_currencies.sort(
    key=lambda x: x["pct_change"]
)
```

Sorting in ascending numerical order places the most negative percentage change first, representing the strongest MYR appreciation under this calculation.

**Country mapping**

```python
country_mapping = {
    "SGD": "Singapore",
    "THB": "Thailand",
    "IDR": "Indonesia",
    "VND": "Vietnam",
    "JPY": "Japan",
    "KRW": "South Korea",
    "CNY": "China",
    "SAR": "Saudi Arabia"
}
```

**Dynamic travel takeaway**

The resulting insight is constructed from the currencies that satisfy the appreciation condition.

Example output:

> In 2026, MYR has strengthened against THB, IDR, and VND, making travel to Thailand, Indonesia, and Vietnam relatively more affordable based on the exchange rate movement.

The message changes automatically when new BNM observations produce different YTD results.

This is a deterministic data-driven insight, not a prediction of future exchange rates or a guarantee of actual travel affordability. Other costs, including accommodation, transport, and local inflation, are outside the calculation.

### 2.5 Static Build & CI/CD Deployment

The project uses a static site generation approach to convert processed exchange rate data into deployable HTML and JavaScript assets.

The build process is initiated through:

```bash
./run.sh
```

The script orchestrates the Python processing and static website generation workflow.

**Generated outputs**

| File | Responsibility |
|---|---|
| `site/index.html` | Generated summary dashboard |
| `index.html` | Root-level dashboard entry point |
| `site/filter.js` | JavaScript supporting the dashboard's data filtering and frontend interactions |
| `site/chart.html` | Generated chart interface |
| `chart.html` | Root-level chart entry point |

The generated files are static resources that can be served directly by GitHub Pages.

**GitHub Actions automation**

The CI/CD workflow is configured in:

```text
.github/workflows/pipeline_ExchangeRates.yml
```

Its responsibility is to automate the build and deployment process.

The workflow connects the data processing script, generated website assets, and GitHub Pages publishing process.

```text
BNM Data Source
      |
      v
GitHub Actions Trigger
      |
      v
Execute run.sh
      |
      v
Run Python Pipeline
      |
      v
Generate HTML / JS
      |
      v
Publish Static Assets
      |
      v
GitHub Pages Deployment
      |
      v
Updated Dashboard
```

This architecture removes the need for a continuously running application server or database.

**Why static architecture?**

| Traditional Backend | Static Architecture |
|---|---|
| Requires backend runtime | No application server required |
| May require database maintenance | No database required |
| API endpoints needed for dynamic serving | Pre-generated HTML/JS |
| Server infrastructure overhead | GitHub Pages hosting |
| Backend deployment and monitoring | Automated CI/CD deployment |

The trade-off is that data processing happens during the build rather than through live server-side requests.

Consequently, dashboard updates depend on successful pipeline execution and deployment.

---

## 3. Frontend UI & Visualization Design

The frontend is developed using HTML5, CSS3 Grid, and Vanilla JavaScript.

The interface is organized into three interactive views, allowing users to examine the same exchange rate dataset from different perspectives.

### 3.1 Navigation Bar

The navigation bar contains three interactive JavaScript view tabs and one external source link.

| Navigation | Function |
|---|---|
| Summary | Displays the default currency overview |
| Line Chart | Displays normalized and individual currency trends |
| Table View | Displays the complete 2026 dataset |
| Source | Opens the official BNM data catalogue |

The three dashboard views are controlled using JavaScript without requiring a page reload for normal view switching.

The Source anchor provides direct access to the original BNM dataset.

### 3.2 View 1 — Summary (Default)

The Summary view provides an at-a-glance overview of MYR purchasing power.

It uses a responsive CSS Grid layout to organize the currency cards and benchmark information.

**A. Dynamic 2026 Travel Takeaway Banner**

The banner is positioned prominently above the currency cards.

Its content is generated by the Python insight engine based on the latest YTD percentage changes.

Its purpose is to identify Asian travel destinations where MYR has strengthened against the local currency.

**B. Asian Currency Stat Cards**

The dashboard displays eight Asian currency cards in a 4 × 2 grid.

Each card presents two key metrics:

- `100 MYR`: Latest foreign currency conversion equivalent.
- `% YTD`: Percentage change in the effective MYR exchange rate since the first available 2026 observation.

The visual design follows a Grafana-inspired dark dashboard aesthetic.

Design characteristics:

- Dark background for visual contrast.
- Clean white numeric values.
- Clearly differentiated currency identifiers.
- Green indicators for positive MYR appreciation.
- Red or contrasting indicators for MYR depreciation.
- Responsive CSS Grid layout for different screen sizes.

The purpose is to make currency comparisons immediately understandable without requiring users to interpret raw exchange rate values.

**C. USD Global Benchmark Card**

USD is deliberately separated from the eight Asian travel currency cards.

The benchmark card uses:

```css
grid-row: span 2;
```

This creates a vertically extended card alongside the two rows of Asian currency cards.

It displays:

| Metric | Description |
|---|---|
| 100 MYR in USD | Latest USD conversion equivalent |
| 1 USD = X.XXXX MYR | Normalized MYR cost of one USD |

Separating USD from the Asian travel cards provides an international reference point without mixing global benchmarking with regional travel analytics.

### 3.3 View 2 — Line Chart

The Line Chart view provides historical context for exchange rate movements throughout the 2026 reporting period.

It contains two visualization categories.

**A. Combined Normalized Trend Chart**

The combined chart compares all eight Asian currencies using a normalized index.

The baseline is set to 100 using the first available observation for each currency in January 2026.

The normalization formula is:

\[
Index_t =
\frac{Rate_t}{Rate_{baseline}}
\times 100
\]

This allows currencies with significantly different nominal exchange rates to be compared on a common indexed scale.

For example:

- Index = 100: Same effective rate as the baseline.
- Index = 105: The MYR-per-unit rate is 5% higher.
- Index = 95: The MYR-per-unit rate is 5% lower.

A falling index indicates MYR appreciation against the respective currency, while a rising index indicates MYR depreciation.

**B. Individual Currency Rate Charts**

In addition to the combined chart, the dashboard provides individual actual MYR exchange rate charts for each of the eight Asian currencies.

These charts preserve the actual normalized exchange rate values rather than converting them into an index.

USD is excluded from this visualization to prevent scale distortion and unnecessary visual clutter when comparing Asian currencies.

| Visualization | Currency Coverage | Measurement |
|---|---|---|
| Combined trend | 8 Asian currencies | Base = 100 |
| Individual trend charts | 8 Asian currencies | Actual MYR-per-unit rate |
| USD | Excluded | Kept in Summary benchmark |

This separation allows users to compare relative movements across currencies while retaining the ability to examine individual exchange rate histories.

### 3.4 View 3 — Table View

The Table View provides the complete filtered 2026 exchange rate dataset for the eight Asian travel currencies.

Unlike the Summary view, which prioritizes the latest conversion equivalents, the table focuses on historical records and detailed data inspection.

Its primary responsibilities include:

- Displaying daily exchange rate observations.
- Identifying currency codes.
- Showing historical dates.
- Presenting the corresponding middle exchange rates.
- Supporting chronological comparison across the eight currencies.

The table uses the same filtered dataset generated by the Python pipeline.

This ensures that the dashboard does not independently calculate or reinterpret the source dataset in the browser.

The Table View provides a transparent data reference for users who want to inspect the underlying observations behind the summary metrics and charts.

---

## 4. Conclusion

The MYR Exchange Rates dashboard demonstrates how an automated data engineering pipeline can transform publicly available financial datasets into a practical, interactive frontend application without requiring traditional backend infrastructure.

The project combines Python-based ETL processing, deterministic financial calculations, automated insight generation, static website generation, and GitHub Actions CI/CD deployment.

Several engineering trade-offs define the solution:

**1. Zero-maintenance static hosting**

Using GitHub Pages eliminates the need to maintain an application server, database, or backend runtime. The generated website can be delivered as static HTML, CSS, and JavaScript.

**2. Deterministic data transformations**

Currency normalization, conversion calculations, YTD comparisons, and automated insights are handled consistently within the Python pipeline.

This creates a clear separation between data processing and frontend presentation.

**3. Separation of global benchmarking and regional travel analytics**

USD serves as a global benchmark, while the eight Asian currencies are used for regional travel purchasing power analysis.

This prevents the global reference currency from distorting the visual comparison of Asian exchange rate movements.

**4. Automated and reproducible deployment**

GitHub Actions connects the processing workflow with static site deployment, reducing manual publishing requirements.

### Potential Future Enhancements

The architecture provides a foundation for additional features without introducing unnecessary backend complexity.

| Enhancement | Description |
|---|---|
| Custom MYR Calculator | Allow users to enter their own MYR amount using Vanilla JavaScript. |
| Currency Selection | Enable users to select specific currencies for comparison. |
| Historical Date Comparison | Compare conversion equivalents between two selected dates. |
| Data Export | Allow users to download filtered exchange rate records as CSV. |
| Improved Mobile Layout | Further optimize chart sizing, card spacing, and navigation for mobile screens. |
| Data Validation | Add automated checks for missing observations, duplicate dates, and unexpected rate values. |

Overall, the project demonstrates the practical application of data engineering and frontend development principles to build a lightweight, automated financial information dashboard using publicly available BNM data.

---

## 5. Source & References

### Official Data Source

**Bank Negara Malaysia (BNM) — Daily Exchange Rates**

The official BNM Data Catalogue provides the daily exchange rate dataset used as the primary source for ingestion and transformation.

- [BNM Daily Exchange Rates — Data Catalogue](https://data.bnm.gov.my/data-catalogue/exchangerates_daily_0900)

### Technical Stack

| Technology | Role |
|---|---|
| Python | Data ingestion and transformation |
| Pandas | Dataset filtering, normalization, and calculations |
| HTML5 | Static dashboard structure |
| CSS3 Grid | Responsive dashboard layout |
| Vanilla JavaScript | Interactive navigation, frontend logic, and visualizations |
| GitHub Actions | Automated pipeline execution and CI/CD |
| GitHub Pages | Static website hosting |

### Key Project Files

| File | Purpose |
|---|---|
| `dataExchageRates.py` | Main Python data processing pipeline |
| `run.sh` | Build execution script |
| `.github/workflows/pipeline_ExchangeRates.yml` | GitHub Actions automation |
| `site/index.html` | Generated dashboard |
| `site/filter.js` | Frontend filtering and interaction logic |
| `site/chart.html` | Generated chart interface |
| `index.html` | Root dashboard entry point |
| `chart.html` | Root chart entry point |

**Project:** MYR Exchange Rates: Middle Rate - Jan 2026 onward

**Architecture:** Automated ETL + Static Site Generation + CI/CD

**Data Provider:** Bank Negara Malaysia (BNM)
