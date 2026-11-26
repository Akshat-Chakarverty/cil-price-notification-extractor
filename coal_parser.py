"""
coal_parser.py
==============

Extracts the pit-head Run-of-Mine (ROM) price tables from Coal India Limited
(CIL) price-notification PDFs.

Why OCR?
--------
The PDFs we were given are *scans* (one big JPEG per page, made by a Canon
scanner).  They do carry a hidden text layer, but that layer is badly wrong
(e.g. "3   560", "Seclors", whole rows missing), so reading it with
pdfplumber / pdftotext is NOT reliable.  Instead we:

    1. render each page to an image                       (pypdfium2)
    2. find the table grid lines in the image             (numpy)
    3. cut out every cell and OCR it on its own           (tesseract)
    4. validate the numbers with business rules and flag anything suspicious

Reading a single cell at a time (digits only) is far more accurate than OCR-ing
the whole page, because tesseract is easily confused by the table borders.

Public entry point:  parse_notification(pdf_bytes, file_name) -> ParsedNotification
"""

from __future__ import annotations

import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

import cv2
import numpy as np
import pandas as pd
import pytesseract
import pypdfium2 as pdfium
from PIL import Image, ImageOps

# --------------------------------------------------------------------------- #
# Bundled Tesseract (used by the Windows installer)
# --------------------------------------------------------------------------- #
# When the app is packaged with PyInstaller, a copy of Tesseract sits in a folder
# called "tesseract" next to the code, so the user does not have to install anything.
# When running normally (python / streamlit run) this folder does not exist and
# pytesseract simply uses the Tesseract found on PATH.

def _use_bundled_tesseract() -> None:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    folder = os.path.join(base, "tesseract")
    exe = os.path.join(folder, "tesseract.exe")
    if os.path.exists(exe):
        pytesseract.pytesseract.tesseract_cmd = exe
        os.environ["TESSDATA_PREFIX"] = os.path.join(folder, "tessdata")


_use_bundled_tesseract()


# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

N_GRADES = 17            # G1 ... G17 in every CIL non-coking coal table
DPI = 300                # rendering resolution; 300 is a good OCR/speed balance
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], start=1)}

TABLE_I_LABEL = "All subsidiaries incl. NEC, excl. WCL"
TABLE_II_LABEL = "WCL"


# --------------------------------------------------------------------------- #
# Data containers
# --------------------------------------------------------------------------- #

@dataclass
class PriceRow:
    grade: str                           # "G1" ... "G17"
    gcv_lower: Optional[int]             # kcal/kg, "exceeding" bound
    gcv_upper: Optional[int]             # kcal/kg, "not exceeding" bound (None for G1)
    price_power: Optional[int]           # Rs/tonne: Power utilities, Fertilizer, Defence
    price_other: Optional[int]           # Rs/tonne: all other sectors
    needs_review: bool = False
    review_note: str = ""

    @property
    def grade_no(self) -> int:
        return int(self.grade[1:])


@dataclass
class ParsedTable:
    table_no: str                        # "I" or "II"
    applicable_to: str                   # who the table applies to
    page_no: int                         # 1-based page in the PDF
    rows: list[PriceRow] = field(default_factory=list)
    image: Optional[Image.Image] = None  # the page image (shown in the app for visual checking)
    warnings: list[str] = field(default_factory=list)


    def to_dataframe(self) -> pd.DataFrame:
        """Rows as a DataFrame (nullable integer columns, so '*' shows up as an empty cell)."""
        df = pd.DataFrame([{
            "grade": r.grade, "gcv_lower": r.gcv_lower, "gcv_upper": r.gcv_upper,
            "price_power": r.price_power, "price_other": r.price_other,
            "needs_review": r.needs_review, "review_note": r.review_note,
            "applicable_to": self.applicable_to,
        } for r in self.rows])
        for c in ("gcv_lower", "gcv_upper", "price_power", "price_other"):
            df[c] = df[c].astype("Int64")
        return df


@dataclass
class ParsedNotification:
    source_file: str
    notification_no: Optional[str] = None
    notification_date: Optional[date] = None
    effective_date: Optional[date] = None
    corrigendum_no: Optional[str] = None
    cover_letter_ref: Optional[str] = None
    g1_increment_rs_te: Optional[int] = None         # footnote: Rs per 100 kcal/kg above 7000
    rajmahal_surcharge_rs_te: Optional[float] = None  # footnote: extra Rs/t for ECL Rajmahal
    tables: list[ParsedTable] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Step 1 - render pages
