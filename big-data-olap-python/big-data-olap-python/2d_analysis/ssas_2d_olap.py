import sys, os, subprocess, json
from pathlib import Path
import pandas as pd

# ---- SSAS SETTINGS ----
SSAS_SERVER  = "IDEALAB2"
SSAS_CATALOG = "FactSalesCube"
CUBE_NAME    = "Adventure Works2019"

# Where helper + outputs will be written
out_dir = Path.home() / "ssas_out"
out_dir.mkdir(parents=True, exist_ok=True)
helper_path = out_dir / "run_ssas_extract.py"

# ---------------- Helper script (written to disk, then executed in a child process) ----------------
# We use simple token replacement to avoid any { } formatting issues in MDX.
helper_template = r"""
import sys, os, json
from pathlib import Path
import pandas as pd

# Make ADOMD.NET visible (SQL 2019=150; fallback 130/110)
for p in (r"C:\Program Files\Microsoft.NET\ADOMD.NET\150",
          r"C:\Program Files\Microsoft.NET\ADOMD.NET\130",
          r"C:\Program Files\Microsoft.NET\ADOMD.NET\110"):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.append(p)

from pyadomd import Pyadomd

SSAS_SERVER  = r"__SERVER__"
SSAS_CATALOG = r"__CATALOG__"
CUBE_NAME    = r"__CUBE__"
CONN_STR     = f"Data Source={SSAS_SERVER};Catalog={SSAS_CATALOG};"

out_dir = Path(r"__OUTDIR__")
out_dir.mkdir(parents=True, exist_ok=True)

def mdx_to_df(mdx: str) -> pd.DataFrame:
    with Pyadomd(CONN_STR) as conn:
        with conn.cursor().execute(mdx) as cur:
            cols = [c[0] for c in cur.description]
            rows = cur.fetchall()
    return pd.DataFrame.from_records(rows, columns=cols)

def dmv_to_df(rowset: str, where: str = "") -> pd.DataFrame:
    mdx = f"SELECT * FROM {rowset}"
    if where:
        mdx += f" WHERE {where}"
    return mdx_to_df(mdx)

def first_hierarchy_for_dimension(md_hierarchies: pd.DataFrame, dim_unique: str, prefer=()):
    cols = {c.lower(): c for c in md_hierarchies.columns}
    dim_col  = cols.get("dimension_unique_name", "DIMENSION_UNIQUE_NAME")
    hier_col = cols.get("hierarchy_unique_name", "HIERARCHY_UNIQUE_NAME")
    cap_col  = cols.get("hierarchy_caption", "HIERARCHY_CAPTION")
    sub = md_hierarchies[md_hierarchies[dim_col].astype(str).str.lower() == dim_unique.lower()]
    if sub.empty:
        return None
    if prefer:
        caps = sub[cap_col].astype(str)
        for kw in prefer:
            hit = sub[caps.str.contains(kw, case=False, na=False, regex=False)]
            if not hit.empty:
                return hit.iloc[0][hier_col]
    return sub.iloc[0][hier_col]

def pick_measures(md_measures: pd.DataFrame, prefer=("Amount","Quantity"), fallback=("Sales","Order","Count")):
    cols = {c.lower(): c for c in md_measures.columns}
    cap_col  = cols.get("measure_caption") or cols.get("measure_name") or list(cols.values())[0]
    uniq_col = cols.get("measure_unique_name") or cols.get("unique_name") or list(cols.values())[0]
    caps = md_measures[cap_col].astype(str)
    sel = []
    for p in prefer:
        hit = md_measures[caps.str.fullmatch(p, case=False, na=False)]
        if hit.empty:
            hit = md_measures[caps.str.contains(p, case=False, na=False, regex=False)]
        if not hit.empty:
            sel.append(hit.iloc[0][uniq_col])
    if not sel:
        for p in fallback:
            hit = md_measures[caps.str.contains(p, case=False, na=False, regex=False)]
            if not hit.empty:
                sel.append(hit.iloc[0][uniq_col])
    if not sel:
        sel = md_measures[uniq_col].head(2).tolist()
    return sel[:2] if len(sel) >= 2 else sel*2

def to_level_members(hier_unique: str) -> str:
    last = hier_unique.split(".")[-1].strip("[]")
    return f"{hier_unique}.[{last}].MEMBERS"

# --- Pull metadata (DMVs) ---
md_cubes       = dmv_to_df("$SYSTEM.MDSCHEMA_CUBES",       f"CUBE_NAME='{CUBE_NAME}'")
md_measures    = dmv_to_df("$SYSTEM.MDSCHEMA_MEASURES",    f"CUBE_NAME='{CUBE_NAME}'")
md_dimensions  = dmv_to_df("$SYSTEM.MDSCHEMA_DIMENSIONS",  f"CUBE_NAME='{CUBE_NAME}'")
md_hierarchies = dmv_to_df("$SYSTEM.MDSCHEMA_HIERARCHIES", f"CUBE_NAME='{CUBE_NAME}'")

md_cubes.to_csv(out_dir / "md_cubes.csv", index=False)
md_measures.to_csv(out_dir / "md_measures.csv", index=False)
md_dimensions.to_csv(out_dir / "md_dimensions.csv", index=False)
md_hierarchies.to_csv(out_dir / "md_hierarchies.csv", index=False)

# --- Discover and query ---
measures  = pick_measures(md_measures, prefer=("Amount","Quantity"))
prod_hier = first_hierarchy_for_dimension(md_hierarchies, "[Dim Product]", prefer=("Category","Subcategory","Product"))
date_hier = first_hierarchy_for_dimension(md_hierarchies, "[Dim Date]",    prefer=("Full Date","Date","Month","Year","Calendar Year"))
if not prod_hier or not date_hier:
    raise RuntimeError("Could not discover product/date hierarchies from DMVs.")

MEAS_MD = ",\n        ".join(measures)
def build_mdx(product_members_expr: str, date_members_expr: str) -> str:
    return f'''WITH
SET [ProdSet] AS EXCEPT( {product_members_expr}, {{ {prod_hier}.DefaultMember }} )
SET [DateSet] AS TAIL( {date_members_expr}, 12 )
SELECT
  NON EMPTY {{
    {MEAS_MD}
  }} ON COLUMNS,
  NON EMPTY
    CROSSJOIN( [ProdSet], [DateSet] ) ON ROWS
FROM [{CUBE_NAME}]
CELL PROPERTIES VALUE'''

try:
    mdx_text = build_mdx(f"{prod_hier}.MEMBERS", f"{date_hier}.MEMBERS")
    df_raw = mdx_to_df(mdx_text)
except Exception:
    mdx_text = build_mdx(to_level_members(prod_hier), to_level_members(date_hier))
    df_raw = mdx_to_df(mdx_text)

df_raw.to_csv(out_dir / "mdx_result.csv", index=False)
(Path(out_dir / "selection.json")).write_text(
    json.dumps({"measures": measures, "prod_hier": prod_hier, "date_hier": date_hier}, indent=2),
    encoding="utf-8"
)
print("OK")
"""

