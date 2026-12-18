"""Export MSSQL item tables to JSON files.

All connection and export settings are read from a .env file in this
directory (see .env.example); nothing is hardcoded here.

Exports:
    items   - the Items table as a JSON array of row objects.
    configs - the item config tables (ItemGearConfig, ItemFunctionalConfig,
              ItemQuickUseConfig, ItemSpecialConfig, ItemWeaponConfig,
              ItemWeaponModConfig) combined into one JSON object keyed by
              table name, each value a JSON array of row objects.
    all     - both of the above.

Usage:
    python export_items_to_json.py [--target {items,configs,all}]
"""

import argparse
import datetime
import decimal
import json
import os
import re
from pathlib import Path

import pyodbc

DEFAULT_ENV_FILE = Path(__file__).with_name(".env")
DEFAULT_OUTPUT_FILE = "output/items.json"
DEFAULT_CONFIG_OUTPUT_FILE = "output/database_exported_item_configs.json"
DEFAULT_CONFIG_DATABASE = "MvParadisePaintball"
DEFAULT_CONFIG_TABLES = (
    "ItemGearConfig",
    "ItemFunctionalConfig",
    "ItemQuickUseConfig",
    "ItemSpecialConfig",
    "ItemWeaponConfig",
    "ItemWeaponModConfig",
)
TARGET_CHOICES = ("items", "configs", "all")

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

    config_tables = [
        table.strip()
        for table in os.getenv("DB_CONFIG_TABLES", "").split(",")
        if table.strip()
    ] or list(DEFAULT_CONFIG_TABLES)

    return {
        "driver": os.getenv("DB_DRIVER") or default_driver(),
        "server": os.getenv("DB_SERVER"),
        "database": os.getenv("DB_DATABASE"),
        "config_database": (
            os.getenv("DB_CONFIG_DATABASE")
            or os.getenv("DB_DATABASE")
            or DEFAULT_CONFIG_DATABASE
        ),
        "username": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "schema": os.getenv("DB_SCHEMA"),
        "table": os.getenv("DB_TABLE"),
        "config_tables": config_tables,
        "output": os.getenv("OUTPUT_JSON", DEFAULT_OUTPUT_FILE),
        "config_output": os.getenv(
            "OUTPUT_CONFIG_JSON", DEFAULT_CONFIG_OUTPUT_FILE
        ),
    }


def quote_identifier(name):
    """Return a safe bracketed SQL Server identifier."""
    if not IDENTIFIER_PATTERN.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    return f"[{name}]"


def build_connection_string(config, database=None):
    return (
        f"DRIVER={{{config['driver']}}};"
        f"SERVER={config['server']};"
        f"DATABASE={database or config['database']};"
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


def sort_rows(rows, columns):
    """Keep the output deterministic; prefer ItemId, then the identity column."""
    sort_columns = []
    if "ItemId" in columns:
        sort_columns.append("ItemId")
    for column in columns:
        if column not in sort_columns and column.endswith("Id"):
            sort_columns.append(column)
            break
    if not sort_columns:
        return rows

    def sort_key(row):
        return tuple(
            (row[column] is None, row[column]) for column in sort_columns
        )

    return sorted(rows, key=sort_key)


def fetch_table(cursor, schema, table):
    """Read every row of one table and return (columns, rows)."""
    qualified_table = f"{quote_identifier(schema)}.{quote_identifier(table)}"
    cursor.execute(f"SELECT * FROM {qualified_table}")
    columns = [description[0] for description in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return columns, sort_rows(rows, columns)


def fetch_rows(config):
    """Read every row of the configured Items table and return a list of dicts."""
    connection = pyodbc.connect(build_connection_string(config), timeout=15)
    try:
        cursor = connection.cursor()
        _, rows = fetch_table(cursor, config["schema"], config["table"])
        cursor.close()
    finally:
        connection.close()
    return rows


def fetch_config_rows(config):
    """Read every configured item config table, keyed by table name."""
    connection = pyodbc.connect(
        build_connection_string(config, config["config_database"]),
        timeout=15,
    )
    try:
        cursor = connection.cursor()
        result = {}
        for table in config["config_tables"]:
            _, rows = fetch_table(cursor, config["schema"], table)
            result[table] = rows
        cursor.close()
    finally:
        connection.close()
    return result


def write_json(data, output_file):
    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False, default=json_default)
        file.write("\n")
    return output_path


def parse_args():
    parser = argparse.ArgumentParser(
        description="Export the Items table and/or item config tables to JSON."
    )
    parser.add_argument(
        "--target",
        choices=TARGET_CHOICES,
        default="all",
        help="What to export: items, configs, or all (both). Default: all.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    load_env_file(DEFAULT_ENV_FILE)
    config = get_config()

    if args.target in ("items", "all"):
        rows = fetch_rows(config)
        output_path = write_json(rows, config["output"])
        print(
            f"Exported {len(rows)} rows from "
            f"{config['schema']}.{config['table']} to {output_path}"
        )

    if args.target in ("configs", "all"):
        tables = fetch_config_rows(config)
        output_path = write_json(tables, config["config_output"])
        counts = ", ".join(
            f"{table}={len(rows)}" for table, rows in tables.items()
        )
        print(
            f"Exported {len(tables)} config tables from "
            f"{config['config_database']}.{config['schema']} to "
            f"{output_path} ({counts})"
        )


if __name__ == "__main__":
    main()
