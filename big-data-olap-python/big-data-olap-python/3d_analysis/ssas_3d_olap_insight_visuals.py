# ============================================================
# SSAS 3D OLAP Analysis — Insight-first visuals (no clicking)
# Server: IDEALAB2 | Catalog: FactSalesCube | Cube: Adventure Works2019
# Output: inline Plotly + exported HTMLs
# ============================================================

import sys, os, subprocess, json
from pathlib import Path
import pandas as pd

# ---------- SETTINGS ----------
SSAS_SERVER  = "IDEALAB2"
SSAS_CATALOG = "FactSalesCube"
CUBE_NAME    = "Adventure Works2019"

# Visualization caps (keep readable)
TOP_A = 12     # max categories for DimA
TOP_B = 12     # max categories for DimB (e.g., months)
TOP_C = 6      # max categories for DimC (facets)

# Output folder
out_dir = Path.home() / "ssas_out_3d"
out_dir.mkdir(parents=True, exist_ok=True)
helper_path = out_dir / "run_ssas_extract_3d.py"

# ---------- Helper script (runs in child process) ----------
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
out_dir      = Path(r"__OUTDIR__")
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

def pick_measure(md_measures: pd.DataFrame, prefer=("Amount","Quantity"), fallback=("Sales","Order","Count")):
    cols = {c.lower(): c for c in md_measures.columns}
    cap_col  = cols.get("measure_caption") or cols.get("measure_name") or list(cols.values())[0]
    uniq_col = cols.get("measure_unique_name") or cols.get("unique_name") or list(cols.values())[0]
    caps = md_measures[cap_col].astype(str)
    for p in prefer:
        hit = md_measures[caps.str.fullmatch(p, case=False, na=False)]
        if hit.empty:
            hit = md_measures[caps.str.contains(p, case=False, na=False, regex=False)]
        if not hit.empty:
            return hit.iloc[0][uniq_col]
    for p in fallback:
        hit = md_measures[caps.str.contains(p, case=False, na=False, regex=False)]
        if not hit.empty:
            return hit.iloc[0][uniq_col]
    return md_measures[uniq_col].iloc[0]

def to_level_members(hier_unique: str) -> str:
    last = hier_unique.split(".")[-1].strip("[]")
    return f"{hier_unique}.[{last}].MEMBERS"

# --- Pull metadata (DMVs) ---
md_measures    = dmv_to_df("$SYSTEM.MDSCHEMA_MEASURES",    f"CUBE_NAME='{CUBE_NAME}'")
md_dimensions  = dmv_to_df("$SYSTEM.MDSCHEMA_DIMENSIONS",  f"CUBE_NAME='{CUBE_NAME}'")
md_hierarchies = dmv_to_df("$SYSTEM.MDSCHEMA_HIERARCHIES", f"CUBE_NAME='{CUBE_NAME}'")

md_measures.to_csv(out_dir / "md_measures.csv", index=False)
md_dimensions.to_csv(out_dir / "md_dimensions.csv", index=False)
md_hierarchies.to_csv(out_dir / "md_hierarchies.csv", index=False)

# --- Discover three hierarchies & one measure ---
measure   = pick_measure(md_measures, prefer=("Amount","Quantity"))
prod_hier = first_hierarchy_for_dimension(md_hierarchies, "[Dim Product]", prefer=("Category","Subcategory","Product"))
date_hier = first_hierarchy_for_dimension(md_hierarchies, "[Dim Date]",    prefer=("Full Date","Date","Month","Year","Calendar Year"))
geo_dim   = "[Dim Store]" if not md_dimensions.empty and (md_dimensions["DIMENSION_UNIQUE_NAME"].astype(str).str.contains(r"\[Dim Store\]", case=False, na=False).any()) else "[Dim Customer]"
geo_hier  = first_hierarchy_for_dimension(md_hierarchies, geo_dim, prefer=("City","Country","Store","Geography","State","Region","Full Name"))
if not (prod_hier and date_hier and geo_hier and measure):
    raise RuntimeError("Could not discover (Product, Date, Geo) + Measure.")

