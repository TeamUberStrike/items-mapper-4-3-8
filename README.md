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
Importing an items file also links every item to the UberStrike application in `ItemToApplication`. Without that link the server leaves the item out of the shop. Running the import again changes nothing: existing rows are updated to the same values and existing links are kept.

Item IDs must be 1000 or higher, the server leaves lower IDs out of the shop.

# Generate the 4.3 scheme JSON files
`map_json_to_4_3_scheme.py` converts an items JSON into `Items` table rows and
item config table rows, in the format `import_items_to_database.py` reads. The
input file is required.

```
python3 map_json_to_4_3_scheme.py input/items-4-3-9.json
python3 map_json_to_4_3_scheme.py input/items-4-3-9.json --ids-file ids.json
python3 map_json_to_4_3_scheme.py input/items-4-8-6.json
python3 map_json_to_4_3_scheme.py input/items-4-8-6.json --ids 1039 3005
python3 map_json_to_4_3_scheme.py input/items-4-8-6.json --ids-file input/items-4-3-10-1-ids.json --update-schemes-to-input
```

- Without IDs every item of the input file is used. `--ids` and `--ids-file` (a
  JSON list) select items by their 4.3 item ID.
- Always writes to `output/`: `4_3_scheme_items.json` and
  `4_3_scheme_item_configs.json`, for the 4.8.6 file
  `4_3_scheme_items_from_4_8_6.json` and
  `4_3_scheme_item_configs_from_4_8_6.json`.
- `--update-schemes-to-input` also writes the items to
  `input/4_3_scheme_items.json`, `input/4_3_scheme_items_free_shop.json` and
  `input/4_3_scheme_item_configs.json`. **Items that are already there are
  overwritten**, including manual changes to names, prices and stats. Other items
  are not touched.
- `--target items` writes only the items, `--target configs` only the item
  configs. Default: `all`.
- Items that have another ID in 4.8.6 are looked up in
  `input/4_3_to_4_7_item_ids.json` (see below). Items that are not in it are left
  out.
- Prices are not taken from the input: every item gets the default price.
- `--reference-configs` (optional) is a file with the existing config rows. The
  script only reads it to see which row numbers (primary keys) are taken, so that
  new rows do not overwrite existing ones on import. Default
  for 4.8.6 and with `--update-schemes-to-input`:
  `input/4_3_scheme_item_configs.json`. Only set it if the database has newer
  rows than that file.

# 4.3.8 -> 4.8.6 item ID mapping
`create_item_id_mapping.py` writes `output/4_3_to_4_7_item_ids.json`, a dict
keyed by every 4.3.8 item ID (502 client IDs + 14 server-only IDs). Values are
the 4.8.6 item ID, or `null` when the item does not exist in 4.8.6.

```
python3 create_item_id_mapping.py
```

Without arguments the client IDs come from the cached
`output/4_3_8_client_item_ids.json`, which can be older than the client. To read
them from the client and update the mapping that
`map_json_to_4_3_scheme.py` uses:

```
python3 create_item_id_mapping.py --client-path ../uber-client-4-3-8/UberStrike.Unity/Assets/Artwork --output input/4_3_to_4_7_item_ids.json
```

The client must have the items of its branch `feat/items-4-3-10-1` checked out;
otherwise their IDs are missing from the mapping.

Current result: 516 IDs, 450 mapped to a 4.8.6 item ID, 66 missing (`null`).

## Missing 4.8.6 item IDs

