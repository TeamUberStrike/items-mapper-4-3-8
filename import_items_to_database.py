"""Import exported JSON files back into their MSSQL tables.

Two JSON variants are supported and detected automatically from the file
contents:

* ``items`` - a JSON array of row objects, as produced for
  ``output/database_exported_items.json``. Rows are written to
  ``DB_DATABASE`` / ``DB_SCHEMA`` / ``DB_TABLE``. Every item is also linked to
  the UberStrike application in ``ItemToApplication``; the server leaves items
  without that link out of the shop. Existing links are kept.
* ``configs`` - a JSON object keyed by config table name, where each value is
  a JSON array of row objects, as produced for
  ``output/database_exported_item_configs.json``. Each table is written to
  ``DB_CONFIG_DATABASE`` / ``DB_SCHEMA`` / ``<table name>``.

For each table, rows whose primary key already exists are updated; rows with a
new primary key are inserted (using IDENTITY_INSERT when the table has an
identity column). Database rows missing from the input are left untouched.

Connection settings are read from the ``.env`` file in this directory (see
``.env.example``).

Usage:
    python import_items_to_database.py output/database_exported_items.json
    python import_items_to_database.py output/database_exported_item_configs.json
    python import_items_to_database.py --input output/database_exported_items.json --dry-run
    python import_items_to_database.py output/database_exported_items.json output/database_exported_item_configs.json --dry-run
"""

import argparse
import json
import sys
from pathlib import Path

import pyodbc

try:
    from export_items_to_json import (
        DEFAULT_ENV_FILE,
        build_connection_string,
        get_config,
        load_env_file,
        quote_identifier,
    )
except ImportError:  # pragma: no cover - allows running from another directory
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from export_items_to_json import (
        DEFAULT_ENV_FILE,
        build_connection_string,
        get_config,
        load_env_file,
        quote_identifier,
    )

ITEM_TO_APPLICATION_TABLE = "ItemToApplication"
UBERSTRIKE_APPLICATION_ID = 1


def load_json(input_file):
    input_path = Path(input_file)
    try:
        with input_path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError as exc:
        raise ValueError(f"{input_file}: file not found.") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{input_file}: invalid JSON at line {exc.lineno}, "
            f"column {exc.colno}: {exc.msg}"
        ) from exc
    except OSError as exc:
        raise ValueError(f"{input_file}: cannot read file: {exc}") from exc


def detect_json_format(data, input_file):
    """Return ("items", rows) or ("configs", {table: rows})."""
    if isinstance(data, list):
        if not data:
            raise ValueError(
                f"{input_file}: items JSON array is empty; expected row "
                "objects."
            )
        for index, row in enumerate(data):
            if not isinstance(row, dict):
                raise ValueError(
                    f"{input_file}: row {index} is not a JSON object."
                )
        return "items", data

    if isinstance(data, dict):
        if not data:
            raise ValueError(
                f"{input_file}: configs JSON object contains no tables."
            )
        for table_name, rows in data.items():
            if not isinstance(table_name, str):
                raise ValueError(
                    f"{input_file}: config table names must be strings."
                )
            if not isinstance(rows, list):
                raise ValueError(
                    f"{input_file}: expected a JSON array of row objects "
                    f"for table {table_name!r}."
                )
            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise ValueError(
                        f"{input_file}: table {table_name!r} row {index} "
                        "is not a JSON object."
                    )
        return "configs", data

    raise ValueError(
        f"{input_file}: expected a JSON array (items) or JSON object "
        "(configs)."
    )


def get_table_columns(cursor, qualified_table, context=None):
    """Return {column_name: is_identity} for the target table."""
    cursor.execute(
        """
        SELECT c.name, c.is_identity
        FROM sys.columns c
        WHERE c.object_id = OBJECT_ID(?)
        ORDER BY c.column_id
        """,
        (qualified_table,),
    )
    columns = {name: bool(is_identity) for name, is_identity in cursor.fetchall()}
    if not columns:
        raise ValueError(
            f"{context or qualified_table}: table {qualified_table} was not found."
        )
    return columns


def get_primary_key_columns(cursor, qualified_table, context=None):
    """Return the primary key column names in key order."""
    cursor.execute(
        """
        SELECT c.name
        FROM sys.indexes i
        JOIN sys.index_columns ic
          ON i.object_id = ic.object_id AND i.index_id = ic.index_id
        JOIN sys.columns c
          ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        WHERE i.object_id = OBJECT_ID(?) AND i.is_primary_key = 1
        ORDER BY ic.key_ordinal
        """,
        (qualified_table,),
    )
    key_columns = tuple(row[0] for row in cursor.fetchall())
    if not key_columns:
        raise ValueError(
            f"{context or qualified_table}: table {qualified_table} has no "
            "primary key to match rows on."
        )
    return key_columns