# Token replacement
helper_code = (helper_template
               .replace("__SERVER__", SSAS_SERVER)
               .replace("__CATALOG__", SSAS_CATALOG)
               .replace("__CUBE__", CUBE_NAME)
               .replace("__OUTDIR__", str(out_dir)))
helper_path.write_text(helper_code, encoding="utf-8")

# ---------------- Run helper in child Python (same interpreter as notebook) ----------------
print("Querying SSAS in child process ...")
proc = subprocess.run([sys.executable, "-u", str(helper_path)], capture_output=True, text=True)
print("Child STDOUT:\n", proc.stdout)
print("Child STDERR:\n", proc.stderr)
if proc.returncode != 0:
    raise RuntimeError("Child process failed. See STDERR above.")

# ---------------- Load outputs & OLAP summaries ----------------
mdx_csv  = out_dir / "mdx_result.csv"
meas_csv = out_dir / "md_measures.csv"
dims_csv = out_dir / "md_dimensions.csv"
hier_csv = out_dir / "md_hierarchies.csv"
sel_json = out_dir / "selection.json"

df_raw         = pd.read_csv(mdx_csv)
md_measures_df = pd.read_csv(meas_csv)
md_dimensions  = pd.read_csv(dims_csv)
md_hierarchies = pd.read_csv(hier_csv)
selection      = json.loads(Path(sel_json).read_text(encoding="utf-8"))

print("=== Selections used by helper ===")
print(selection)

# Friendly names (best-effort)
rename_map = {}
for c in df_raw.columns:
    lc = c.lower()
    if "dim product" in lc and "member_caption" in lc: rename_map[c] = "Product"
    elif "dim date" in lc and "member_caption" in lc:   rename_map[c] = "Date"
    elif c.strip() == "[Measures].[Amount]":            rename_map[c] = "Amount"
    elif c.strip() == "[Measures].[Quantity]":          rename_map[c] = "Quantity"
df = df_raw.rename(columns=rename_map)

# Choose axes + measure
axis_cols = [c for c in ("Product","Date") if c in df.columns]
if len(axis_cols) < 2:
    non_meas = [c for c in df.columns if c not in ("Amount","Quantity","[Measures].[Amount]","[Measures].[Quantity]")]
    axis_cols = (axis_cols + non_meas)[:2]
measure = "Amount" if "Amount" in df.columns else ("Quantity" if "Quantity" in df.columns else df.columns[-1])

df_clean = df[axis_cols + [measure]].copy()
df_clean.columns = ["DimA","DimB","Value"]

print("\n=== Cleaned DataFrame (head) ===")
print(df_clean.head().to_string(index=False))

# --- SSAS metadata snippets (for report) ---
def pick_cols(df: pd.DataFrame, wanted_set):
    return [c for c in df.columns if c.lower() in wanted_set]

