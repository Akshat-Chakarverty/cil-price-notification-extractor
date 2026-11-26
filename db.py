"""
db.py
=====

Everything that touches DuckDB lives here, so app.py stays about the UI.

Tables
------
notifications  one row per uploaded price notification (number, dates, footnote amounts)
prices         one row per (notification, table, grade)  -> the actual price data

Views (created automatically)
-----------------------------
prices_flat    prices JOIN notifications  - convenient "one big table", used for exports
prices_long    same data in tidy/long format: one row per (grade, sector) with a single
               price column - the shape you usually want for index calculations
"""

from __future__ import annotations

import io
import math
import os
from typing import Optional

import duckdb
import pandas as pd

def _default_db_path() -> str:
    """Per-user data folder: %LOCALAPPDATA%\\CILExtractor on Windows.
    (An installed program under 'Program Files' is not allowed to write next to itself.)"""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "CILExtractor", "coal_prices.duckdb")


DEFAULT_DB_PATH = _default_db_path()

SECTOR_POWER = "Power utilities (incl. IPPs), Fertilizer & Defence"
SECTOR_OTHER = "Sectors other than power utilities, fertilizer & defence"

SCHEMA_SQL = """
CREATE SEQUENCE IF NOT EXISTS notification_id_seq START 1;

CREATE TABLE IF NOT EXISTS notifications (
    notification_id           INTEGER PRIMARY KEY DEFAULT nextval('notification_id_seq'),
    source_file               VARCHAR,
    notification_no           VARCHAR,
    notification_date         DATE,
    effective_date            DATE,
    corrigendum_no            VARCHAR,
    cover_letter_ref          VARCHAR,
    g1_increment_rs_te        INTEGER,   -- footnote: Rs/t added per 100 kcal/kg (or part) above 7000
    rajmahal_surcharge_rs_te  DOUBLE,    -- footnote: extra Rs/t for ECL Rajmahal coal
    loaded_at                 TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS prices (
    notification_id           INTEGER,
    table_no                  VARCHAR,   -- 'I' or 'II'
    applicable_to             VARCHAR,
    grade                     VARCHAR,   -- 'G1' ... 'G17'
    grade_no                  INTEGER,
    gcv_lower                 INTEGER,   -- kcal/kg, "exceeding"
    gcv_upper                 INTEGER,   -- kcal/kg, "not exceeding" (NULL for G1)
    price_power_fert_defence  INTEGER,   -- Rs/tonne (NULL for G1: see footnote rule)
    price_other_sectors       INTEGER,   -- Rs/tonne (NULL for G1)
    PRIMARY KEY (notification_id, table_no, grade)
);

CREATE OR REPLACE VIEW prices_flat AS
SELECT n.notification_no, n.notification_date, n.effective_date, n.source_file,
       p.table_no, p.applicable_to, p.grade, p.grade_no, p.gcv_lower, p.gcv_upper,
       p.price_power_fert_defence, p.price_other_sectors,
       n.g1_increment_rs_te, n.rajmahal_surcharge_rs_te
FROM prices p JOIN notifications n USING (notification_id)
ORDER BY n.effective_date, p.table_no, p.grade_no;

CREATE OR REPLACE VIEW prices_long AS
SELECT notification_no, notification_date, effective_date, table_no, applicable_to,
       grade, grade_no, gcv_lower, gcv_upper,
       '%(power)s' AS sector,  price_power_fert_defence AS price_rs_per_tonne
FROM prices_flat
UNION ALL
SELECT notification_no, notification_date, effective_date, table_no, applicable_to,
       grade, grade_no, gcv_lower, gcv_upper,
       '%(other)s' AS sector,  price_other_sectors AS price_rs_per_tonne
FROM prices_flat
ORDER BY effective_date, table_no, grade_no, sector;
""" % {"power": SECTOR_POWER, "other": SECTOR_OTHER}


