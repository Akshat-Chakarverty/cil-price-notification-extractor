"""
app.py - Streamlit front-end for the CIL price-notification extractor.

Run with:   streamlit run app.py

Workflow
--------
1. Upload one or more CIL price-notification PDFs
2. The tables are read with OCR; check them against the scanned page, fix anything flagged
3. Save to DuckDB
4. Browse / query the data and download it as CSV, JSON or Excel
"""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

import coal_parser as cp
import db

st.set_page_config(page_title="CIL Price Notification Extractor", page_icon="⛏️", layout="wide")


# --------------------------------------------------------------------------- #
# Cached helpers
# --------------------------------------------------------------------------- #

@st.cache_data(show_spinner=False)
def cached_parse(pdf_bytes: bytes, file_name: str) -> cp.ParsedNotification:
    """OCR is slow (~20-30 s per PDF), so remember the result for identical uploads."""
    return cp.parse_notification(pdf_bytes, file_name)


@st.cache_resource
def get_connection(path: str):
    return db.connect(path)


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #

with st.sidebar:
    st.header("⛏️ CIL price extractor")
    db_path = st.text_input("DuckDB file", value=db.DEFAULT_DB_PATH,
                            help="Created automatically if it does not exist.")
    con = get_connection(db_path)
    n_notif = con.execute("SELECT count(*) FROM notifications").fetchone()[0]
    n_rows = con.execute("SELECT count(*) FROM prices").fetchone()[0]
    st.metric("Notifications stored", n_notif)
    st.metric("Price rows stored", n_rows)

    st.divider()
    st.caption(
        "**How it works**  \n"
        "The PDFs are scans, so each table is located on the page, cut into cells and read "
        "by OCR (Tesseract). Every number is read twice; the results are then checked against "
        "rules that real price tables always satisfy. Anything suspicious is flagged for you."
    )
    with st.expander("Danger zone"):
        confirm = st.checkbox("I want to delete all stored data")
        if st.button("Delete everything", disabled=not confirm):
            db.clear_database(con)
            st.rerun()


st.title("Coal India price-notification extractor")
tab_upload, tab_db, tab_download, tab_lookup = st.tabs(
    ["1 · Upload & extract", "2 · Database", "3 · Download", "4 · Price look-up"])


# --------------------------------------------------------------------------- #
# Tab 1: upload, review, save
# --------------------------------------------------------------------------- #

def date_or_none(value):
    return value if value else None


