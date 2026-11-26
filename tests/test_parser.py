"""
Accuracy tests: every extracted number is compared with the values typed in
by hand in tests/expected.py.   Run with:   pytest -v
(The first run takes about a minute because OCR is slow; results are cached.)
"""
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from coal_parser import parse_notification          # noqa: E402
from expected import EXPECTED, GCV_EDGES            # noqa: E402

_cache = {}


def parsed(name):
    if name not in _cache:
        _cache[name] = parse_notification((ROOT / "sample_pdfs" / name).read_bytes(), name)
    return _cache[name]


@pytest.mark.parametrize("name", list(EXPECTED))
def test_metadata(name):
    p, want = parsed(name), EXPECTED[name]["meta"]
    for key, value in want.items():
        got = getattr(p, key)
        if isinstance(got, date):
            got = got.isoformat()
        assert got == value, f"{key}: {got!r} != {value!r}"


@pytest.mark.parametrize("name", list(EXPECTED))
@pytest.mark.parametrize("table_no", ["I", "II"])
def test_prices(name, table_no):
    p = parsed(name)
    table = next(t for t in p.tables if t.table_no == table_no)
    assert len(table.rows) == 17
    for row in table.rows[1:]:
        want_power, want_other = EXPECTED[name][table_no][row.grade]
        assert (row.price_power, row.price_other) == (want_power, want_other), row.grade


@pytest.mark.parametrize("name", list(EXPECTED))
@pytest.mark.parametrize("table_no", ["I", "II"])
def test_gcv_bands_and_g1(name, table_no):
    table = next(t for t in parsed(name).tables if t.table_no == table_no)
    g1 = table.rows[0]
    assert (g1.gcv_lower, g1.gcv_upper, g1.price_power, g1.price_other) == (7000, None, None, None)
    for i, row in enumerate(table.rows[1:], start=1):
        assert (row.gcv_lower, row.gcv_upper) == (GCV_EDGES[i], GCV_EDGES[i - 1]), row.grade


@pytest.mark.parametrize("name", list(EXPECTED))
def test_clean_extraction_is_not_flagged(name):
    """With correct data no row should be flagged for manual review."""
    for table in parsed(name).tables:
        flagged = [(r.grade, r.review_note) for r in table.rows if r.needs_review]
        assert not flagged, flagged


def test_table_labels():
    for name in EXPECTED:
        labels = {t.table_no: t.applicable_to for t in parsed(name).tables}
        assert set(labels) == {"I", "II"}
        assert "WCL" == labels["II"]