# --------------------------------------------------------------------------- #

def render_pages(pdf_bytes: bytes, dpi: int = DPI) -> list[Image.Image]:
    """Convert every PDF page to a PIL image."""
    pdf = pdfium.PdfDocument(pdf_bytes)
    return [page.render(scale=dpi / 72).to_pil() for page in pdf]


# --------------------------------------------------------------------------- #
# Step 2 - find the table grid
# --------------------------------------------------------------------------- #

def _binarize(img: Image.Image) -> np.ndarray:
    """Return a boolean array: True = dark pixel (ink / table line)."""
    gray = np.array(img.convert("L"))
    # Otsu threshold, written out by hand so we don't need OpenCV/skimage.
    hist, _ = np.histogram(gray, bins=256, range=(0, 256))
    total = gray.size
    sum_all = np.dot(np.arange(256), hist)
    w_b = 0.0
    sum_b = 0.0
    best_var, thr = 0.0, 128
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var:
            best_var, thr = var, t
    return gray < min(thr, 200)


def _estimate_skew(dark: np.ndarray) -> float:
    """Estimate page rotation (degrees) by finding the angle where the rows of
    ink line up best.  Scans are rarely perfectly straight."""
    small = Image.fromarray((dark * 255).astype("uint8"))
    small = small.resize((small.width // 4, small.height // 4))
    best_score, best_angle = -1.0, 0.0
    for angle in np.arange(-2.0, 2.01, 0.1):
        rot = np.array(small.rotate(angle, resample=Image.BILINEAR, fillcolor=0)) > 127
        score = float((rot.sum(axis=1).astype(float) ** 2).sum())
        if score > best_score:
            best_score, best_angle = score, float(angle)
    return best_angle


def _whiten_black_bands(img: Image.Image) -> Image.Image:
    """Some scans contain a solid black strip (page edge / scanner lid).
    It confuses both skew estimation and line detection, so paint it white."""
    arr = np.array(img.convert("RGB"))
    gray = arr.mean(axis=2)
    arr[(gray < 60).mean(axis=1) > 0.9, :, :] = 255
    return Image.fromarray(arr)


def deskew(img: Image.Image) -> Image.Image:
    img = _whiten_black_bands(img)
    angle = _estimate_skew(_binarize(img))
    if abs(angle) < 0.05:
        return img
    return img.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255))


