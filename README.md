# CIL Price Notification Extractor

A Python and Streamlit application for extracting, validating, storing, and exporting coal price data from scanned Coal India Limited (CIL) price notification PDFs.

## Features

- Upload and process scanned CIL price notification PDFs.
- Render PDF pages and detect price tables using image processing.
- Extract ROM price table data using Tesseract OCR.
- Extract notification metadata, dates, and relevant price footnotes.
- Validate extracted values and flag potential OCR errors.
- Review and correct extracted records through the Streamlit interface.
- Store extracted records in a local DuckDB database.
- Browse stored records and perform read-only SQL queries.
- Export data in CSV, JSON, and Excel formats.
- Look up prices using GCV values, including the implemented G1 footnote rule and optional Rajmahal surcharge.

## Windows Installation

Download the latest Windows installer:

**[Download CILExtractor_Setup.exe](https://github.com/Akshat-Chakarverty/cil-price-notification-extractor/releases/latest/download/CILExtractor_Setup.exe)**

1. Download the installer.
2. Run `CILExtractor_Setup.exe`.
3. Follow the installation wizard.
4. Launch the application from the Start Menu shortcut.
5. The Streamlit interface should open in your browser.

See the [Installation Guide](installer/Installation.md) for details.

**Security note:** The installer uses a self-signed code-signing certificate. It is not automatically trusted on other computers, so Windows may display a security warning.

## Usage

1. Launch the application.
2. Upload a supported CIL price notification PDF.
3. Allow the application to process the document.
4. Review the extracted notification information and price tables.
5. Correct values flagged by validation or OCR checks.
6. Save the extracted records to the database.
7. Browse or export the stored data.

See the [Usage Guide](docs/Usage.md).

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application logic |
| Streamlit | User interface |
| PyMuPDF | PDF handling |
| pypdfium2 | PDF rendering |
| OpenCV | Image processing and table detection |
| Tesseract OCR | Text recognition |
| DuckDB | Local database |
| Pandas | Data handling |
| OpenPyXL | Excel export |
| PyInstaller | Application packaging |
| Inno Setup | Windows installer |

## Database

The database is stored at:

`%LOCALAPPDATA%\CILExtractor\coal_prices.duckdb`

It is kept separately from the application installation directory. Uninstalling the application does not automatically remove it.

## Repository Structure

```text
cil-price-notification-extractor/
├── installer/
│   └── Installation.md
├── build/
│   ├── build.ps1
│   ├── CILExtractor.spec
│   ├── installer.iss
│   └── run.py
├── docs/
│   ├── Build.md
│   └── Usage.md
├── sample_pdfs/
├── tests/
├── app.py
├── coal_parser.py
├── db.py
├── requirements.txt
└── README.md
```

The installer EXE is distributed through GitHub Releases rather than committed to the source repository. The Tesseract binary bundle and generated build outputs are also excluded.

## Building from Source

See the [Build Guide](docs/Build.md).

The build requires Python 3.12, project dependencies, PyInstaller, Inno Setup 7, and a separately supplied Tesseract OCR installation.

## Testing and Limitations

The parser and validation logic are covered by automated tests.

The application has been tested against the two sample CIL notifications included in this repository:

- 30 May 2023 notification.
- Notification No. 194 dated 27 November 2020.

PDF layouts, table structures, OCR quality, and footnote formats may vary. Successful extraction from these samples does not guarantee compatibility with every CIL notification. Extracted values should be reviewed before downstream use.

## License

No open-source license has currently been specified. All rights are otherwise reserved by the copyright holder unless permission is granted separately.