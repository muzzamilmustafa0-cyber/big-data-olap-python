# Big Data & OLAP Analysis with Python and SSAS

A collection of Python exercises for **multidimensional OLAP analysis** using SQL Server Analysis Services (SSAS) and the Adventure Works 2019 dataset. This repository covers connecting to SSAS, executing MDX queries, and generating interactive visualisations across 2D and 3D cube dimensions.

---

## 📁 Repository Structure

```
big-data-olap-python/
│
├── 2d_analysis/
│   ├── ssas_2d_olap.py               # 2D OLAP: Product × Date analysis
│   └── README.md
│
├── 3d_analysis/
│   ├── ssas_3d_olap.py               # 3D OLAP: Product × Date × Geo (scatter + surface)
│   ├── ssas_3d_olap_insight_visuals.py  # 3D OLAP: advanced insight-first visuals
│   └── README.md
│
├── docs/
│   ├── setup_guide.md                # Environment setup instructions
│   └── mdx_reference.md              # MDX query reference
│
├── requirements.txt
├── .gitignore
└── README.md  ← you are here
```

---

## 🗂️ Exercises Overview

### Day 1 — SSAS Setup (SQL Server Analysis Services)
- Created a Data Source connected to AdventureWorks2019 via ADO.NET
- Built a Data Source View selecting relevant tables
- Designed a Cube in SSAS for multidimensional analysis

### Day 2 — Connecting Python to SSAS
- Connected Python to SSAS using `pyadomd` and ADOMD.NET
- Queried cube metadata (DMVs): measures, dimensions, hierarchies
- Executed MDX queries and loaded results into `pandas` DataFrames
- Exported results to Excel and generated interactive Plotly charts

### Day 3 — 2D OLAP Analysis
- Dynamic dimension discovery via metadata
- MDX cross-join queries across Product × Date hierarchies
- Roll-up aggregations and pivot tables
- Charts: bar charts, heatmaps, trend lines

### Day 4 — 3D OLAP Analysis
- Extended to three dimensions: Product × Date × Geography/Store
- Triple cross-join MDX queries
- 3D Scatter plot and 3D Surface plot with Plotly
- Faceted heatmaps and small-multiples bar charts
- 100% stacked distribution charts and ranked top-15 table

---

## ⚙️ Technical Stack

| Tool / Library | Purpose |
|---|---|
| Python 3.9 | Core language |
| `pyadomd` | SSAS connection via ADOMD.NET |
| `pandas` | Data transformation and aggregation |
| `plotly` | Interactive 2D and 3D visualisations |
| `openpyxl` / `xlsxwriter` | Excel export |
| `subprocess` / `pathlib` | Process management and file I/O |
| SQL Server Analysis Services | OLAP cube server |
| MDX | Multidimensional query language |

---

## 🚀 Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/YOUR_USERNAME/big-data-olap-python.git
cd big-data-olap-python
```

### 2. Create and activate a Conda environment
```bash
conda create -n pycube39 python=3.9
conda activate pycube39
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure SSAS connection
Edit the settings at the top of any script:
```python
SSAS_SERVER  = "YOUR_SERVER_NAME"   # e.g., "IDEALAB2"
SSAS_CATALOG = "FactSalesCube"
CUBE_NAME    = "Adventure Works2019"
```

### 5. Run an analysis
```bash
# 2D Analysis
python 2d_analysis/ssas_2d_olap.py

# 3D Analysis
python 3d_analysis/ssas_3d_olap.py
```

> **Note:** ADOMD.NET must be installed on your Windows machine. See [`docs/setup_guide.md`](docs/setup_guide.md) for full setup instructions.

---

## 📊 Output Files

Each script writes its outputs to a folder in your home directory:

| Script | Output Folder | Key Outputs |
|---|---|---|
| `ssas_2d_olap.py` | `~/ssas_out/` | `ssas_report.xlsx`, `chart_value_by_dimB.html`, `chart_heatmap.html` |
| `ssas_3d_olap.py` | `~/ssas_out_3d/` | `ssas_report_3d.xlsx`, `chart_3d_scatter.html`, `chart_3d_surface_*.html` |
| `ssas_3d_olap_insight_visuals.py` | `~/ssas_out_3d/` | `3d_faceted_heatmaps.html`, `3d_small_multiples_bars.html`, `3d_top15_table.html` |

---

## 📋 Prerequisites

- Windows OS (required for ADOMD.NET)
- SQL Server 2019 (or compatible) with Analysis Services
- AdventureWorks2019 database loaded in SSAS
- Microsoft ADOMD.NET installed at one of:
  - `C:\Program Files\Microsoft.NET\ADOMD.NET\150`
  - `C:\Program Files\Microsoft.NET\ADOMD.NET\130`

---

## 📄 License

This project is for educational purposes. The AdventureWorks dataset is © Microsoft Corporation.
