# ABAP SQL Reference for ADT Freestyle Queries

ABAP SQL is **different from standard SQL**. The freestyle endpoint (`/sap/bc/adt/datapreview/freestyle`) has specific rules.

---

## Row Limiting

Do NOT use `LIMIT` or `TOP N`. Row count is controlled by `adt_sql`'s `max_rows` parameter (maps to the `rowNumber` HTTP parameter); `UP TO n ROWS` in the query text also works.

---

## Key Syntax Differences from Standard SQL

| Feature | Standard SQL | ABAP SQL |
|---------|-------------|----------|
| Sort order | `ORDER BY col DESC` | `ORDER BY col DESCENDING` |
| Sort order | `ORDER BY col ASC` | `ORDER BY col ASCENDING` |
| Column qualifier | `table.column` | `table~column` (tilde!) |
| Row limit | `LIMIT N` / `TOP N` | `adt_sql`'s `max_rows` parameter (or `UP TO n ROWS`) |
| Pattern escape | `\` | `#` (e.g., `LIKE '%#_%' ESCAPE '#'`) |
| Boolean true | `TRUE` | `'X'` |
| Boolean false | `FALSE` | `' '` or `''` |
| Statement end | `;` | No semicolons |
| INTO clause | Standard | Not needed (endpoint handles it) |

---

## Supported Features with Examples

### Basic SELECT

```sql
SELECT * FROM ZAI_T_CONFIG
SELECT col1, col2, col3 FROM mytable
SELECT DISTINCT col1 FROM mytable
```

### WHERE Clause

```sql
WHERE col = 'value'
WHERE col LIKE '%pattern%'
WHERE col BETWEEN 10 AND 20
WHERE col IN ('A', 'B', 'C')
WHERE col IS NULL
WHERE col IS NOT NULL
```

### ORDER BY (use ASCENDING/DESCENDING, not ASC/DESC)

```sql
ORDER BY col1 DESCENDING
ORDER BY col1 ASCENDING, col2 DESCENDING
```

### Aggregations + GROUP BY

```sql
SELECT carrid, COUNT( * ) AS cnt, SUM( price ) AS total
  FROM sflight GROUP BY carrid HAVING COUNT( * ) > 5
```

### JOINs (use tilde for column qualification)

```sql
SELECT a~col1, b~col2 FROM table1 AS a
  INNER JOIN table2 AS b ON a~id = b~id
```

### CASE Expressions

```sql
SELECT CASE WHEN amount < 100 THEN 'Low' ELSE 'High' END AS category FROM mytable
```

### Subqueries (max 9 nested)

```sql
SELECT * FROM sflight WHERE carrid IN ( SELECT carrid FROM scarr )
```

### UNION (ABAP 7.50+)

```sql
SELECT col1 FROM table1 UNION ALL SELECT col1 FROM table2
```

---

## Reading the result

`adt_sql(query=..., max_rows=...)` returns the rows as JSON. Name the columns you need
instead of `SELECT *` on a wide table -- long text columns are what makes a result
expensive -- and prefer a count or an aggregate when the question is "how many".

```
adt_sql(query="SELECT * FROM ZAI_T_CONFIG", max_rows=10)
adt_sql(query="SELECT MODEL, CREATED_AT FROM ZAI_T_HISTORY WHERE MODEL = 'gpt-5.2-chat'", max_rows=5)
```
