"""Convert the 4.3.9 items JSON into database export JSON files.

Reads ``input/items-4-3-9.json`` and writes the two JSON files:

* ``output/4_3_scheme_items.json`` - a JSON array of ``Items`` table
  rows (one object per item, with the shop pricing columns).
* ``output/4_3_scheme_item_configs.json`` - a JSON object keyed by
  config table name (``ItemGearConfig``, ``ItemFunctionalConfig``,
  ``ItemQuickUseConfig``, ``ItemSpecialConfig``, ``ItemWeaponConfig``,
  ``ItemWeaponModConfig``), each value a JSON array of row objects.

The row contents mirror ``main.py``'s ``run_shop_4_3_9()`` SQL seeding
(``create_cmune_sql_config_list`` and ``get_item_configs``), only written to
JSON instead of the database. Primary key columns are numbered sequentially
starting at 1 so the files can be imported with ``import_items_to_database.py``.

Usage:
    python map_json_to_4_3_scheme.py
    python map_json_to_4_3_scheme.py input/items-4-3-9.json
"""

import argparse
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ITEMS_4_3_9_JSON = BASE_DIR / "input/items-4-3-9.json"
OUTPUT_ITEMS_JSON = BASE_DIR / "output/4_3_scheme_items.json"
OUTPUT_CONFIGS_JSON = BASE_DIR / "output/4_3_scheme_item_configs.json"

SKIPPED_KEYS = {"ItemsRecommendationPerMap"}

CONFIG_TABLES = (
    "ItemGearConfig",
    "ItemFunctionalConfig",
    "ItemQuickUseConfig",
    "ItemSpecialConfig",
    "ItemWeaponConfig",
    "ItemWeaponModConfig",
)

PRIMARY_KEY_COLUMNS = {
    "ItemGearConfig": "ItemGearConfigId",
    "ItemFunctionalConfig": "ItemFunctionalConfigId",
    "ItemQuickUseConfig": "ItemQuickUseConfigId",
    "ItemSpecialConfig": "ItemSpecialConfigId",
    "ItemWeaponConfig": "ItemWeaponConfigId",
    "ItemWeaponModConfig": "ItemWeaponModConfigId",
}

WEAPON_CONFIG_FIELDS = (
    "DamageKnockback",
    "DamagePerProjectile",
    "RateOfFire",
    "AccuracySpread",
    "RecoilKickback",
    "StartAmmo",
    "MaxAmmo",
    "MissileTimeToDetonate",
    "MissileForceImpulse",
    "MissileBounciness",
    "SplashRadius",
    "ProjectilesPerShot",
    "ProjectileSpeed",
    "RecoilMovement",
)

QUICK_USE_CONFIG_FIELDS = (
    "UsesPerLife",
    "UsesPerRound",
    "UsesPerGame",
    "CoolDownTime",
    "WarmUpTime",
    "BehaviourType",
)


def load_json(path):
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json(data, path):
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)
        file.write("\n")
    return output_path


def flatten_items(data):
    items = []
    for key, value in data.items():
        if key in SKIPPED_KEYS:
            continue
        if not isinstance(value, list):
            raise ValueError(f"Expected a JSON array for {key!r}.")
        items.extend(value)
    return sorted(items, key=lambda item: item["ID"])


def build_item_row(item):
    # Same defaults as main.py create_cmune_sql_config_list, in the same
    # column order as the exported Items table so diffs line up.
    return {
        "ItemId": int(item["ID"]),
        "Name": item["Name"],
        "Description": item.get("Description") or "",
        "CreditsPerDayShop": 1000,
        "PointsPerDayShop": 1000,
        "TypeId": int(item["ItemType"]),
        "IsForSale": True,
        "AmountRemainingInShop": -1,
        "IsFeatured": False,
        "PurchaseType": 1,
        "PermanentCreditsShop": 100000,
        "IsNew": False,
        "IsPopular": False,
        "ClassId": int(item["ItemClass"]),
        "PackOneAmount": 1,
        "PackTwoAmount": 0,
        "PackThreeAmount": 0,
        "MaximumOwnableAmount": 1,
        "Enable1Day": True,
        "Enable7Days": True,
        "Enable30Days": True,
        "Enable90Days": False,
        "MaximumDurationDays": 30,
        "PermanentPointsShop": 100000,
        "IsDisable": False,
        "CustomProperties": "",
        "IsEnabledInShop": True,
        "CreditsPerDayUnderground": 1000,
        "PermanentCreditsUnderground": 100000,
        "IsEnabledInUnderground": False,
        "AmountRemainingInUnderground": 100000,
        "UsageCount": 0,
    }


