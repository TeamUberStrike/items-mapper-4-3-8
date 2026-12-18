# Setup
- install driver ODBC Driver 17 for SQL Server, eg in Ubuntu: 

```
curl https://packages.microsoft.com/keys/microsoft.asc | sudo apt-key add -
```

```
curl https://packages.microsoft.com/config/ubuntu/22.04/prod.list | sudo tee /etc/apt/sources.list.d/mssql-release.list
```

```
sudo ACCEPT_EULA=Y apt-get install -y msodbcsql17
```

- set database string in execute_sql.py
Have a look in uber-server-4-3-8 for credentials and server ip.
```
conn = pyodbc.connect(
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=DESKTOP-LNSADFU\MYSECONDSERVER;"
    f"DATABASE={database};"
    "UID=sa;"
    "PWD=cmune$1;"
)
```

- get Python dependencies
```
poetry init
```

- execute script which fills the tables
```
poetry run python main.py
```

# Export Items and item config tables to JSON files
- copy `.env.example` to `.env` and fill in the connection values (the ODBC driver is auto-detected when `DB_DRIVER` is unset)
- export both the Items table (`OUTPUT_JSON`, default `output/database_exported_items.json`) and the item config tables from `DB_CONFIG_DATABASE` (`OUTPUT_CONFIG_JSON`, default `output/database_exported_item_configs.json`, one JSON object keyed by table name):
```
poetry run python export_items_to_json.py
```
- choose what to export with `--target`:
```
poetry run python export_items_to_json.py --target items
poetry run python export_items_to_json.py --target configs
poetry run python export_items_to_json.py --target all
```
The config export covers `ItemGearConfig`, `ItemFunctionalConfig`, `ItemQuickUseConfig`, `ItemSpecialConfig`, `ItemWeaponConfig` and `ItemWeaponModConfig` (override with `DB_CONFIG_TABLES`).

# Import JSON back into the database
Uses `.env` connection settings. Input path is required and the JSON variant is detected automatically.
```
poetry run python import_items_to_database.py output/database_exported_items.json
poetry run python import_items_to_database.py output/database_exported_item_configs.json
poetry run python import_items_to_database.py --input output/database_exported_items.json --dry-run
```

# Procudure
This is the last part of setting up the database.
First part is in uber-server DataAccess.Setup which creates the databases.
It includes .sql files to be executed.
Only if this is successfully finished, this must be executed, which is mainly about
the items.

