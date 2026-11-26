
"""
run.py - launcher used by PyInstaller.
"""
import os
import sys

# Preserve error logs when running as a windowed executable.
if getattr(sys, "frozen", False):
    log_dir = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "CILExtractor"
    )
    os.makedirs(log_dir, exist_ok=True)

    log_file = open(
        os.path.join(log_dir, "launcher.log"),
        "a",
        buffering=1,
        encoding="utf-8"
    )
    sys.stdout = log_file
    sys.stderr = log_file

import coal_parser  # noqa: F401
import db           # noqa: F401
import openpyxl     # noqa: F401

from streamlit.web import cli as stcli


def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


if __name__ == "__main__":
    sys.argv = [
        "streamlit", "run", resource_path("app.py"),
        "--global.developmentMode=false",
        "--server.port=8501",
        "--browser.gatherUsageStats=false",
    ]
    sys.exit(stcli.main())