| ID | Name | Type | Prefab |
|---|---|---|---|
| 1001 | Handgun | Weapon | HandGun |
| 1021 | Vandalizer | Weapon | Vandalizer |
| 1022 | Mad Splatter | Weapon | MadSplatter |
| 1024 | Enamelator | Weapon | Enamelator |
| 1053 | Black Hair |  |  |
| 1054 | Blue Hair |  |  |
| 1055 | Red Hair |  |  |
| 1085 | Default Goggles |  |  |
| 1094 | Privateer License | Functional |  |
| 1108 | Cap'n Bradford's Hat | Gear | PirateHead1 |
| 1114 | Red Pirate Bandanna | Gear | PirateHead2 |
| 1139 | Mask of Terror | Gear | HockeyMask |
| 1165 | Chibi Boy | Gear | BoyHead |
| 1166 | Chibi Girl | Gear | GirlHead |
| 1184 | UberSanta Claw | Weapon | SantaScythe |
| 1218 | T500 Blue Boots | Gear | Tron_Boots_Blue |
| 1219 | T500 Red Boots | Gear | Tron_Boots_Red |
| 1220 | T500 Yellow Boots | Gear | Tron_Boots_Yellow |
| 1221 | T500 Blue Gloves | Gear | Tron_Gloves_Blue |
| 1222 | T500 Red Gloves | Gear | Tron_Gloves_Red |
| 1223 | T500 Yellow Gloves | Gear | Tron_Gloves_Yellow |
| 1224 | T500 Blue Mask | Gear | Tron_Head_Blue |
| 1225 | T500 Red Mask | Gear | Tron_Head_Red |
| 1226 | T500 Yellow Mask | Gear | Tron_Head_Yellow |
| 1227 | T500 Blue Legs | Gear | Tron_Lowerbody_Blue |
| 1228 | T500 Red Legs | Gear | Tron_Lowerbody_Red |
| 1229 | T500 Yellow Legs | Gear | Tron_Lowerbody_Yellow |
| 1230 | T500 Blue Armor | Gear | Tron_Upperbody_Blue |
| 1231 | T500 Red Armor | Gear | Tron_Upperbody_Red |
| 1232 | T500 Yellow Armor | Gear | Tron_Upperbody_Yellow |
| 1248 | Spring Grenades: 1 |  |  |
| 1249 | Spring Grenades: 8 |  |  |
| 1265 | App License | Functional |  |
| 1331 | Vanquisher Kongregate Edition | Weapon | Vanquisher_Kongregate |
| 1332 | Kongregate Power Armor | Gear | KongregateUpperbody |
| 1333 | Kongregate Power Greaves | Gear | KongregateLowerbody |
| 1334 | Kongregate Cowl | Gear | KongregateHead |
| 1335 | Kongregate Gloves | Gear | KongregateGloves |
| 1336 | Kongregate Spurs | Gear | KongregateBoots |
| 1338 | Kongregate Jacket Advanced | Gear | KongregateJacketAdvanced |
| 1345 | INSTANT HEAL |  |  |
| 1346 | HEAL OVER TIME |  |  |
| 1347 | HEAL AFTER FOCUS |  |  |
| 1349 | Cannon Ammo Buff |  |  |
| 1350 | Armor Buff |  |  |
| 1351 | Default Grenade |  |  |
| 1428 | Spurs of Helios | Gear | Halo_Boots |
| 1432 | Torch of Helios | Gear | Halo_Gloves |
| 1442 | Torch of Ophion Camo | Gear | CamoHalo_M_Gloves |
| 1443 | Spurs of Ophion Camo | Gear | CamoHalo_M_Boots |
| 1448 | Spurs of Helios Camo | Gear | CamoHalo_L_Boots |
| 1449 | Torch of Helios Camo | Gear | CamoHalo_L_Gloves |
| 1458 | Torch of Helios Veteran | Gear | Veteran_Halo_L_Gloves |
| 1459 | Spurs of Helios Veteran | Gear | Veteran_Halo_L_Boots |
| 1460 | Crown of Helios Veteran | Gear | Veteran_Halo_L_Head |
| 1461 | Guard of Helios Veteran | Gear | Veteran_Halo_L_UB |
| 1462 | Axis of Helios Veteran | Gear | Veteran_Halo_L_LB |
| 1463 | Torch of Ophion Veteran | Gear | Veteran_Halo_M_Gloves |
| 1464 | Spurs of Ophion Veteran | Gear | Veteran_Halo_M_Boots |
| 1490 | Spurs of Asteria Veteran | Gear | Halo_Heavy_Boots_Veteran |
| 1491 | Torch of Asteria Veteran | Gear | Halo_Heavy_Gloves_Veteran |
| 1493 | Axis of Asteria Veteran | Gear | Halo_Heavy_LB_Veteran |
| 1494 | Guard of Asteria Veteran | Gear | Halo_Heavy_UB_Veteran |
| 1498 | Spurs of Asteria Camo | Gear | Halo_Heavy_Boots_Camo |
| 1499 | Torch of Asteria Camo | Gear | Halo_Heavy_Gloves_Camo |
| 1503 | Spurs of Asteria | Gear | Halo_Heavy_Boots |

# Procudure
This is the last part of setting up the database.
First part is in uber-server DataAccess.Setup which creates the databases.
It includes .sql files to be executed.
Only if this is successfully finished, this must be executed, which is mainly about
the items.

