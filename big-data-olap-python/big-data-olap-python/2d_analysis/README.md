# 2D OLAP Analysis

This module connects to SSAS, extracts cube metadata dynamically, and performs **2D OLAP analysis** across two dimensions (Product × Date).

## What the Script Does

### Step 1 — Metadata Discovery
Queries SSAS system DMVs to discover the available measures, dimensions and hierarchies automatically — no hardcoded names needed.

### Step 2 — MDX Query
Builds and executes an MDX query using a cross-join of Product and Date sets, fetching the last 12 time periods:
```mdx
WITH
  SET [ProdSet] AS EXCEPT( [Dim Product].[Category].MEMBERS, { [Dim Product].[Category].DefaultMember } )
  SET [DateSet] AS TAIL( [Dim Date].[Full Date].MEMBERS, 12 )
SELECT
  NON EMPTY { [Measures].[Amount], [Measures].[Quantity] } ON COLUMNS,
  NON EMPTY CROSSJOIN( [ProdSet], [DateSet] ) ON ROWS
FROM [Adventure Works2019]
CELL PROPERTIES VALUE
```

### Step 3 — OLAP Aggregations
- **Roll-up**: totals by Date dimension
- **Pivot**: Product × Date cross-tabulation

### Step 4 — Outputs
| Output | Description |
|---|---|
| `ssas_report.xlsx` | Multi-sheet workbook: cleaned data, rollup, pivot, metadata |
| `chart_value_by_dimB.html` | Bar chart: Value by Date (last 12 periods) |
| `chart_heatmap.html` | Heatmap: Product × Date |
| `chart_trend_*.html` | Trend line for the top product |

## Running

```bash
conda activate pycube39
python ssas_2d_olap.py
```

Outputs are saved to `~/ssas_out/`.
