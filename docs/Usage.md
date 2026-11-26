# Usage Guide

## 1. Launch the Application

Launch **CIL Price Extractor** using the Start Menu shortcut.

The application opens in your default web browser. If it does not, visit:

http://localhost:8501

## 2. Upload a PDF

Navigate to the PDF upload section and select one or more CIL price notification PDFs.

The application processes scanned PDF pages using image processing and Tesseract OCR.

OCR processing may take approximately 20–30 seconds per file, depending on the document and system.

[Add screenshot: PDF upload section]

## 3. Review Extracted Tables

After extraction, review the notification details and the extracted price tables.

The application displays the scanned page alongside the extracted values so that you can compare the results with the original document.

Rows that fail validation checks are flagged with an explanation. Review these values carefully and correct them where necessary.

[Add screenshot: extracted table with scanned page]

## 4. Save Data to the Database

Once the extracted information has been reviewed:

1. Check the notification number and dates.
2. Review the extracted table values.
3. Select **Save to DuckDB**.

The records are stored in the local DuckDB database.

Saving the same notification again replaces its previous records rather than creating duplicate entries.

## 5. Browse Stored Data

Use the database section to:

- Browse stored notification records.
- Filter and inspect extracted prices.
- Run read-only SQL queries against the database.

[Add screenshot: database browsing section]

## 6. Download Extracted Data

The application supports three export formats:

- CSV
- JSON
- Excel

Use the download section to select the required format and download the extracted data.

The Excel export can contain the available datasets in separate worksheets.

[Add screenshot: download section]

## 7. Price Look-up

The price look-up feature allows you to enter a Gross Calorific Value (GCV) and retrieve the corresponding price.

The implemented logic accounts for:

- The G1 footnote rule.
- The optional Rajmahal surcharge.

Check the notification and applicable table before relying on a returned price.

[Add screenshot: price look-up section]

## Important Notes

- Always compare OCR results against the original scanned PDF before using the data in important calculations.
- The parser has been tested on two sample notifications (2020 and 2023).
- Other PDF layouts or poor-quality scans may produce extraction errors.
- The database is stored locally on your computer.
