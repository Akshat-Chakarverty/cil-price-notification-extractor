# Installation Guide

## System Requirements

- Windows 10 or Windows 11 (64-bit).
- Sufficient disk space for the application and its database.
- A modern web browser.

Python and Tesseract do not need to be installed separately when using the packaged Windows installer.

## Download

1. Open the project's GitHub repository.
2. Navigate to the **Releases** section.
3. Download the latest `CILExtractor_Setup.exe` installer.

## Install the Application

1. Double-click `CILExtractor_Setup.exe`.
2. Follow the instructions shown by the installer.
3. Choose the installation location, if prompted.
4. Complete the installation.
5. Use the Start Menu shortcut to launch **CIL Price Extractor**.

[Add screenshot: installer welcome screen]

## Launching the Application

The application runs locally and provides its interface through your web browser.

After launching it, open the following address if the browser does not open automatically:

http://localhost:8501

[Add screenshot: application open in browser]

## Database Location

Extracted data is stored locally in DuckDB.

The database is located at:

`%LOCALAPPDATA%\CILExtractor\coal_prices.duckdb`

This keeps the database separate from the application installation directory.

Uninstalling the application should not be assumed to remove this database. Back up important data before uninstalling or changing installations.

## Uninstallation

1. Open Windows Settings.
2. Navigate to **Apps > Installed apps**.
3. Find **CIL Price Extractor**.
4. Select **Uninstall** and follow the instructions.

## Troubleshooting

### The browser does not open

Open a browser manually and visit:

http://localhost:8501

### The application does not start

- Try launching it again from the Start Menu.
- Check whether Windows Security has blocked the application.
- If the problem persists, report the error along with your Windows version.

### The application address does not load

Make sure the application is running. Closing the browser tab does not necessarily stop the local application process.