def render_file(upload) -> None:
    pdf_bytes = upload.getvalue()
    fid = hashlib.md5(pdf_bytes).hexdigest()[:8]

    with st.spinner(f"Reading **{upload.name}** with OCR - this takes around 30 seconds the first time…"):
        parsed = cached_parse(pdf_bytes, upload.name)

    n_flagged = sum(r.needs_review for t in parsed.tables for r in t.rows)
    label = f"{upload.name}  -  {len(parsed.tables)} table(s), {n_flagged} flagged row(s)"
    with st.expander(label, expanded=True):
        for w in parsed.warnings:
            st.warning(w)

        # ---- notification metadata (editable) ----
        st.subheader("Notification details")
        c1, c2, c3, c4 = st.columns(4)
        notification_no = c1.text_input("Price notification no.", parsed.notification_no or "", key=f"no_{fid}")
        notification_date = c2.date_input("Notification date", date_or_none(parsed.notification_date),
                                          key=f"nd_{fid}", format="YYYY-MM-DD")
        effective_date = c3.date_input("Effective from", date_or_none(parsed.effective_date),
                                       key=f"ed_{fid}", format="YYYY-MM-DD")
        corrigendum_no = c4.text_input("Corrigendum no. (if any)", parsed.corrigendum_no or "", key=f"co_{fid}")
        c5, c6, c7 = st.columns(3)
        cover_ref = c5.text_input("Cover-letter ref. (if any)", parsed.cover_letter_ref or "", key=f"cr_{fid}")
        g1_inc = c6.number_input("G1 rule: Rs/t per 100 kcal/kg above 7000",
                                 value=parsed.g1_increment_rs_te, step=1, key=f"g1_{fid}")
        raj = c7.number_input("Rajmahal (ECL) extra Rs/t",
                              value=parsed.rajmahal_surcharge_rs_te, step=1.0, key=f"rj_{fid}")

        # ---- tables (editable) ----
        edited: dict[str, pd.DataFrame] = {}
        problems_total = 0
        for table in parsed.tables:
            st.subheader(f"Table {table.table_no} - {table.applicable_to}")
            left, right = st.columns([1, 1.6])
            with left:
                st.image(table.image, caption=f"Scanned page {table.page_no}", width="stretch")
            with right:
                df = table.to_dataframe()
                df = st.data_editor(
                    df, key=f"tbl_{fid}_{table.table_no}", hide_index=True, width="stretch",
                    disabled=["grade", "applicable_to", "needs_review", "review_note"],
                    column_order=["grade", "gcv_lower", "gcv_upper", "price_power", "price_other",
                                  "needs_review", "review_note"],
                    column_config={
                        "grade": "Grade",
                        "gcv_lower": st.column_config.NumberColumn("GCV exceeding", format="%d"),
                        "gcv_upper": st.column_config.NumberColumn("GCV not exceeding", format="%d"),
                        "price_power": st.column_config.NumberColumn("Power/Fert/Defence (Rs/t)", format="%d"),
                        "price_other": st.column_config.NumberColumn("Other sectors (Rs/t)", format="%d"),
                        "needs_review": st.column_config.CheckboxColumn("Flagged"),
                        "review_note": st.column_config.TextColumn("Why", width="medium"),
                    })
                edited[table.table_no] = df
                problems = cp.check_dataframe(df)
                problems_total += len(problems)
                if problems:
                    st.warning("Rules failing on the current values:\n\n" + "\n".join(f"- {p}" for p in problems))
                else:
                    st.success("All validation rules pass for the current values.")

        # ---- save ----
        st.divider()
        override = True
        if problems_total or n_flagged:
            override = st.checkbox(
                "I compared the flagged rows with the scanned page and the values shown are correct",
                key=f"ok_{fid}")
        missing = not notification_no or effective_date is None
        if missing:
            st.info("Fill in the notification number and the effective date to enable saving.")
        if st.button("💾 Save to DuckDB", key=f"save_{fid}", type="primary",
                     disabled=missing or not override or not edited):
            meta = dict(source_file=upload.name, notification_no=notification_no.strip(),
                        notification_date=notification_date, effective_date=effective_date,
                        corrigendum_no=corrigendum_no.strip() or None, cover_letter_ref=cover_ref.strip() or None,
                        g1_increment_rs_te=None if g1_inc is None else int(g1_inc),
                        rajmahal_surcharge_rs_te=None if raj is None else float(raj))
            db.save_notification(con, meta, edited)
            st.success(f"Saved notification {notification_no} (effective {effective_date}). "
                       "Re-saving the same notification replaces the old rows.")
            st.rerun()


with tab_upload:
    st.write("Upload the Coal India price-notification PDFs. Each file may contain one or two price tables "
             "(Table I: all subsidiaries except WCL, Table II: WCL).")
    uploads = st.file_uploader("PDF files", type="pdf", accept_multiple_files=True)
    for up in uploads or []:
        render_file(up)


# --------------------------------------------------------------------------- #
# Tab 2: browse the database
# --------------------------------------------------------------------------- #

