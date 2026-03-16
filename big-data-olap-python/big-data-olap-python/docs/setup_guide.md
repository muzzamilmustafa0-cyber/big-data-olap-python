# Environment Setup Guide

This guide walks you through setting up everything needed to run the SSAS OLAP Python scripts on a Windows machine.

---

## Prerequisites

- Windows 10 or 11 (ADOMD.NET is Windows-only)
- SQL Server 2019 with Analysis Services installed
- AdventureWorks2019 database loaded into SSAS
- Anaconda or Miniconda installed

---

## Step 1 — Install ADOMD.NET

ADOMD.NET is the .NET driver that `pyadomd` uses to talk to SSAS.

1. Download **SQL Server 2019 Feature Pack** from Microsoft's website
2. Install **Microsoft ADOMD.NET** (look for `ADOMD.NET` in the feature list)
3. Confirm that one of these folders exists after installation:
   - `C:\Program Files\Microsoft.NET\ADOMD.NET\150`
   - `C:\Program Files\Microsoft.NET\ADOMD.NET\130`

---

## Step 2 — Create a Conda Environment

Open Anaconda Prompt and run:

```bash
conda create -n pycube39 python=3.9
conda activate pycube39
```

Using Python 3.9 is recommended for compatibility with `pyadomd`.

---

## Step 3 — Install Python Packages

Navigate to the project root and install:

```bash
pip install -r requirements.txt
```

This installs:
- `pyadomd` — SSAS connector
- `pandas` — data manipulation
- `plotly` — interactive charts
- `openpyxl` / `xlsxwriter` — Excel export
- `numpy` — numerical operations

---

## Step 4 — Verify the SSAS Connection

Open Python and test the connection:

```python
import sys
sys.path.append(r"C:\Program Files\Microsoft.NET\ADOMD.NET\150")
from pyadomd import Pyadomd

conn_str = "Data Source=YOUR_SERVER;Catalog=FactSalesCube;"
with Pyadomd(conn_str) as conn:
    print("Connected successfully!")
```

Replace `YOUR_SERVER` with your SSAS server name (e.g., `IDEALAB2`).

---

## Step 5 — Configure the Scripts

At the top of each script, update these three lines:

```python
SSAS_SERVER  = "YOUR_SERVER_NAME"   # Your machine or server name
SSAS_CATALOG = "FactSalesCube"      # Your SSAS catalog/database name
CUBE_NAME    = "Adventure Works2019"  # Exact cube name in SSAS
```

---

## Troubleshooting

**`ModuleNotFoundError: No module named 'pyadomd'`**
Make sure you activated the correct conda environment: `conda activate pycube39`

**`Could not load file or assembly 'Microsoft.AnalysisServices.AdomdClient'`**
ADOMD.NET is not installed or not found. Check the path in the script matches your installed version (150 for SQL 2019, 130 for SQL 2017).

**`RuntimeError: Child process failed`**
Check the `Child STDERR` output printed by the script. Common causes are wrong server name, wrong catalog name, or SSAS service not running.

**Connection timeout**
Ensure the SSAS service is running in Windows Services (`services.msc` → SQL Server Analysis Services).
