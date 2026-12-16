"""Export a MSSQL table to one JSON file.

All connection and export settings are read from a .env file in this
directory (see .env.example); nothing is hardcoded here. Rows are written as
a JSON array, one object per row, with all columns of the table.

Usage:
    python export_items_to_json.py
"""

import datetime
import decimal
import json
import os
import re
from pathlib import Path

import pyodbc

DEFAULT_ENV_FILE = Path(__file__).with_name(".env")
DEFAULT_OUTPUT_FILE = "output/items.json"

REQUIRED_ENV_VARS = (
    "DB_SERVER",
    "DB_DATABASE",
    "DB_USER",
    "DB_PASSWORD",
    "DB_SCHEMA",
    "DB_TABLE",
)

IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#]*$")


def load_env_file(path):
    """Load KEY=VALUE pairs from a .env file into os.environ.

    Existing environment variables are not overwritten, so values can still
    be overridden from the shell. Supports comments, blank lines, quotes and
    an optional leading "export".
    """
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def default_driver():
    """Pick the newest installed Microsoft SQL Server ODBC driver."""
    available = pyodbc.drivers()
    for name in (
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 13 for SQL Server",
        "SQL Server",
    ):
        if name in available:
            return name
    return "ODBC Driver 18 for SQL Server"


def get_config():
    """Build the connection and export settings from environment variables."""
    missing = [name for name in REQUIRED_ENV_VARS if not os.getenv(name)]
    if missing:
        raise SystemExit(
            "Missing required environment variables: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and fill in the values."
        )

    return {
        "driver": os.getenv("DB_DRIVER") or default_driver(),
        "server": os.getenv("DB_SERVER"),
        "database": os.getenv("DB_DATABASE"),
        "username": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "schema": os.getenv("DB_SCHEMA"),
        "table": os.getenv("DB_TABLE"),
        "output": os.getenv("OUTPUT_JSON", DEFAULT_OUTPUT_FILE),
    }


def quote_identifier(name):
    """Return a safe bracketed SQL Server identifier."""
    if not IDENTIFIER_PATTERN.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    return f"[{name}]"


def build_connection_string(config):
    return (
        f"DRIVER={{{config['driver']}}};"
        f"SERVER={config['server']};"
        f"DATABASE={config['database']};"
        f"UID={config['username']};"
        f"PWD={config['password']};"
        "TrustServerCertificate=yes;"
    )


def json_default(value):
    """Convert values pyodbc returns that JSON cannot serialize directly."""
    if isinstance(value, decimal.Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return str(value)


def fetch_rows(config):
    """Read every row of the configured table and return a list of dicts."""
    qualified_table = (
        f"{quote_identifier(config['schema'])}.{quote_identifier(config['table'])}"
    )
    query = f"SELECT * FROM {qualified_table}"

    connection = pyodbc.connect(build_connection_string(config), timeout=15)
    try:
        cursor = connection.cursor()
        cursor.execute(query)
        columns = [description[0] for description in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        cursor.close()
    finally:
        connection.close()

    # Keep the output deterministic when the table has an ItemId column.
    if "ItemId" in columns:
        rows.sort(key=lambda row: (row["ItemId"] is None, row["ItemId"]))

    return rows


def write_json(rows, output_file):
    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(rows, file, indent=4, ensure_ascii=False, default=json_default)
        file.write("\n")
    return output_path


def main():
    load_env_file(DEFAULT_ENV_FILE)
    config = get_config()
    rows = fetch_rows(config)
    output_path = write_json(rows, config["output"])
    print(
        f"Exported {len(rows)} rows from "
        f"{config['schema']}.{config['table']} to {output_path}"
    )


if __name__ == "__main__":
    main()