print("\n=== Measures (sample) ===")
cols = pick_cols(md_measures_df, {"measure_unique_name","measure_caption","measuregroup_name"})
print((md_measures_df[cols].head(12) if cols else md_measures_df.head(12)).to_string(index=False))

print("\n=== Dimensions (sample) ===")
cols = pick_cols(md_dimensions, {"dimension_unique_name","dimension_caption","dimension_type"})
print((md_dimensions[cols].head(10) if cols else md_dimensions.head(10)).to_string(index=False))

print("\n=== Hierarchies (sample) ===")
cols = pick_cols(md_hierarchies, {"hierarchy_unique_name","hierarchy_caption","dimension_unique_name"})
print((md_hierarchies[cols].head(12) if cols else md_hierarchies.head(12)).to_string(index=False))

# --- OLAP-style summaries ---
rollup_B = df_clean.groupby("DimB", as_index=False)["Value"].sum().sort_values("DimB")
pivot_AB = df_clean.pivot_table(index="DimA", columns="DimB", values="Value", aggfunc="sum", fill_value=0)

print(f"\n=== Roll-up by {df_clean.columns[1]} ===")
print(rollup_B.to_string(index=False))

print(f"\n=== Pivot ({df_clean.columns[0]} × {df_clean.columns[1]}) ===")
print(pivot_AB.head().to_string())

# --- Optional export to Excel (auto-detect engine) ---
excel_engine = None
try:
    import openpyxl  # preferred default writer for .xlsx
    excel_engine = "openpyxl"
except Exception:
    try:
        import xlsxwriter  # alternative writer
        excel_engine = "xlsxwriter"
    except Exception:
        excel_engine = None

if excel_engine:
    xlsx_path = out_dir / "ssas_report.xlsx"
    with pd.ExcelWriter(xlsx_path, engine=excel_engine) as xw:
        df_clean.to_excel(xw, sheet_name="CleanedData", index=False)
        rollup_B.to_excel(xw, sheet_name="RollupB", index=False)
        pivot_AB.to_excel(xw, sheet_name="PivotAB")
        md_measures_df.to_excel(xw, sheet_name="Measures", index=False)
        md_dimensions.to_excel(xw, sheet_name="Dimensions", index=False)
        md_hierarchies.to_excel(xw, sheet_name="Hierarchies", index=False)
        pd.DataFrame([selection]).to_excel(xw, sheet_name="Selection", index=False)
    print(f"\nExcel workbook saved to: {xlsx_path}")
else:
    print("\n[Info] Excel export skipped — install one of:")
    print("       pip install openpyxl")
    print("       or")
    print("       pip install XlsxWriter")

# --- Plotly inline charts (and also save as HTML for sharing) ---
PLOTLY_OK = True
try:
    import plotly.express as px
    import plotly.graph_objects as go
except Exception as e:
    PLOTLY_OK = False
    print("\n[Info] Plotly charts skipped. Install with:")
    print("       pip install plotly")
    print("       Error detail:", e)

if PLOTLY_OK:
    # 1) Bar: Value by DimB (last 12)
    fig1 = px.bar(rollup_B, x=rollup_B["DimB"].astype(str), y="Value",
                  title=f"Value by {df_clean.columns[1]} (last 12)",
                  labels={"x": df_clean.columns[1], "Value": "Value"})
    fig1.show()  # inline
    html1 = out_dir / "chart_value_by_dimB.html"
    fig1.write_html(str(html1), include_plotlyjs="cdn")
    print("Saved:", html1)

    # 2) Heatmap: Value (DimA × DimB)
    heat_x = [str(c) for c in pivot_AB.columns]
    heat_y = [str(i) for i in pivot_AB.index]
    fig2 = go.Figure(data=go.Heatmap(
        z=pivot_AB.values,
        x=heat_x,
        y=heat_y,
        colorbar_title="Value"
    ))
    fig2.update_layout(title=f"Heatmap: Value ({df_clean.columns[0]} × {df_clean.columns[1]}, last 12)",
                       xaxis_title=df_clean.columns[1],
                       yaxis_title=df_clean.columns[0])
    fig2.show()  # inline
    html2 = out_dir / "chart_heatmap.html"
    fig2.write_html(str(html2), include_plotlyjs="cdn")
    print("Saved:", html2)

    # 3) Trend for first DimA
    if len(pivot_AB.index):
        firstA = str(pivot_AB.index[0])
        fig3 = go.Figure()
        fig3.add_trace(go.Scatter(
            x=[str(c) for c in pivot_AB.columns],
            y=pivot_AB.loc[pivot_AB.index[0]].values,
            mode="lines+markers",
            name=firstA
        ))
        fig3.update_layout(title=f"Trend — {firstA} (last 12)",
                           xaxis_title=df_clean.columns[1],
                           yaxis_title="Value")
        fig3.show()  # inline
        html3 = out_dir / f"chart_trend_{firstA}.html"
        fig3.write_html(str(html3), include_plotlyjs="cdn")
        print("Saved:", html3)

print("\nAll done. Outputs saved in:", out_dir)