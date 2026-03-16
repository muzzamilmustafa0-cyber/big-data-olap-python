# 3D OLAP Analysis

This module extends the 2D analysis to **three dimensions** — Product × Date × Geography/Store — enabling richer multi-dimensional insights.

## Scripts

### `ssas_3d_olap.py` — Core 3D Analysis
Performs a triple cross-join MDX query and generates 3D Scatter and Surface plots.

### `ssas_3d_olap_insight_visuals.py` — Insight-First Visuals
An enhanced version with richer, more readable visualisations designed for presentation and reporting. No interactive clicking required — every chart tells a story directly.

---

## MDX Query Pattern

```mdx
WITH
  SET [ProdSet] AS EXCEPT( [Dim Product].[Category].MEMBERS, { [Dim Product].[Category].DefaultMember } )
  SET [DateSet] AS TAIL( [Dim Date].[Full Date].MEMBERS, 12 )
  SET [GeoSet]  AS EXCEPT( [Dim Store].[City].MEMBERS, { [Dim Store].[City].DefaultMember } )
SELECT
  NON EMPTY { [Measures].[Amount] } ON COLUMNS,
  NON EMPTY CROSSJOIN( CROSSJOIN([ProdSet], [DateSet]), [GeoSet] ) ON ROWS
FROM [Adventure Works2019]
CELL PROPERTIES VALUE
```

---

## Visualisations Produced

| Chart | Script | Description |
|---|---|---|
| 3D Scatter | `ssas_3d_olap.py` | All three dimensions plotted in 3D space, coloured by value |
| 3D Surface | `ssas_3d_olap.py` | DimA × DimB value surface for one DimC slice |
| Faceted Heatmaps | `ssas_3d_olap_insight_visuals.py` | One heatmap per DimC (Geography), with value annotations |
| Small-Multiples Bars | `ssas_3d_olap_insight_visuals.py` | DimB totals broken down per DimC panel |
| 100% Stacked Bar | `ssas_3d_olap_insight_visuals.py` | Distribution of DimA share across DimB for top DimC |
| Ranked Table | `ssas_3d_olap_insight_visuals.py` | Top 15 (DimA, DimB, DimC) tuples by Value |

---

## Running

```bash
conda activate pycube39

# Core 3D visuals
python ssas_3d_olap.py

# Insight-first visuals
python ssas_3d_olap_insight_visuals.py
```

Outputs are saved to `~/ssas_out_3d/`.
