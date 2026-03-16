
import sys, os, subprocess, json
from pathlib import Path
import pandas as pd

# ----  SSAS SETTINGS ----
SSAS_SERVER  = "IDEALAB2"
SSAS_CATALOG = "FactSalesCube"
CUBE_NAME    = "Adventure Works2019"

# Where helper + outputs will be written
out_dir = Path.home() / "ssas_out_3d"
out_dir.mkdir(parents=True, exist_ok=True)
helper_path = out_dir / "run_ssas_extract_3d.py"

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
    # "[Dim Date].[Full Date]" -> "[Dim Date].[Full Date].[Full Date].MEMBERS"
    last = hier_unique.split(".")[-1].strip("[]")
    return f"{hier_unique}.[{last}].MEMBERS"

# --- Pull metadata (DMVs) ---
md_measures    = dmv_to_df("$SYSTEM.MDSCHEMA_MEASURES",    f"CUBE_NAME='{CUBE_NAME}'")
md_dimensions  = dmv_to_df("$SYSTEM.MDSCHEMA_DIMENSIONS",  f"CUBE_NAME='{CUBE_NAME}'")
md_hierarchies = dmv_to_df("$SYSTEM.MDSCHEMA_HIERARCHIES", f"CUBE_NAME='{CUBE_NAME}'")

md_measures.to_csv(out_dir / "md_measures.csv", index=False)
md_dimensions.to_csv(out_dir / "md_dimensions.csv", index=False)
md_hierarchies.to_csv(out_dir / "md_hierarchies.csv", index=False)

# --- Discover three dimensions & measures ---
measures  = pick_measures(md_measures, prefer=("Amount","Quantity"))

prod_hier = first_hierarchy_for_dimension(md_hierarchies, "[Dim Product]", prefer=("Category","Subcategory","Product"))
date_hier = first_hierarchy_for_dimension(md_hierarchies, "[Dim Date]",    prefer=("Full Date","Date","Month","Year","Calendar Year"))

# Third dimension: prefer Store, else Customer
geo_dim   = "[Dim Store]" if not md_dimensions.empty and (md_dimensions["DIMENSION_UNIQUE_NAME"].astype(str).str.contains(r"\[Dim Store\]", case=False, na=False).any()) else "[Dim Customer]"
geo_hier  = first_hierarchy_for_dimension(md_hierarchies, geo_dim, prefer=("City","Country","Store","Geography","State","Region","Full Name"))

if not (prod_hier and date_hier and geo_hier):
    raise RuntimeError("Could not discover 3 hierarchies (Product, Date, Geo). Check cube metadata.")

# --- Build MDX with 3 sets on rows ---
MEAS_MD = ",\n        ".join(measures)

def build_mdx(prod_members_expr: str, date_members_expr: str, geo_members_expr: str) -> str:
    return f'''WITH
SET [ProdSet] AS EXCEPT( {prod_members_expr}, {{ {prod_hier}.DefaultMember }} )
SET [DateSet] AS TAIL( {date_members_expr}, 12 )
SET [GeoSet]  AS EXCEPT( {geo_members_expr},  {{ {geo_hier}.DefaultMember }} )
SELECT
  NON EMPTY {{
    {MEAS_MD}
  }} ON COLUMNS,
  NON EMPTY
    CROSSJOIN( CROSSJOIN([ProdSet],[DateSet]), [GeoSet] ) ON ROWS
FROM [{CUBE_NAME}]
CELL PROPERTIES VALUE'''

def to_members(hier: str) -> str:
    return f"{hier}.MEMBERS"

try:
    mdx_text = build_mdx(to_members(prod_hier), to_members(date_hier), to_members(geo_hier))
    df_raw = mdx_to_df(mdx_text)
except Exception:
    mdx_text = build_mdx(to_level_members(prod_hier), to_level_members(date_hier), to_level_members(geo_hier))
    df_raw = mdx_to_df(mdx_text)

