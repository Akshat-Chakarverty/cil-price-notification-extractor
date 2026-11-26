# CIL Price Notification Extractor

A Python application that extracts coal price data from scanned Coal India Limited (CIL) price notification PDFs.

The application uses OCR and image processing to extract pit-head Run-of-Mine (ROM) price tables, validates the extracted values, stores them in DuckDB, and provides CSV, JSON, and Excel exports.

This project is intended as a building block for coal price index calculation.

## Features

- Upload and process scanned CIL price notification PDFs.
- Detect and extract ROM price tables using image processing and OCR.
- Extract notification metadata, dates, and relevant price footnotes.
- Validate extracted prices and flag potential OCR errors.
- Review and correct extracted data through the Streamlit interface.
- Store extracted records in a DuckDB database.
- Browse stored records and perform read-only SQL queries.
- Export data in CSV, JSON, and Excel formats.
- Look up prices using GCV values, including the implemented G1 footnote rule and optional Rajmahal surcharge.

## Technology Stack

- **Python** – application logic
- **Streamlit** – user interface
- **OpenCV** – table detection and image processing
- **Tesseract OCR** – text recognition
- **pypdfium2** – PDF rendering
- **DuckDB** – local database
- **Pandas** – data handling
- **PyInstaller** – Windows application packaging
- **Inno Setup** – Windows installer creation

## Repository Structure

```text
coal_app/
├── app.py
├── coal_parser.py
├── db.py
├── requirements.txt
├── packages.txt
├── sample_pdfs/
├── tests/
├── build/
│   ├── build.ps1
│   ├── run.py
│   ├── CILExtractor.spec
│   └── installer.iss
├── docs/
│   └── images/
├── installer/
└── README.md
```

The Tesseract binary bundle is not included in the source repository. See the build documentation for its setup requirements.

## Installation

The project provides a Windows installer for users who want to run the application without manually setting up Python.

For installation instructions, see [Installation Guide](docs/Installation.md).

## Usage

The application provides a browser-based interface for uploading PDFs, reviewing extracted tables, saving records, and downloading data.

See the [Usage Guide](docs/Usage.md) for detailed instructions.

## Building from Source

The Windows application is packaged using PyInstaller and Inno Setup.

See the [Build Guide](docs/Build.md) for the development environment, dependencies, and packaging process.

## Tests and Validation

The parser and validation logic are covered by automated tests.

The two supplied sample notifications are from 2020 and 2023. Their extracted tables were compared against manually verified expected values.

The Windows test suite passed all 20 tests during packaging work.

## Limitations

- The parser has been tested on two CIL notifications (2020 and 2023) with the same general table layout.
- Other notification layouts or poor-quality scans may cause table detection or OCR errors.
- OCR results should be checked against the original scanned document before being used in calculations or other important work.
- Natively digital PDFs are not handled through a separate text-extraction pipeline; they follow the OCR-based processing path.

## License

The licensing terms for this project and its bundled dependencies should be reviewed before redistribution. Third-party software retains its respective licensing terms.