def validate_rows(rows, table_columns, key_columns, context):
    """Validate row columns and reject duplicate primary keys."""
    seen_keys = {}
    for index, row in enumerate(rows):
        missing_keys = [column for column in key_columns if column not in row]
        if missing_keys:
            raise ValueError(
                f"{context}: row {index} is missing primary key "
                f"column(s): {', '.join(missing_keys)}"
            )

        key = tuple(row[column] for column in key_columns)
        if key in seen_keys:
            raise ValueError(
                f"{context}: duplicate primary key {key!r} at row {index} "
                f"(first seen at row {seen_keys[key]})."
            )
        seen_keys[key] = index

        unknown = sorted(set(row) - set(table_columns))
        if unknown:
            raise ValueError(
                f"{context}: row {index} (key={key!r}) has unknown "
                f"column(s): {', '.join(unknown)}"
            )


def build_update_sql(qualified_table, columns, key_columns):
    assignments = ", ".join(
        f"{quote_identifier(column)} = ?" for column in columns
    )
    where = " AND ".join(
        f"{quote_identifier(column)} = ?" for column in key_columns
    )
    return f"UPDATE {qualified_table} SET {assignments} WHERE {where}"


def build_insert_sql(qualified_table, columns):
    quoted_columns = ", ".join(quote_identifier(column) for column in columns)
    placeholders = ", ".join("?" for _ in columns)
    return f"INSERT INTO {qualified_table} ({quoted_columns}) VALUES ({placeholders})"


def import_table(cursor, schema, table, rows, input_file=None, dry_run=False):
    qualified_table = f"{quote_identifier(schema)}.{quote_identifier(table)}"
    context = (
        f"{input_file} -> {qualified_table}" if input_file else qualified_table
    )
    table_columns = get_table_columns(cursor, qualified_table, context)

    if not rows:
        return qualified_table, 0, 0

    key_columns = get_primary_key_columns(cursor, qualified_table, context)
    validate_rows(rows, table_columns, key_columns, context)

    quoted_keys = ", ".join(quote_identifier(column) for column in key_columns)
    cursor.execute(f"SELECT {quoted_keys} FROM {qualified_table}")
    existing_keys = {tuple(row) for row in cursor.fetchall()}

    to_update = []
    to_insert = []
    for row in rows:
        key = tuple(row[column] for column in key_columns)
        if key in existing_keys:
            to_update.append(row)
        else:
            to_insert.append(row)

    if dry_run:
        return qualified_table, len(to_update), len(to_insert)

    updated = 0
    inserted = 0
    update_sql_cache = {}
    insert_sql_cache = {}
    identity_columns = [
        name for name, is_identity in table_columns.items() if is_identity
    ]

    for row in to_update:
        columns = tuple(column for column in row if column not in key_columns)
        if not columns:
            continue
        update_sql = update_sql_cache.get(columns)
        if update_sql is None:
            update_sql = build_update_sql(
                qualified_table, columns, key_columns
            )
            update_sql_cache[columns] = update_sql

        values = tuple(row[column] for column in columns) + tuple(
            row[column] for column in key_columns
        )
        key = tuple(row[column] for column in key_columns)
        try:
            cursor.execute(update_sql, values)
        except pyodbc.Error as exc:
            raise ValueError(
                f"{context}: failed to update row key={key!r}: {exc}"
            ) from exc
        updated += 1

    if to_insert:
        needs_identity_insert = any(
            column in row
            for row in to_insert
            for column in identity_columns
        )
        if needs_identity_insert:
            cursor.execute(f"SET IDENTITY_INSERT {qualified_table} ON")

        try:
            for row in to_insert:
                columns = tuple(row.keys())
                insert_sql = insert_sql_cache.get(columns)
                if insert_sql is None:
                    insert_sql = build_insert_sql(qualified_table, columns)
                    insert_sql_cache[columns] = insert_sql

                values = tuple(row[column] for column in columns)
                key = tuple(row[column] for column in key_columns)
                try:
                    cursor.execute(insert_sql, values)
                except pyodbc.Error as exc:
                    raise ValueError(
                        f"{context}: failed to insert row key={key!r}: {exc}"
                    ) from exc
                inserted += 1
        finally:
            if needs_identity_insert:
                cursor.execute(f"SET IDENTITY_INSERT {qualified_table} OFF")

    return qualified_table, updated, inserted


def link_items_to_application(cursor, schema, rows, dry_run=False):
    """Link the items to the UberStrike application where the link is missing."""
    qualified_table = (
        f"{quote_identifier(schema)}."
        f"{quote_identifier(ITEM_TO_APPLICATION_TABLE)}"
    )
    cursor.execute(
        f"SELECT [ItemId] FROM {qualified_table} WHERE [ApplicationId] = ?",
        (UBERSTRIKE_APPLICATION_ID,),
    )
    linked_item_ids = {row[0] for row in cursor.fetchall()}
    missing_item_ids = [
        row["ItemId"] for row in rows if row["ItemId"] not in linked_item_ids
    ]

    if not dry_run:
        for item_id in missing_item_ids:
            cursor.execute(
                f"INSERT INTO {qualified_table} ([ItemId], [ApplicationId]) "
                "VALUES (?, ?)",
                (item_id, UBERSTRIKE_APPLICATION_ID),
            )

    return qualified_table, len(missing_item_ids)


