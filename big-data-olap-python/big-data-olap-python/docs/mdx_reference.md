# MDX Query Reference

A quick reference for the MDX patterns used in this project.

---

## What is MDX?

MDX (Multidimensional Expressions) is the query language for OLAP cubes — similar to SQL, but designed for multi-dimensional data. It lets you slice, dice, drill-down, roll-up, and pivot cube data.

---

## Basic MDX Structure

```mdx
SELECT
  { [Measures].[Amount] } ON COLUMNS,
  { [Dim Product].[Category].MEMBERS } ON ROWS
FROM [Adventure Works2019]
```

- `ON COLUMNS` → measures (what to count/sum)
- `ON ROWS` → dimension members (what to group by)
- `FROM` → the cube name

---

## Querying System Metadata (DMVs)

SSAS exposes metadata through special DMV rowsets, which can be queried with `SELECT * FROM`:

| DMV | What it returns |
|---|---|
| `$SYSTEM.MDSCHEMA_CUBES` | All cubes in the catalog |
| `$SYSTEM.MDSCHEMA_MEASURES` | All measures and measure groups |
| `$SYSTEM.MDSCHEMA_DIMENSIONS` | All dimensions |
| `$SYSTEM.MDSCHEMA_HIERARCHIES` | All hierarchies within dimensions |

Example:
```mdx
SELECT * FROM $SYSTEM.MDSCHEMA_MEASURES WHERE CUBE_NAME='Adventure Works2019'
```

---

## Key MDX Functions Used

### `MEMBERS`
Returns all members of a hierarchy:
```mdx
[Dim Product].[Category].MEMBERS
```

### `EXCEPT`
Removes members from a set (used to exclude the default/all member):
```mdx
EXCEPT( [Dim Product].[Category].MEMBERS, { [Dim Product].[Category].DefaultMember } )
```

### `TAIL`
Returns the last N members of a set (used to get the last 12 time periods):
```mdx
TAIL( [Dim Date].[Full Date].MEMBERS, 12 )
```

### `CROSSJOIN`
Combines two sets into all combinations (2D or 3D grid):
```mdx
-- 2D
CROSSJOIN( [ProdSet], [DateSet] )

-- 3D
CROSSJOIN( CROSSJOIN([ProdSet], [DateSet]), [GeoSet] )
```

### `NON EMPTY`
Filters out rows/columns with no data:
```mdx
NON EMPTY CROSSJOIN( [ProdSet], [DateSet] ) ON ROWS
```

---

## 2D Query Pattern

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

---

## 3D Query Pattern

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

## OLAP Operations Explained

| Operation | What it does | How it's done in code |
|---|---|---|
| **Slice** | Fix one dimension, view the rest | Filter DataFrame by one DimC value |
| **Dice** | Filter multiple dimensions | Filter DataFrame on multiple conditions |
| **Roll-up** | Aggregate to a higher level | `groupby(...).sum()` |
| **Drill-down** | Go to finer detail | Use a lower-level hierarchy in MDX |
| **Pivot** | Rotate axes | `pivot_table(index=DimA, columns=DimB)` |