def build_gear_config_row(item):
    return {
        "ItemId": int(item["ID"]),
        "LevelRequired": item["LevelLock"],
        "ArmorPoints": item["ArmorPoints"],
        "ArmorAbsorptionPercent": item["ArmorAbsorptionPercent"],
        "ArmorWeight": item["ArmorWeight"],
    }


def build_weapon_config_row(item):
    row = {
        "ItemId": int(item["ID"]),
        "LevelRequired": item["LevelLock"],
    }
    for field in WEAPON_CONFIG_FIELDS:
        row[field] = item[field]
    return row


def build_quick_use_config_row(item):
    row = {
        "ItemId": int(item["ID"]),
        "LevelRequired": item["LevelLock"],
    }
    for field in QUICK_USE_CONFIG_FIELDS:
        row[field] = item[field]
    return row


def build_functional_config_row(item):
    return {
        "ItemId": int(item["ID"]),
        "LevelRequired": item["LevelLock"],
    }


def load_reference_pk_ids(reference_path):
    """Return {table: {ItemId: pk_id}} from a previously exported configs JSON."""
    if not reference_path or not Path(reference_path).exists():
        return {}
    data = load_json(reference_path)
    result = {}
    for table, rows in data.items():
        pk_column = PRIMARY_KEY_COLUMNS.get(table)
        if not pk_column or not isinstance(rows, list):
            continue
        result[table] = {
            row["ItemId"]: row[pk_column]
            for row in rows
            if "ItemId" in row and pk_column in row
        }
    return result


def build_config_tables(items, reference_pk_ids=None):
    reference_pk_ids = reference_pk_ids or {}
    tables = {table: [] for table in CONFIG_TABLES}
    row_builders = {
        "ItemGearConfig": (build_gear_config_row, 3),
        "ItemWeaponConfig": (build_weapon_config_row, 1),
        "ItemQuickUseConfig": (build_quick_use_config_row, 4),
        "ItemFunctionalConfig": (build_functional_config_row, 5),
    }

    for table, (builder, item_type) in row_builders.items():
        rows = [
            builder(item) for item in items if item["ItemType"] == item_type
        ]
        rows.sort(key=lambda row: row["ItemId"])
        pk_column = PRIMARY_KEY_COLUMNS[table]
        reference_ids = reference_pk_ids.get(table, {})

        # Reuse the database's primary key ids so a textual diff only shows
        # real changes; new rows get fresh sequential ids.
        next_id = max(reference_ids.values(), default=0) + 1
        for row in rows:
            item_id = row["ItemId"]
            pk_id = reference_ids.get(item_id)
            if pk_id is None:
                pk_id = next_id
                next_id += 1
            table_row = {pk_column: pk_id}
            table_row.update(row)
            tables[table].append(table_row)

    return tables


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Convert the 4.3.9 items JSON into the 4.3 scheme items and item "
            "configs JSON files."
        )
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(ITEMS_4_3_9_JSON),
        help=(
            "Input items JSON (4.3.9 format). "
            f"Default: {ITEMS_4_3_9_JSON.relative_to(BASE_DIR)}"
        ),
    )
    parser.add_argument(
        "--output-items",
        default=str(OUTPUT_ITEMS_JSON),
        help=(
            "Output Items table JSON. "
            f"Default: {OUTPUT_ITEMS_JSON.relative_to(BASE_DIR)}"
        ),
    )
    parser.add_argument(
        "--output-configs",
        default=str(OUTPUT_CONFIGS_JSON),
        help=(
            "Output item config tables JSON. "
            f"Default: {OUTPUT_CONFIGS_JSON.relative_to(BASE_DIR)}"
        ),
    )
    parser.add_argument(
        "--reference-configs",
        default=None,
        help=(
            "Previously exported configs JSON used to reuse the database "
            "primary key ids so the output diffs cleanly. Default: "
            "output/database_exported_item_configs.json when it exists."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()

    reference_configs = args.reference_configs
    if reference_configs is None:
        default_reference = BASE_DIR / "output/database_exported_item_configs.json"
        if default_reference.exists():
            reference_configs = str(default_reference)

    data = load_json(args.input)
    items = flatten_items(data)

    item_rows = [build_item_row(item) for item in items]
    items_path = write_json(item_rows, args.output_items)

    config_tables = build_config_tables(
        items,
        reference_pk_ids=load_reference_pk_ids(reference_configs),
    )
    configs_path = write_json(config_tables, args.output_configs)

    print(f"Wrote {len(item_rows)} Items rows to {items_path}")
    counts = ", ".join(
        f"{table}={len(rows)}" for table, rows in config_tables.items()
    )
    print(f"Wrote item config tables to {configs_path} ({counts})")
    if reference_configs:
        print(f"Reused primary key ids from {reference_configs}")


if __name__ == "__main__":
    main()