def import_items(config, rows, input_file=None, dry_run=False):
    connection = pyodbc.connect(build_connection_string(config), timeout=15)
    try:
        cursor = connection.cursor()
        try:
            result = import_table(
                cursor,
                config["schema"],
                config["table"],
                rows,
                input_file=input_file,
                dry_run=dry_run,
            )
            links = link_items_to_application(
                cursor, config["schema"], rows, dry_run=dry_run
            )
            if not dry_run:
                connection.commit()
            else:
                connection.rollback()
        except Exception:
            connection.rollback()
            raise
        cursor.close()
    finally:
        connection.close()
    return result + links


def validate_config_tables(config, tables, input_file):
    allowed_tables = set(config["config_tables"])
    unknown_tables = [table for table in tables if table not in allowed_tables]
    if unknown_tables:
        raise ValueError(
            f"{input_file}: unknown config table(s): "
            + ", ".join(unknown_tables)
            + ". Allowed tables: "
            + ", ".join(config["config_tables"])
        )


def import_configs(config, tables, input_file=None, dry_run=False):
    connection = pyodbc.connect(
        build_connection_string(config, config["config_database"]),
        timeout=15,
    )
    try:
        cursor = connection.cursor()
        results = []
        try:
            for table, rows in tables.items():
                results.append(
                    import_table(
                        cursor,
                        config["schema"],
                        table,
                        rows,
                        input_file=input_file,
                        dry_run=dry_run,
                    )
                )
            if not dry_run:
                connection.commit()
            else:
                connection.rollback()
        except Exception:
            connection.rollback()
            raise
        cursor.close()
    finally:
        connection.close()
    return results


def import_loaded_file(config, input_file, json_format, payload, dry_run=False):
    if json_format == "items":
        qualified_table, updated, inserted, link_table, linked = import_items(
            config, payload, input_file=input_file, dry_run=dry_run
        )
        row_count = len(payload)
        if dry_run:
            print(
                f"Dry run: {input_file} [items] -> {qualified_table}: "
                f"would update {updated} row(s), insert {inserted} row(s) "
                f"({row_count} total)."
            )
            print(f"  {link_table}: would insert {linked} missing link(s).")
        else:
            print(
                f"Imported {input_file} [items] -> {qualified_table}: "
                f"{updated} updated, {inserted} inserted ({row_count} total)."
            )
            print(f"  {link_table}: {linked} missing link(s) inserted.")
        return

    results = import_configs(
        config, payload, input_file=input_file, dry_run=dry_run
    )
    row_count = sum(len(rows) for rows in payload.values())
    if dry_run:
        print(
            f"Dry run: {input_file} [configs] -> "
            f"{config['config_database']}:"
        )
        for qualified_table, updated, inserted in results:
            print(
                f"  {qualified_table}: would update {updated} row(s), "
                f"insert {inserted} row(s)"
            )
        print(f"  {row_count} row(s) total across {len(results)} table(s).")
    else:
        print(
            f"Imported {input_file} [configs] -> "
            f"{config['config_database']}:"
        )
        total_updated = total_inserted = 0
        for qualified_table, updated, inserted in results:
            total_updated += updated
            total_inserted += inserted
            print(f"  {qualified_table}: {updated} updated, {inserted} inserted")
        print(
            f"  {total_updated} updated, {total_inserted} inserted "
            f"({row_count} total rows across {len(results)} tables)."
        )


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Write exported items or item configs JSON files into the "
            "configured MSSQL tables. The JSON variant is detected "
            "automatically from the file contents."
        )
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        help="Required input JSON file path(s).",
    )
    parser.add_argument(
        "--input",
        dest="input_options",
        action="append",
        default=[],
        help="Input JSON file (may be repeated; alternative to positional).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the input and report changes without writing them.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    input_files = args.input_options + args.inputs
    if not input_files:
        raise SystemExit(
            "An input JSON file path is required. Pass it as a positional "
            "argument or with --input."
        )

    try:
        load_env_file(DEFAULT_ENV_FILE)
        config = get_config()

        loaded_files = []
        for input_file in input_files:
            data = load_json(input_file)
            json_format, payload = detect_json_format(data, input_file)
            if json_format == "configs":
                validate_config_tables(config, payload, input_file)
            loaded_files.append((input_file, json_format, payload))

        for input_file, json_format, payload in loaded_files:
            import_loaded_file(
                config, input_file, json_format, payload, dry_run=args.dry_run
            )
    except (ValueError, OSError, pyodbc.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