with tab_db:
    if n_rows == 0:
        st.info("The database is empty - upload and save a notification first.")
    else:
        st.subheader("Notifications")
        st.dataframe(db.read_dataset(con, "notifications"), hide_index=True, width="stretch")

        st.subheader("Prices")
        flat = db.read_dataset(con, "prices_flat")
        f1, f2 = st.columns(2)
        pick_n = f1.multiselect("Notification no.", sorted(flat.notification_no.unique()))
        pick_t = f2.multiselect("Table", sorted(flat.table_no.unique()))
        view = flat
        if pick_n:
            view = view[view.notification_no.isin(pick_n)]
        if pick_t:
            view = view[view.table_no.isin(pick_t)]
        st.dataframe(view, hide_index=True, width="stretch")

        with st.expander("Run your own SQL (read-only)"):
            st.caption("Tables: `notifications`, `prices`. Views: `prices_flat`, `prices_long`.")
            sql = st.text_area("Query", "SELECT effective_date, table_no, grade, price_other_sectors\n"
                                        "FROM prices_flat\nWHERE grade = 'G10'\nORDER BY effective_date, table_no")
            if st.button("Run query"):
                try:
                    st.dataframe(db.run_select(con, sql), hide_index=True, width="stretch")
                except Exception as e:      # show SQL errors to the user instead of crashing
                    st.error(str(e))


# --------------------------------------------------------------------------- #
# Tab 3: downloads
# --------------------------------------------------------------------------- #

with tab_download:
    if n_rows == 0:
        st.info("Nothing to download yet - save at least one notification first.")
    else:
        choice = st.selectbox("Dataset", list(db.DATASETS))
        data = db.read_dataset(con, db.DATASETS[choice])
        st.caption(f"{len(data)} rows × {len(data.columns)} columns")
        st.dataframe(data.head(10), hide_index=True, width="stretch")

        all_sheets = st.checkbox("Excel: put all three datasets on separate sheets", value=True)
        c1, c2, c3 = st.columns(3)
        c1.download_button("⬇️ CSV", db.to_csv_bytes(data), "cil_prices.csv", "text/csv",
                           width="stretch")
        c2.download_button("⬇️ JSON", db.to_json_bytes(data), "cil_prices.json", "application/json",
                           width="stretch")
        sheets = ({"prices_flat": db.read_dataset(con, "prices_flat"),
                   "prices_long": db.read_dataset(con, "prices_long"),
                   "notifications": db.read_dataset(con, "notifications")}
                  if all_sheets else {"data": data})
        c3.download_button("⬇️ Excel", db.to_excel_bytes(sheets), "cil_prices.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           width="stretch")


# --------------------------------------------------------------------------- #
# Tab 4: price look-up (how an index calculation would use the data)
# --------------------------------------------------------------------------- #

with tab_lookup:
    if n_notif == 0:
        st.info("Save a notification first.")
    else:
        notes = con.execute("SELECT notification_id, notification_no, effective_date "
                            "FROM notifications ORDER BY effective_date DESC").fetchall()
        labels = {f"No. {no} - effective {eff}": nid for nid, no, eff in notes}
        c1, c2, c3, c4 = st.columns(4)
        nid = labels[c1.selectbox("Notification", list(labels))]
        table_no = c2.selectbox("Table", ["I", "II"], format_func=lambda t: f"{t} ({'WCL' if t == 'II' else 'excl. WCL'})")
        sector = c3.selectbox("Sector", ["power", "other"],
                              format_func=lambda s: {"power": "Power / Fertilizer / Defence", "other": "Other sectors"}[s])
        gcv = c4.number_input("GCV (kcal/kg)", min_value=0.0, value=5000.0, step=50.0)
        rajmahal = st.checkbox("Rajmahal (ECL) coal - add the extra surcharge (Table I only)")
        price = db.price_for_gcv(con, nid, table_no, sector, gcv, rajmahal)
        if price is None:
            st.warning("No price for this GCV in the selected table (below 2200 kcal/kg, or the grade is missing).")
        else:
            st.metric("Pit-head ROM price", f"Rs {price:,.0f} / tonne")
            if gcv > 7000:
                st.caption("GCV above 7000: G2 price plus the footnote increment for every 100 kcal/kg (or part).")