# Persist outputs
df_raw.to_csv(out_dir / "mdx_result_3d.csv", index=False)
(Path(out_dir / "selection_3d.json")).write_text(
    json.dumps({"measures": measures, "prod_hier": prod_hier, "date_hier": date_hier, "geo_hier": geo_hier}, indent=2),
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
print("Querying SSAS (3D) in child process ...")
proc = subprocess.run([sys.executable, "-u", str(helper_path)], capture_output=True, text=True)
print("Child STDOUT:\n", proc.stdout)
print("Child STDERR:\n", proc.stderr)
if proc.returncode != 0:
    raise RuntimeError("Child process failed. See STDERR above.")

# ---------------- Load outputs & shape to 3D tidy ----------------
mdx_csv  = out_dir / "mdx_result_3d.csv"
meas_csv = out_dir / "md_measures.csv"
dims_csv = out_dir / "md_dimensions.csv"
hier_csv = out_dir / "md_hierarchies.csv"
sel_json = out_dir / "selection_3d.json"

df_raw         = pd.read_csv(mdx_csv)
md_measures_df = pd.read_csv(meas_csv)
md_dimensions  = pd.read_csv(dims_csv)
md_hierarchies = pd.read_csv(hier_csv)
selection      = json.loads(Path(sel_json).read_text(encoding="utf-8"))

print("=== Selections used (3D) ===")
print(selection)

# ---- Friendly names (best-effort) ----
rename_map = {}
for c in df_raw.columns:
    lc = c.lower()
    if "dim product" in lc and "member_caption" in lc: rename_map[c] = "Product"
    if "dim date"    in lc and "member_caption" in lc: rename_map[c] = "Date"
    if ("dim store" in lc or "dim customer" in lc) and "member_caption" in lc: rename_map[c] = "Geo"
    if c.strip() == "[Measures].[Amount]":   rename_map[c] = "Amount"
    if c.strip() == "[Measures].[Quantity]": rename_map[c] = "Quantity"
df = df_raw.rename(columns=rename_map)

# Choose axes and measure
axis_candidates = [c for c in ("Product","Date","Geo") if c in df.columns]
# Fallback: take the first three non-measure columns if needed
non_meas = [c for c in df.columns if c not in ("Amount","Quantity","[Measures].[Amount]","[Measures].[Quantity]")]
axes = axis_candidates if len(axis_candidates) >= 3 else (axis_candidates + non_meas)[:3]
measure = "Amount" if "Amount" in df.columns else ("Quantity" if "Quantity" in df.columns else df.columns[-1])

df_3d = df[axes + [measure]].copy()
df_3d.columns = ["DimA","DimB","DimC","Value"]

# Clean up types for plotting
for col in ["DimA","DimB","DimC"]:
    df_3d[col] = df_3d[col].astype(str)

# Aggregate (in case of multi-level members returning duplicates)
df_3d = df_3d.groupby(["DimA","DimB","DimC"], as_index=False)["Value"].sum()

print("\n=== 3D Data (head) ===")
print(df_3d.head().to_string(index=False))

# ---- Optional Excel export (multi-sheet) ----
excel_engine = None
try:
    import openpyxl; excel_engine = "openpyxl"
except Exception:
    try:
        import xlsxwriter; excel_engine = "xlsxwriter"
    except Exception:
        excel_engine = None

if excel_engine:
    xlsx_path = out_dir / "ssas_report_3d.xlsx"
    with pd.ExcelWriter(xlsx_path, engine=excel_engine) as xw:
        df_3d.to_excel(xw, sheet_name="3DData", index=False)
        md_measures_df.to_excel(xw, sheet_name="Measures", index=False)
        md_dimensions.to_excel(xw, sheet_name="Dimensions", index=False)
        md_hierarchies.to_excel(xw, sheet_name="Hierarchies", index=False)
        pd.DataFrame([selection]).to_excel(xw, sheet_name="Selection", index=False)
    print(f"\nExcel workbook saved to: {xlsx_path}")
else:
    print("\n[Info] Excel export skipped — install openpyxl or XlsxWriter")

# ---- 3D Visuals with Plotly (inline + HTML saved) ----
PLOTLY_OK = True
try:
    import plotly.express as px
    import plotly.graph_objects as go
except Exception as e:
    PLOTLY_OK = False
    print("\n[Info] Plotly charts skipped. Install with: pip install plotly")
    print("Error:", e)

if PLOTLY_OK:
    # 1) 3D SCATTER: map categories to integer codes for axes
    # Build categorical code maps for axes
    def cat_codes(series):
        cats = sorted(series.unique().tolist())
        idx = {c:i for i,c in enumerate(cats)}
        return series.map(idx), cats

    x_codes, x_cats = cat_codes(df_3d["DimA"])
    y_codes, y_cats = cat_codes(df_3d["DimB"])
    z_codes, z_cats = cat_codes(df_3d["DimC"])

    fig_scatter3d = go.Figure(data=[go.Scatter3d(
        x=x_codes, y=y_codes, z=z_codes,
        mode='markers',
        marker=dict(size=6, sizemode='area', sizeref=max(df_3d["Value"].max(), 1)/40.0, color=df_3d["Value"], opacity=0.85, colorbar=dict(title="Value")),
        text=[f"DimA={a}<br>DimB={b}<br>DimC={c}<br>Value={v}" for a,b,c,v in df_3d[["DimA","DimB","DimC","Value"]].itertuples(index=False, name=None)]
    )])
    fig_scatter3d.update_layout(
        title="3D Scatter — (DimA × DimB × DimC)",
        scene=dict(
            xaxis_title=f"DimA (categories 0..{len(x_cats)-1})",
            yaxis_title=f"DimB (categories 0..{len(y_cats)-1})",
            zaxis_title=f"DimC (categories 0..{len(z_cats)-1})"
        ),
        height=700
    )
    fig_scatter3d.show()
    html_scatter = out_dir / "chart_3d_scatter.html"
    fig_scatter3d.write_html(str(html_scatter), include_plotlyjs="cdn")
    print("Saved:", html_scatter)

    # 2) 3D SURFACE (over a chosen DimC slice)
    # Pick first category of DimC and pivot into a matrix (DimA × DimB)
    chosen_c = df_3d["DimC"].iloc[0]
    slice_df = df_3d[df_3d["DimC"] == chosen_c].copy()
    if not slice_df.empty:
        mat = slice_df.pivot_table(index="DimA", columns="DimB", values="Value", aggfunc="sum", fill_value=0)
        x = list(mat.columns)  # DimB cats
        y = list(mat.index)    # DimA cats
        z = mat.values

        fig_surface = go.Figure(data=[go.Surface(z=z, x=list(range(len(x))), y=list(range(len(y))) )])
        fig_surface.update_layout(
            title=f"3D Surface — Value for DimC='{chosen_c}' (DimA × DimB)",
            scene=dict(
                xaxis_title="DimB (categories)",
                yaxis_title="DimA (categories)",
                zaxis_title="Value"
            ),
            height=700
        )
        fig_surface.show()
        html_surface = out_dir / f"chart_3d_surface_{chosen_c}.html"
        fig_surface.write_html(str(html_surface), include_plotlyjs="cdn")
        print("Saved:", html_surface)
    else:
        print("[Info] Skipped surface: chosen DimC slice was empty")

print("\nAll done (3D). Outputs saved in:", out_dir)