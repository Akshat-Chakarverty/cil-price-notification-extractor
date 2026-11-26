"""Fast tests (no OCR) for the validation rules, date parsing and the price look-up rule."""
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db                                              # noqa: E402
from coal_parser import check_dataframe, parse_date    # noqa: E402

EDGES = [7000, 6700, 6400, 6100, 5800, 5500, 5200, 4900, 4600,
         4300, 4000, 3700, 3400, 3100, 2800, 2500, 2200]
POWER = [None, 3560, 3410, 3250, 2970, 2510, 2090, 1590, 1240, 1120, 965, 896, 827, 758, 600, 514, 457]
OTHER = [None, 3560, 3410, 3250, 2970, 2730, 2510, 1908, 1488, 1344, 1155, 1073, 990, 907, 718, 614, 546]


def good_table():
    df = pd.DataFrame({
        "grade": [f"G{i}" for i in range(1, 18)],
        "gcv_lower": EDGES,
        "gcv_upper": [None] + EDGES[:-1],
        "price_power": POWER, "price_other": OTHER,
        "applicable_to": "test",
    })
    for c in ("gcv_lower", "gcv_upper", "price_power", "price_other"):
        df[c] = df[c].astype("Int64")
    return df


def test_clean_table_passes():
    assert check_dataframe(good_table()) == []


def test_price_out_of_order_is_flagged():
    df = good_table()
    df.loc[df.grade == "G8", "price_other"] = 2900
    assert any("G8" in p for p in check_dataframe(df))


def test_power_above_other_is_flagged():
    df = good_table()
    df.loc[df.grade == "G10", "price_power"] = 1400
    assert any("G10" in p for p in check_dataframe(df))


def test_missing_price_is_flagged():
    df = good_table()
    df.loc[df.grade == "G12", "price_other"] = pd.NA
    assert any("missing" in p for p in check_dataframe(df))


def test_broken_gcv_chain_is_flagged():
    df = good_table()
    df.loc[df.grade == "G5", "gcv_lower"] = 5700
    assert any("GCV boundary" in p for p in check_dataframe(df))


def test_parse_date_formats():
    assert parse_date("27.11.2020") == date(2020, 11, 27)
    assert parse_date("1st December 2020") == date(2020, 12, 1)
    assert parse_date('30" May , 2023') == date(2023, 5, 30)
    assert parse_date("garbage") is None


def test_price_lookup_rules(tmp_path):
    con = db.connect(str(tmp_path / "t.duckdb"))
    meta = dict(source_file="x.pdf", notification_no="1", notification_date=date(2023, 1, 1),
                effective_date=date(2023, 1, 2), corrigendum_no=None, cover_letter_ref=None,
                g1_increment_rs_te=100, rajmahal_surcharge_rs_te=450.0)
    nid = db.save_notification(con, meta, {"I": good_table()})
    f = lambda gcv, **kw: db.price_for_gcv(con, nid, "I", "power", gcv, **kw)   # noqa: E731
    assert f(7000) == 3560            # 7000 is "not exceeding 7000" -> G2
    assert f(6700) == 3410            # boundary belongs to the lower grade (G3)
    assert f(6700.5) == 3560
    assert f(7001) == 3660            # G1: +100 for "every 100 kcal/kg or part thereof"
    assert f(7100) == 3660
    assert f(7101) == 3760
    assert f(5000) == 1590
    assert f(5000, rajmahal=True) == 1590 + 450
    assert f(2200) is None and f(1000) is None