def _merge_close(runs: list[tuple[int, int]], gap: int = 8) -> list[tuple[int, int]]:
    """A scanned line is often broken into pieces; join pieces that are < `gap` px apart."""
    merged: list[tuple[int, int]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def _last_even_block(centers: list[int], need: int) -> Optional[list[int]]:
    """From a list of line positions, return the last `need` positions that are
    evenly spaced (the 17 data rows all have the same height; headers do not)."""
    best: Optional[list[int]] = None
    block = [centers[0]] if centers else []
    for c in centers[1:]:
        if len(block) >= 2:
            ref = float(np.median(np.diff(block)))
        else:
            ref = None
        step = c - block[-1]
        if ref is None or abs(step - ref) <= 0.2 * ref:
            if len(block) == 1 and step < 30:      # too close together -> not a data row
                block = [c]
            else:
                block.append(c)
        else:
            block = [block[-1], c] if step >= 30 else [c]
        if len(block) >= need:
            best = block[-need:]
    return best


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Start/end (inclusive) of each run of True values in a 1-D boolean array."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    splits = np.flatnonzero(np.diff(idx) > 1)
    starts = np.r_[idx[0], idx[splits + 1]]
    ends = np.r_[idx[splits], idx[-1]]
    return list(zip(starts.tolist(), ends.tolist()))


@dataclass
class Grid:
    row_bounds: list[tuple[int, int]]   # (y_top, y_bottom) of each of the 17 data rows
    col_bounds: list[tuple[int, int]]   # (x_left, x_right) of Grade | GCV | Power | Other


def _line_mask(img: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Return (horizontal_lines, vertical_lines) as 0/255 images.

    Idea: threshold the page to black-and-white, then use a *morphological
    opening* with a long thin kernel.  Opening keeps only shapes that are at
    least as long as the kernel, so text disappears and table borders remain.
    """
    gray = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    h, w = gray.shape

    # Some scans have a solid black band (scanner lid / page edge).  Whiten it,
    # otherwise its border would look like a giant table line.
    black_rows = (gray < 60).mean(axis=1) > 0.9
    gray[black_rows, :] = 255

    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                               cv2.THRESH_BINARY_INV, 31, 15)
    # bridge tiny gaps in scanned lines before looking for long straight runs
    horiz = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 1)))
    horiz = cv2.morphologyEx(horiz, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (w // 8, 1)))
    vert = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 15)))
    vert = cv2.morphologyEx(vert, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 12)))
    return horiz, vert


def find_grid(img: Image.Image) -> Optional[Grid]:
    """Locate the 17 data rows and 4 columns of a CIL price table.
    Returns None if the page does not contain such a table."""
    horiz, vert = _line_mask(img)
    h, w = horiz.shape

    # Horizontal lines = image rows where a long line covers a large share of the width.
    row_frac = (horiz > 0).sum(axis=1) / w
    lines = [(a, b) for a, b in _merge_close(_runs(row_frac > 0.35)) if (b - a) < 25]
    if len(lines) < N_GRADES + 1:
        return None
    # The data block is bounded by 18 evenly spaced horizontal lines (17 rows need 18 lines).
    centers = _last_even_block([(a + b) // 2 for a, b in lines], N_GRADES + 1)
    if centers is None:
        return None   # no block of 17 equal-height rows -> this is not our table
    y0, y1 = centers[0], centers[-1]

    # Vertical lines = columns that are dark over most of the data block's height.
    col_frac = (vert[y0:y1, :] > 0).sum(axis=0) / (y1 - y0)
    # Ignore anything outside the table's own horizontal extent (e.g. the scanner's page-edge shadow).
    xs = np.flatnonzero((horiz[y0 - 3:y1 + 4, :] > 0).any(axis=0))
    x_min, x_max = (int(xs.min()), int(xs.max())) if xs.size else (0, w)
    vlines = [(a + b) // 2 for a, b in _merge_close(_runs(col_frac > 0.5))
              if (b - a) < 25 and x_min - 15 <= (a + b) // 2 <= x_max + 15]
    if len(vlines) != 5:      # left border, 3 inner separators, right border
        return None

    margin = 8   # stay clear of the line itself when cropping
    row_bounds = [(centers[i] + margin, centers[i + 1] - margin) for i in range(N_GRADES)]
    col_bounds = [(vlines[i] + margin, vlines[i + 1] - margin) for i in range(4)]
    return Grid(row_bounds, col_bounds)


# --------------------------------------------------------------------------- #
# Step 3 - OCR the cells
# --------------------------------------------------------------------------- #
# Speed trick: instead of calling tesseract once per cell (~0.13 s each), we
# paste all cells of one column under each other into ONE tall image and OCR
# that in a single call - every text line then corresponds to one grade.
# If tesseract returns an unexpected number of lines we fall back to cell-by-cell.

DIGITS_ONLY = "-c tessedit_char_whitelist=0123456789*"


def _prep_cell(img: Image.Image, box: tuple[int, int, int, int], scale: int,
               binarize: bool = False) -> Image.Image:
    """Crop one cell, enlarge it, optionally make it pure black/white (Otsu),
    and pad with white so tesseract has some breathing room."""
    cell = img.crop(box).convert("L")
    cell = cell.resize((cell.width * scale, cell.height * scale), Image.LANCZOS)
    if binarize:
        _, bw = cv2.threshold(np.array(cell), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        cell = Image.fromarray(bw)
    return ImageOps.expand(cell, border=(30, 25), fill=255)


def _ocr_column(img: Image.Image, grid: Grid, col: int, first_row: int, scale: int,
                binarize: bool, digits: bool) -> list[str]:
    """OCR rows `first_row..16` of column `col`; returns one string per row."""
    x0, x1 = grid.col_bounds[col]
    boxes = [(x0, y0, x1, y1) for (y0, y1) in grid.row_bounds[first_row:]]
    cfg_extra = DIGITS_ONLY if digits else ""

    # --- fast path: all cells stacked into a single image, one OCR call ---
    cells = [_prep_cell(img, b, scale, binarize) for b in boxes]
    canvas = Image.new("L", (max(c.width for c in cells), sum(c.height for c in cells)), 255)
    y = 0
    for c in cells:
        canvas.paste(c, (0, y))
        y += c.height
    text = pytesseract.image_to_string(canvas, config=f"--psm 6 {cfg_extra}")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) == len(boxes):
        return lines

    # --- slow path: one OCR call per cell ---
    return [pytesseract.image_to_string(c, config=f"--psm 7 {cfg_extra}").strip() for c in cells]


def _to_price(text: str) -> Optional[int]:
    """'3560' -> 3560 ; '*' / '' -> None."""
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


def _ocr_single_cell(img: Image.Image, grid: Grid, col: int, row: int, scale: int,
                     binarize: bool) -> Optional[int]:
    """OCR ONE cell on its own (slower than the stacked-column read, but more reliable)."""
    x0, x1 = grid.col_bounds[col]
    y0, y1 = grid.row_bounds[row]
    cell = _prep_cell(img, (x0, y0, x1, y1), scale, binarize)
    return _to_price(pytesseract.image_to_string(cell, config=f"--psm 7 {DIGITS_ONLY}"))


# Extra reads used to settle a disagreement: (scale, binarize).  Black-and-white
# versions were the most reliable in testing.  Note: do NOT use tesseract --psm 13
# here, it returns rubbish on these cells.
TIE_BREAK_READS = [(2, False), (2, True), (3, True), (4, True)]


def _read_price_column(img: Image.Image, grid: Grid, col: int) -> list[tuple[Optional[int], str]]:
    """Read the prices of G2..G17.

    1. Read the whole column twice, with different image preparation (fast).
    2. Where the two reads agree, accept the value.
    3. Where they disagree, re-read just that cell several more ways and take a
       clear majority vote (at least 4 of the 6 reads agree).  If there is no
       clear winner the cell is flagged for the user to check.
    Returns [(value, note), ...] for G2..G17; note is empty when we are confident."""
    read_a = [_to_price(t) for t in _ocr_column(img, grid, col, 1, scale=2, binarize=False, digits=True)]
    read_b = [_to_price(t) for t in _ocr_column(img, grid, col, 1, scale=3, binarize=True, digits=True)]
    out = []
    for i, (a, b) in enumerate(zip(read_a, read_b)):
        if a == b:
            out.append((a, ""))
            continue
        row = i + 1                                  # index of G(i+2) in grid.row_bounds
        votes = [a, b] + [_ocr_single_cell(img, grid, col, row, sc, bw) for sc, bw in TIE_BREAK_READS]
        counts = Counter(v for v in votes if v is not None)
        if counts:
            value, n = counts.most_common(1)[0]
            if n >= 4:
                out.append((value, ""))              # clear majority -> confident
                continue
        best = counts.most_common(1)[0][0] if counts else a
        out.append((best, f"OCR reads disagree, no clear majority: {dict(counts)}"))
    return out


def _parse_gcv(text: str, grade_no: int) -> tuple[Optional[int], Optional[int], str]:
    """'Exceeding 6700 and not exceeding 7000' -> (6700, 7000).
    G1 only has one number ('Exceeding 7000') -> (7000, None)."""
    nums = [int(n) for n in re.findall(r"\d{4}", text)]
    if grade_no == 1:
        return (nums[0] if nums else None), None, ("" if nums else "GCV unreadable")
    if len(nums) >= 2:
        lo, hi = sorted(nums[:2])
        return lo, hi, ""
    return None, None, "GCV unreadable"


def read_table(img: Image.Image, grid: Grid, table_no: str, applicable_to: str,
               page_no: int) -> ParsedTable:
    """OCR every cell of one table and run the validation rules."""
    table = ParsedTable(table_no=table_no, applicable_to=applicable_to, page_no=page_no, image=img)

    gcv_texts = _ocr_column(img, grid, 1, 0, scale=2, binarize=False, digits=False)
    power = _read_price_column(img, grid, 2)
    other = _read_price_column(img, grid, 3)

    for i in range(1, N_GRADES + 1):
        lo, hi, gcv_note = _parse_gcv(gcv_texts[i - 1], i)
        if i == 1:     # G1 has '*' instead of a price (see footnote of the notification)
            pw, ot, notes = None, None, [gcv_note] if gcv_note else []
        else:
            (pw, pw_note), (ot, ot_note) = power[i - 2], other[i - 2]
            notes = [n for n in (f"power: {pw_note}" if pw_note else "",
                                 f"other: {ot_note}" if ot_note else "", gcv_note) if n]
        table.rows.append(PriceRow(f"G{i}", lo, hi, pw, ot, bool(notes), "; ".join(notes)))

    _repair_gcv_chain(table)
    _validate(table)
    return table


# --------------------------------------------------------------------------- #
# Step 4 - validation rules
# --------------------------------------------------------------------------- #

def _flag(row: PriceRow, msg: str) -> None:
    row.needs_review = True
    row.review_note = f"{row.review_note}; {msg}" if row.review_note else msg


def _repair_gcv_chain(table: ParsedTable) -> None:
    """GCV bands are contiguous: the 'not exceeding' bound of grade k+1 must equal
    the 'exceeding' bound of grade k.  Each boundary is therefore read twice
    (once in each neighbouring row).  Where the two reads disagree we flag it."""
    rows = table.rows
    for a, b in zip(rows, rows[1:]):
        if a.gcv_lower != b.gcv_upper:
            _flag(a, f"GCV boundary mismatch with {b.grade} ({a.gcv_lower} vs {b.gcv_upper})")
            _flag(b, f"GCV boundary mismatch with {a.grade} ({a.gcv_lower} vs {b.gcv_upper})")
    # G2's upper bound must be G1's lower bound (7000)
    if rows[0].gcv_lower is not None and rows[1].gcv_upper != rows[0].gcv_lower:
        _flag(rows[1], "G2 upper bound does not match G1 lower bound")


def _validate(table: ParsedTable) -> None:
    """Business rules that real CIL price tables always satisfy.
    A violation does not stop the extraction - the row is just flagged, and the
    app lets the user correct it before saving."""
    rows = table.rows

    # G1 price is '*' (rule in footnote), all others must be numbers
    for r in rows[1:]:
        for col, val in (("power", r.price_power), ("other", r.price_other)):
            if val is None:
                _flag(r, f"{col} price missing")
            elif not (100 <= val <= 20000):
                _flag(r, f"{col} price {val} outside plausible range")

    # Higher grade (lower number) = higher GCV = higher-or-equal price
    for col in ("price_power", "price_other"):
        for a, b in zip(rows[1:], rows[2:]):
            va, vb = getattr(a, col), getattr(b, col)
            if va is not None and vb is not None and vb > va:
                _flag(a, f"{col}: {a.grade}={va} is lower than {b.grade}={vb}")
                _flag(b, f"{col}: {a.grade}={va} is lower than {b.grade}={vb}")

    # Power/fertilizer/defence price is never above the 'other sectors' price
    for r in rows[1:]:
        if r.price_power is not None and r.price_other is not None and r.price_power > r.price_other:
            _flag(r, "power price is higher than other-sector price")


def check_dataframe(df: pd.DataFrame) -> list[str]:
    """Re-run the validation rules on a table as edited by the user (used live in the app).
    Returns a list of human-readable problems; an empty list means all rules pass."""
    def val(x):
        return None if pd.isna(x) else int(x)

    table = ParsedTable(table_no="?", applicable_to="?", page_no=0)
    for r in df.itertuples(index=False):
        table.rows.append(PriceRow(r.grade, val(r.gcv_lower), val(r.gcv_upper),
                                   val(r.price_power), val(r.price_other)))
    if len(table.rows) != N_GRADES:
        return [f"expected {N_GRADES} rows, found {len(table.rows)}"]
    _repair_gcv_chain(table)
    _validate(table)
    problems = []
    for row in table.rows:
        if row.needs_review:
            problems.append(f"{row.grade}: {row.review_note}")
    return problems


# --------------------------------------------------------------------------- #
# Metadata (notification number, dates, footnotes)
# --------------------------------------------------------------------------- #

def _ocr_page_text(img: Image.Image) -> str:
    return pytesseract.image_to_string(img, config="--psm 6")


def parse_date(text: str) -> Optional[date]:
    """Understands '27.11.2020', '31.05.2023', '1st December 2020', '30th May, 2023'."""
    text = text.replace('"', " ").replace("'", " ")
    m = re.search(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})", text)
    if m:
        d, mth, y = map(int, m.groups())
        try:
            return date(y, mth, d)
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s*,?\s*([A-Za-z]+)\s*,?\s*(\d{4})", text)
    if m and m.group(2).lower() in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return None


def extract_metadata(page_texts: list[str], result: ParsedNotification) -> None:
    """Fill notification number / dates / footnote amounts from the OCR'd page text."""
    full = "\n".join(page_texts)

    # "PRICE NOTIFICATION NO. CIL /M&S /Pricing/ 100 dated 30.05.2023"  (also ': 194 dated 27.11.2020')
    m = re.search(r"NOTIFICATION\s+NO\.?\s*CIL\s*/\s*M\s*&\s*S[^\w/]{0,3}\s*/\s*Pricing\s*[:/]?\s*(\d+)\s+dated\s+"
                  r"(\d{1,2}\s*\.\s*\d{1,2}\s*\.\s*\d{4})", full, re.I)
    if m:
        result.notification_no = m.group(1)
        result.notification_date = parse_date(m.group(2))
    else:   # looser fallback: "Price Notification no. CIL / M & S / Pricing /100 dated 30th May, 2023"
        m = re.search(r"Notification\s+no\.?\s*CIL\s*/\s*M\s*&\s*S[^\w/]{0,3}\s*/\s*Pricing\s*[:/]?\s*(\d+)\s+dated\s+([^\n]{5,30})",
                      full, re.I)
        if m:
            result.notification_no = m.group(1)
            result.notification_date = parse_date(m.group(2))

    m = re.search(r"corrigendum\s+no\.?\s*(?:NO\.?\s*)?CIL\s*/\s*M\s*&\s*S[^\w/]{0,3}\s*/\s*Pricing\s*[:/]?\s*(\d+)", full, re.I)
    if m:
        result.corrigendum_no = m.group(1)

    m = re.search(r"Ref\s*[:;]?\s*CIL\s*/\s*M\s*&\s*S[^\w/]{0,3}\s*/\s*Pricing\s*[:/]?\s*(\d+)", full, re.I)
    if m:
        result.cover_letter_ref = m.group(1)

    # "effective from 00:00 Hour of 31.05.2023"  /  "with effect from 00:00 Hours of 1st December 2020"
    m = re.search(r"effect(?:ive)?\s+from\s+00\s*:\s*00\s+Hours?\s+of\s+([^\n]{5,40})", full, re.I)
    if m:
        result.effective_date = parse_date(m.group(1))

    m = re.search(r"increased\s+by\s+Rs\.?\s*(\d+)", full, re.I)
    if m:
        result.g1_increment_rs_te = int(m.group(1))

    m = re.search(r"additional\s+amount\s+of\s+Rs\.?\s*([\d,]+(?:\.\d+)?)", full, re.I)
    if m:
        result.rajmahal_surcharge_rs_te = float(m.group(1).replace(",", ""))


def _table_identity(page_text: str, ordinal: int) -> tuple[str, str]:
    """Decide whether a table page is Table I or Table II.
    Table I heading says '... excluding WCL', Table II says '... applicable for WCL'."""
    if re.search(r"excluding\s+W\s*C\s*L", page_text, re.I):
        return "I", TABLE_I_LABEL
    if re.search(r"applicable\s+for\s+W\s*C\s*L", page_text, re.I):
        return "II", TABLE_II_LABEL
    # fall back to the order in which the tables appear
    return ("I", TABLE_I_LABEL) if ordinal == 0 else ("II", TABLE_II_LABEL)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def parse_notification(pdf_bytes: bytes, file_name: str = "upload.pdf") -> ParsedNotification:
    result = ParsedNotification(source_file=file_name)
    pages = render_pages(pdf_bytes)

    page_texts, table_pages = [], []
    for page_no, img in enumerate(pages, start=1):
        img = deskew(img)
        page_texts.append(_ocr_page_text(img))
        grid = find_grid(img)
        if grid is not None:
            table_pages.append((page_no, img, grid, page_texts[-1]))

    extract_metadata(page_texts, result)

    if not table_pages:
        result.warnings.append("No price table found in this PDF.")
    for ordinal, (page_no, img, grid, text) in enumerate(table_pages):
        table_no, label = _table_identity(text, ordinal)
        result.tables.append(read_table(img, grid, table_no, label, page_no))

    for field_name in ("notification_no", "notification_date", "effective_date"):
        if getattr(result, field_name) is None:
            result.warnings.append(f"Could not read {field_name.replace('_', ' ')} - please fill it in.")
    return result