def build_mdx(prod_members_expr: str, date_members_expr: str, geo_members_expr: str) -> str:
    return f'''WITH
SET [ProdSet] AS EXCEPT( {prod_members_expr}, {{ {prod_hier}.DefaultMember }} )
SET [DateSet] AS TAIL( {date_members_expr}, 12 )
SET [GeoSet]  AS EXCEPT( {geo_members_expr},  {{ {geo_hier}.DefaultMember }} )
SELECT
  NON EMPTY {{
    {measure}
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

df_raw.to_csv(out_dir / "mdx_result_3d.csv", index=False)
(Path(out_dir / "selection_3d.json")).write_text(
    json.dumps({"measure": measure, "prod_hier": prod_hier, "date_hier": date_hier, "geo_hier": geo_hier}, indent=2),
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

# Run helper
print("Querying SSAS (3D) in child process ...")
proc = subprocess.run([sys.executable, "-u", str(helper_path)], capture_output=True, text=True)
print("Child STDOUT:\n", proc.stdout)
print("Child STDERR:\n", proc.stderr)
if proc.returncode != 0:
    raise RuntimeError("3D child process failed. See STDERR above.")

# ---------- Load results ----------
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

print("=== 3D Selection ===")
print(selection)

# ---------- Friendly rename ----------
rename_map = {}
for c in df_raw.columns:
    lc = c.lower()
    if "dim product" in lc and "member_caption" in lc: rename_map[c] = "Product"
    if "dim date"    in lc and "member_caption" in lc: rename_map[c] = "Date"
    if ("dim store" in lc or "dim customer" in lc) and "member_caption" in lc: rename_map[c] = "Geo"
    if c.strip() == selection["measure"]:
        rename_map[c] = "Value"

df = df_raw.rename(columns=rename_map)

# Choose axes present + measure
axis_candidates = [c for c in ("Product","Date","Geo") if c in df.columns]
non_meas = [c for c in df.columns if c not in ("Value", selection["measure"])]
axes = axis_candidates if len(axis_candidates) >= 3 else (axis_candidates + non_meas)[:3]
df_3d = df[axes + ["Value"]].copy()
df_3d.columns = ["DimA","DimB","DimC","Value"]

# Normalize types and aggregate duplicates
for col in ["DimA","DimB","DimC"]:
    df_3d[col] = df_3d[col].astype(str)
df_3d = df_3d.groupby(["DimA","DimB","DimC"], as_index=False)["Value"].sum()

print("\n=== 3D Data (head) ===")
print(df_3d.head().to_string(index=False))

# ---------- Limit categories for readable visuals ----------
topA = (df_3d.groupby("DimA")["Value"].sum().sort_values(ascending=False).head(TOP_A)).index.tolist()
topB = (df_3d.groupby("DimB")["Value"].sum().sort_values(ascending=False).head(TOP_B)).index.tolist()
topC = (df_3d.groupby("DimC")["Value"].sum().sort_values(ascending=False).head(TOP_C)).index.tolist()
df_3d_f = df_3d[df_3d["DimA"].isin(topA) & df_3d["DimB"].isin(topB) & df_3d["DimC"].isin(topC)].copy()

# ---------- Plotly visuals (insight-first) ----------
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import math
import numpy as np

# Utility: consistent ordered axes
A = sorted(df_3d_f["DimA"].unique().tolist(), key=lambda s: str(s))
B = sorted(df_3d_f["DimB"].unique().tolist(), key=lambda s: str(s))
C = sorted(df_3d_f["DimC"].unique().tolist(), key=lambda s: str(s))

def pivot_slice(cval):
    sub = df_3d_f[df_3d_f["DimC"] == cval].copy()
    if sub.empty:
        tmp = pd.DataFrame([(a,b,0) for a in A for b in B], columns=["DimA","DimB","Value"])
        return tmp.pivot_table(index="DimA", columns="DimB", values="Value", aggfunc="sum", fill_value=0)
    mat = sub.pivot_table(index="DimA", columns="DimB", values="Value", aggfunc="sum", fill_value=0)
    return mat.reindex(index=A, columns=B, fill_value=0)

# 1) FACETED HEATMAPS (one per DimC) with text annotations
cols = min(3, len(C))
rows = math.ceil(len(C)/cols)
fig_hm = make_subplots(rows=rows, cols=cols, subplot_titles=[f"DimC: {c}" for c in C])

r=cx=1
for ci, cval in enumerate(C):
    mat = pivot_slice(cval)
    z = mat.values
    # Heatmap
    fig_hm.add_trace(go.Heatmap(
        z=z, x=mat.columns, y=mat.index,
        colorbar=dict(title="Value"),
        showscale=(ci==0)  # single colorbar on first
    ), row=r, col=cx)
    # Value labels overlay — readable values in cells
    text = [[f"{v:,.0f}" if v else "" for v in row] for row in z]
    fig_hm.add_trace(go.Heatmap(
        z=np.where(z==0, np.nan, z), x=mat.columns, y=mat.index,
        colorscale=[[0, 'rgba(0,0,0,0)'], [1, 'rgba(0,0,0,0)']],  # transparent overlay
        showscale=False, hoverinfo='skip', text=text, texttemplate="%{text}", textfont={"size":10}
    ), row=r, col=cx)

    cx += 1
    if cx > cols: cx=1; r+=1

fig_hm.update_layout(
    title="Heatmaps — Value (DimA × DimB) faceted by DimC",
    height=370*rows
)
for i in range(1, rows*cols+1):
    fig_hm['layout'][f'xaxis{i}']['title'] = "DimB"
    fig_hm['layout'][f'yaxis{i}']['title'] = "DimA"

fig_hm.show()
fig_hm.write_html(str(out_dir / "3d_faceted_heatmaps.html"), include_plotlyjs="cdn")

# 2) SMALL-MULTIPLES BARS: per-DimC totals by DimB
fig_bars = make_subplots(rows=rows, cols=cols, subplot_titles=[f"DimC: {c}" for c in C])
r=cx=1
for cval in C:
    totals = (df_3d_f[df_3d_f["DimC"]==cval]
              .groupby("DimB", as_index=False)["Value"].sum()
              .set_index("DimB").reindex(B, fill_value=0).reset_index())
    fig_bars.add_trace(go.Bar(x=totals["DimB"], y=totals["Value"],
                              text=[f"{v:,.0f}" for v in totals["Value"]],
                              textposition="outside", cliponaxis=False,
                              name=str(cval), showlegend=False),
                       row=r, col=cx)
    cx+=1
    if cx>cols: cx=1; r+=1

fig_bars.update_layout(
    title="Totals by DimB (one panel per DimC)",
    height=360*rows, xaxis_title="DimB", yaxis_title="Value", bargap=0.25
)
fig_bars.show()
fig_bars.write_html(str(out_dir / "3d_small_multiples_bars.html"), include_plotlyjs="cdn")

# 3) 100% STACKED BAR (distribution across DimA by DimB) — for top DimC
topC_val = (df_3d.groupby("DimC")["Value"].sum().sort_values(ascending=False).index[0])
slice_topC = df_3d_f[df_3d_f["DimC"]==topC_val].copy()
dist = slice_topC.pivot_table(index="DimB", columns="DimA", values="Value", aggfunc="sum", fill_value=0)
dist = dist.reindex(index=B, columns=A, fill_value=0)
row_sums = dist.sum(axis=1).replace(0, 1e-9)
dist_pct = dist.div(row_sums, axis=0) * 100

fig_100 = go.Figure()
for a in A:
    fig_100.add_bar(x=dist_pct.index, y=dist_pct[a], name=str(a))
fig_100.update_layout(barmode="stack",
                      title=f"100% Stacked by DimB — distribution across DimA (DimC={topC_val})",
                      xaxis_title="DimB", yaxis_title="% of Value", yaxis=dict(ticksuffix="%"), height=600,
                      legend_title="DimA")
fig_100.show()
fig_100.write_html(str(out_dir / f"3d_100pct_stacked_dimc_{topC_val}.html"), include_plotlyjs="cdn")

# 4) RANKED TABLE — top 15 tuples (DimA, DimB, DimC) by Value  [FIXED: range -> list(range(...))]
top_rows = df_3d.sort_values("Value", ascending=False).head(15).reset_index(drop=True)
ranks = list(range(1, len(top_rows)+1))  # <-- FIX: make a list, not a range
fig_tbl = go.Figure(data=[go.Table(
    header=dict(values=["Rank","DimA","DimB","DimC","Value"],
                fill_color="#f0f0f0", align="left"),
    cells=dict(values=[
        ranks,
        top_rows["DimA"].astype(str).tolist(),
        top_rows["DimB"].astype(str).tolist(),
        top_rows["DimC"].astype(str).tolist(),
        [f"{v:,.0f}" for v in top_rows["Value"].tolist()],
    ],
    align="left"))
])
fig_tbl.update_layout(title="Top 15 (DimA, DimB, DimC) by Value", height=600)
fig_tbl.show()
fig_tbl.write_html(str(out_dir / "3d_top15_table.html"), include_plotlyjs="cdn")

print("\nAll done (3D insight visuals). Outputs in:", out_dir)
