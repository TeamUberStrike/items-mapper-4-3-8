import sys
from pathlib import Path

import pyodbc

sys.path.insert(0, str(Path(__file__).resolve().parent))

from export_items_to_json import (  # noqa: E402
    DEFAULT_ENV_FILE,
    build_connection_string,
    get_config,
    load_env_file,
)


def _connect(database):
    load_env_file(DEFAULT_ENV_FILE)
    config = get_config()
    return pyodbc.connect(build_connection_string(config, database), timeout=15)


def add_item_to_database(table_name, database, values, use_identity_insert=False, update_if_exists=False):

    # 1️⃣ Connect to SQL Server
    conn = _connect(database)

    cursor = conn.cursor()

    # 2️⃣ Check if item already exists
    #if update_if_exists is True
    check_sql = f"SELECT COUNT(*) FROM {table_name} WHERE ItemId = ?"
    cursor.execute(check_sql, (values['ItemId'],))
    exists = cursor.fetchone()[0] > 0
    
    if exists:
        item_name = values.get('Name', 'Unknown')
        if update_if_exists:
            # Update existing record
            update_columns = [col for col in values.keys() if col != 'ItemId']
            set_clause = ', '.join([f"{col} = ?" for col in update_columns])
            update_sql = f"UPDATE {table_name} SET {set_clause} WHERE ItemId = ?"
            update_values = tuple(values[col] for col in update_columns) + (values['ItemId'],)
            
            cursor.execute(update_sql, update_values)
            conn.commit()
            print(f"🔄 Item {item_name} (ID: {values['ItemId']}) updated in {table_name}!")
            cursor.close()
            conn.close()
            return
        else:
            print(f"⚠️ Item {item_name} (ID: {values['ItemId']}) already exists in {table_name}, skipping...")
            cursor.close()
            conn.close()
            return

    # 3️⃣ Enable IDENTITY_INSERT to allow explicit values in identity column (only if needed)
    if use_identity_insert:
        cursor.execute(f"SET IDENTITY_INSERT {table_name} ON")

    # 4️⃣ Prepare the INSERT query dynamically
    columns = list(values.keys())
    placeholders = ', '.join(['?'] * len(columns))
    columns_str = ', '.join(columns)
    
    sql = f"""
    INSERT INTO {table_name} (
        {columns_str}
    )
    VALUES ({placeholders})
    """

    # 5️⃣ Get the values in the same order as columns
    insert_values = tuple(values[col] for col in columns)

    # 6️⃣ Execute and commit
    cursor.execute(sql, insert_values)
    conn.commit()

    # 7️⃣ Disable IDENTITY_INSERT after insertion (only if it was enabled)
    if use_identity_insert:
        cursor.execute(f"SET IDENTITY_INSERT {table_name} OFF")

    print(f"✅ Item ID {values['ItemId']} inserted successfully into {table_name}!")

    # 8️⃣ Clean up
    cursor.close()
    conn.close()