def connect(path: str = DEFAULT_DB_PATH) -> duckdb.DuckDBPyConnection:
    """Open (and if necessary create) the database file and make sure the schema exists."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = duckdb.connect(path)
    con.execute(SCHEMA_SQL)
    return con


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #

def _none_if_nan(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if v is pd.NA or v is pd.NaT:
        return None
    return v


def save_notification(con: duckdb.DuckDBPyConnection, meta: dict,
                      tables: dict[str, pd.DataFrame]) -> int:
    """Store one notification.  If the same notification (same number + effective
    date) is already in the database it is REPLACED, so uploading a file twice
    never creates duplicates.

    meta    : dict with source_file, notification_no, notification_date, effective_date,
              corrigendum_no, cover_letter_ref, g1_increment_rs_te, rajmahal_surcharge_rs_te
    tables  : {"I": DataFrame, "II": DataFrame}; each needs the columns
              grade, gcv_lower, gcv_upper, price_power, price_other, applicable_to
    Returns the notification_id.
    """
    con.execute("BEGIN TRANSACTION")
    try:
        existing = con.execute(
            "SELECT notification_id FROM notifications "
            "WHERE notification_no IS NOT DISTINCT FROM ? AND effective_date IS NOT DISTINCT FROM ?",
            [meta.get("notification_no"), meta.get("effective_date")]).fetchall()
        for (old_id,) in existing:
            con.execute("DELETE FROM prices WHERE notification_id = ?", [old_id])
            con.execute("DELETE FROM notifications WHERE notification_id = ?", [old_id])

        new_id = con.execute(
            """INSERT INTO notifications
               (source_file, notification_no, notification_date, effective_date, corrigendum_no,
                cover_letter_ref, g1_increment_rs_te, rajmahal_surcharge_rs_te)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING notification_id""",
            [meta.get("source_file"), meta.get("notification_no"), meta.get("notification_date"),
             meta.get("effective_date"), meta.get("corrigendum_no"), meta.get("cover_letter_ref"),
             meta.get("g1_increment_rs_te"), meta.get("rajmahal_surcharge_rs_te")]).fetchone()[0]

        for table_no, df in tables.items():
            for r in df.itertuples(index=False):
                grade = str(r.grade)
                con.execute(
                    "INSERT INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [new_id, table_no, r.applicable_to, grade, int(grade[1:]),
                     _int(r.gcv_lower), _int(r.gcv_upper),
                     _int(r.price_power), _int(r.price_other)])
        con.execute("COMMIT")
        return new_id
    except Exception:
        con.execute("ROLLBACK")
        raise


def _int(v) -> Optional[int]:
    v = _none_if_nan(v)
    return None if v is None else int(v)


def clear_database(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("DELETE FROM prices")
    con.execute("DELETE FROM notifications")


# --------------------------------------------------------------------------- #
# Reading / exporting
# --------------------------------------------------------------------------- #

DATASETS = {
    "Prices (one row per grade, both sectors side by side)": "prices_flat",
    "Prices (long format: one row per grade and sector)": "prices_long",
    "Notifications (metadata only)": "notifications",
}


def read_dataset(con: duckdb.DuckDBPyConnection, view: str) -> pd.DataFrame:
    if view not in DATASETS.values():
        raise ValueError(f"unknown dataset {view!r}")
    return con.execute(f"SELECT * FROM {view}").fetchdf()


def _date_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    out = df.copy()
    for c in _date_columns(out):
        out[c] = out[c].dt.strftime("%Y-%m-%d")
    return out.to_csv(index=False).encode("utf-8")


def to_json_bytes(df: pd.DataFrame) -> bytes:
    out = df.copy()
    for c in _date_columns(out):
        out[c] = out[c].dt.strftime("%Y-%m-%d")
    out = out.astype(object).where(out.notna(), None)      # NaN -> null
    return out.to_json(orient="records", indent=2, force_ascii=False).encode("utf-8")


def to_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    """One worksheet per DataFrame."""
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", datetime_format="yyyy-mm-dd") as xl:
        for name, df in sheets.items():
            out = df.copy()
            for c in _date_columns(out):
                out[c] = out[c].dt.date
            out.to_excel(xl, sheet_name=name[:31], index=False)
            ws = xl.sheets[name[:31]]
            ws.freeze_panes = "A2"
            for col_cells in ws.columns:                         # simple auto column width
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col_cells)
                ws.column_dimensions[col_cells[0].column_letter].width = min(width + 2, 55)
    return buf.getvalue()


def run_select(con: duckdb.DuckDBPyConnection, sql: str) -> pd.DataFrame:
    """Run a user-typed query.  Only SELECT / WITH statements are allowed."""
    first = sql.strip().rstrip(";").split(None, 1)[0].lower() if sql.strip() else ""
    if first not in ("select", "with", "from", "describe", "show"):
        raise ValueError("Only read-only queries (SELECT / WITH / DESCRIBE) are allowed here.")
    if ";" in sql.strip().rstrip(";"):
        raise ValueError("Please run one statement at a time.")
    return con.execute(sql).fetchdf()


# --------------------------------------------------------------------------- #
# Price look-up (how an index calculation would use the data)
# --------------------------------------------------------------------------- #

def price_for_gcv(con: duckdb.DuckDBPyConnection, notification_id: int, table_no: str,
                  sector: str, gcv: float, rajmahal: bool = False) -> Optional[float]:
    """Pit-head ROM price (Rs/tonne) for a coal of the given GCV (kcal/kg).

    Bands are 'exceeding lower and not exceeding upper', so 6700 belongs to G3
    and 6700.5 belongs to G2.  Above 7000 (grade G1) the footnote applies:
    G2 price + increment for every 100 kcal/kg (or part thereof) above 7000.
    `sector` is 'power' or 'other'.  Returns None when the GCV is below the
    lowest band (2200).
    """
    col = {"power": "price_power_fert_defence", "other": "price_other_sectors"}[sector]
    inc, raj = con.execute(
        "SELECT g1_increment_rs_te, rajmahal_surcharge_rs_te FROM notifications "
        "WHERE notification_id = ?", [notification_id]).fetchone()

    if gcv > 7000:
        g2 = con.execute(f"SELECT {col} FROM prices WHERE notification_id=? AND table_no=? AND grade='G2'",
                         [notification_id, table_no]).fetchone()
        if g2 is None or g2[0] is None or inc is None:
            return None
        price = g2[0] + inc * math.ceil((gcv - 7000) / 100)
    else:
        row = con.execute(
            f"SELECT {col} FROM prices WHERE notification_id=? AND table_no=? "
            "AND gcv_lower < ? AND gcv_upper >= ?", [notification_id, table_no, gcv, gcv]).fetchone()
        if row is None or row[0] is None:
            return None
        price = row[0]
    if rajmahal and table_no == "I" and raj:
        price += raj
    return price
