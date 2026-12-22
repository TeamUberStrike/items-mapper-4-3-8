"""Convert the 4.3.9 items JSON, or selected 4.8.6 items, into database export
JSON files.

Reads the given items JSON and writes the two JSON files:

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

With ``--ids`` and/or ``--ids-file`` (a JSON list) only those items are
generated. The input must then be the 4.8.6 items JSON, and they are written to
``output/4_3_scheme_items_from_4_8_6.json`` and
``output/4_3_scheme_item_configs_from_4_8_6.json``. The ids are 4.3 item ids.
Some items have another id in 4.8.6, because 4.3 already uses that id for
something else; ``input/4_3_to_4_7_item_ids.json`` maps those. The 4.8.6 prices
are not used. Stats are copied, except where 4.3 stores a field differently
(see ``to_4_3_item``). ``--update-schemes-to-input`` also adds the rows to the
complete 4.3 files in ``input/``.

Usage:
    python map_json_to_4_3_scheme.py input/items-4-3-9.json
    python map_json_to_4_3_scheme.py input/items-4-8-6.json --ids 1039 3005
    python map_json_to_4_3_scheme.py input/items-4-8-6.json --ids-file input/items-4-3-10-1-ids.json --update-schemes-to-input
"""

import argparse
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_ITEMS_JSON = BASE_DIR / "output/4_3_scheme_items.json"
OUTPUT_CONFIGS_JSON = BASE_DIR / "output/4_3_scheme_item_configs.json"

# Used when item ids are given.
ID_MAPPING_JSON = BASE_DIR / "input/4_3_to_4_7_item_ids.json"
PRICED_ITEMS_JSON = BASE_DIR / "input/4_3_scheme_items.json"
FREE_SHOP_ITEMS_JSON = BASE_DIR / "input/4_3_scheme_items_free_shop.json"
INPUT_CONFIGS_JSON = BASE_DIR / "input/4_3_scheme_item_configs.json"
SELECTED_ITEMS_JSON = BASE_DIR / "output/4_3_scheme_items_from_4_8_6.json"
SELECTED_CONFIGS_JSON = (
    BASE_DIR / "output/4_3_scheme_item_configs_from_4_8_6.json"
)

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


WEAPON_TYPE = 1
GEAR_TYPE = 3

# Handguns in 4.3 (4.8.6 ids); 4.8.6 lists them as machine guns or shotguns.
HANDGUN_CLASS = 2
HANDGUN_IDS_4_8_6 = {
    123, 124, 125, 126, 128, 130, 131, 132, 134, 137, 138, 139,
    140, 142, 147, 151, 152,
}

# Melee, handgun, machine gun, shotgun, sniper rifle: no projectile.
HITSCAN_CLASSES = {1, 2, 3, 4, 5}
CANNON_CLASS = 6
CANNON_TIME_TO_DETONATE = 50000

# How input/4_3_scheme_items.json differs from the free shop for weapons and
# gear that have no price of their own.
PRICED_ITEM_COLUMNS = {"PurchaseType": 0, "Enable30Days": False}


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


def load_ids_file(path):
    data = load_json(path)
    if not isinstance(data, list) or any(type(i) is not int for i in data):
        raise ValueError(f"{path}: expected a JSON list of item ids.")
    return data


def check_ids(item_ids, id_mapping, source_items, existing_names):
    """Raise ValueError listing every id that cannot be generated."""
    problems = []
    seen = set()
    for item_id in item_ids:
        source_id = id_mapping.get(item_id, item_id)
        if item_id in seen:
            problems.append(f"{item_id}: given more than once")
        elif item_id in existing_names:
            problems.append(
                f"{item_id}: already a 4.3 item ({existing_names[item_id]})"
            )
        elif source_id not in source_items:
            problems.append(f"{item_id}: no 4.8.6 item with id {source_id}")
        seen.add(item_id)
    if problems:
        raise ValueError("\n".join(problems))


def to_4_3_item(source, item_id):
    """Return the 4.8.6 item with its 4.3 id and 4.3 field conventions."""
    item = dict(source)
    item["ID"] = item_id
    if source["ID"] in HANDGUN_IDS_4_8_6:
        item["ItemClass"] = HANDGUN_CLASS

    if item["ItemType"] == GEAR_TYPE:
        # Not in 4.8.6; 0 for all gear in 4.3.
        item.setdefault("ArmorAbsorptionPercent", 0)
    elif item["ItemType"] == WEAPON_TYPE:
        if item["ItemClass"] in HITSCAN_CLASSES:
            # 1 in 4.8.6, 0 in 4.3.
            item["ProjectileSpeed"] = 0
        elif (
            item["ItemClass"] == CANNON_CLASS
            and not item["MissileTimeToDetonate"]
        ):
            # 0 in 4.8.6, 50000 for all cannons in 4.3.
            item["MissileTimeToDetonate"] = CANNON_TIME_TO_DETONATE
    return item


def add_rows(rows, new_rows):
    """Return the rows with the new ones added, ordered by ItemId."""
    clashes = {r["ItemId"] for r in rows} & {r["ItemId"] for r in new_rows}
    if clashes:
        raise ValueError(f"Already in the 4.3 files: {sorted(clashes)}")
    return sorted(rows + new_rows, key=lambda row: row["ItemId"])


def update_schemes_to_input(item_rows, config_tables):
    """Add the new rows to the complete 4.3 files."""
    priced_rows = [{**row, **PRICED_ITEM_COLUMNS} for row in item_rows]
    # Build everything first, so that a clash leaves all files unchanged.
    updated = {
        PRICED_ITEMS_JSON: add_rows(load_json(PRICED_ITEMS_JSON), priced_rows),
        FREE_SHOP_ITEMS_JSON: add_rows(
            load_json(FREE_SHOP_ITEMS_JSON), item_rows
        ),
        INPUT_CONFIGS_JSON: {
            table: add_rows(rows, config_tables[table])
            for table, rows in load_json(INPUT_CONFIGS_JSON).items()
        },
    }
    for path, data in updated.items():
        print(f"Updated {write_json(data, path)}")


def select_items(item_ids, input_path):
    """Return the 4.8.6 items for the 4.3 ids, converted to 4.3."""
    source_items = {
        item["ID"]: item for item in flatten_items(load_json(input_path))
    }
    existing_names = {
        row["ItemId"]: row["Name"] for row in load_json(FREE_SHOP_ITEMS_JSON)
    }
    id_mapping = {
        int(item_id): source_id
        for item_id, source_id in load_json(ID_MAPPING_JSON).items()
    }
    check_ids(item_ids, id_mapping, source_items, existing_names)
    return [
        to_4_3_item(source_items[id_mapping.get(item_id, item_id)], item_id)
        for item_id in sorted(item_ids)
    ]


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Convert the 4.3.9 items JSON, or selected 4.8.6 items, into the "
            "4.3 scheme items and item configs JSON files."
        )
    )
    parser.add_argument(
        "input",
        help=(
            "Input items JSON: 4.3.9 format, or 4.8.6 format with --ids or "
            "--ids-file."
        ),
    )
    parser.add_argument(
        "--ids",
        nargs="+",
        type=int,
        default=[],
        metavar="ID",
        help="Generate only these 4.3 item ids, from the 4.8.6 items JSON.",
    )
    parser.add_argument(
        "--ids-file", help="Like --ids, read from a JSON list."
    )
    parser.add_argument(
        "--update-schemes-to-input",
        action="store_true",
        help=(
            "With item ids: also add the rows to "
            f"{PRICED_ITEMS_JSON.relative_to(BASE_DIR)}, "
            f"{FREE_SHOP_ITEMS_JSON.relative_to(BASE_DIR)} and "
            f"{INPUT_CONFIGS_JSON.relative_to(BASE_DIR)}."
        ),
    )
    parser.add_argument(
        "--output-items",
        default=None,
        help=(
            "Output Items table JSON. "
            f"Default: {OUTPUT_ITEMS_JSON.relative_to(BASE_DIR)}, with item ids "
            f"{SELECTED_ITEMS_JSON.relative_to(BASE_DIR)}"
        ),
    )
    parser.add_argument(
        "--output-configs",
        default=None,
        help=(
            "Output item config tables JSON. "
            f"Default: {OUTPUT_CONFIGS_JSON.relative_to(BASE_DIR)}, with item ids "
            f"{SELECTED_CONFIGS_JSON.relative_to(BASE_DIR)}"
        ),
    )
    parser.add_argument(
        "--reference-configs",
        default=None,
        help=(
            "Previously exported configs JSON used to reuse the database "
            "primary key ids so the output diffs cleanly. Default: "
            "output/database_exported_item_configs.json when it exists, with "
            "item ids input/4_3_scheme_item_configs.json. It must be as new "
            "as the database, because the import overwrites rows that have "
            "the same primary key."
        ),
    )
    args = parser.parse_args()
    if args.update_schemes_to_input and not (args.ids or args.ids_file):
        parser.error("--update-schemes-to-input needs --ids or --ids-file")
    return args


def main():
    args = parse_args()
    selected = bool(args.ids or args.ids_file)

    reference_configs = args.reference_configs
    if reference_configs is None:
        default_reference = (
            INPUT_CONFIGS_JSON
            if selected
            else BASE_DIR / "output/database_exported_item_configs.json"
        )
        if default_reference.exists():
            reference_configs = str(default_reference)

    if selected:
        try:
            item_ids = list(args.ids)
            if args.ids_file:
                item_ids += load_ids_file(args.ids_file)
            items = select_items(item_ids, args.input)
        except ValueError as exc:
            sys.exit(f"Nothing written:\n{exc}")
    else:
        items = flatten_items(load_json(args.input))

    item_rows = [build_item_row(item) for item in items]
    items_path = write_json(
        item_rows,
        args.output_items
        or (SELECTED_ITEMS_JSON if selected else OUTPUT_ITEMS_JSON),
    )

    config_tables = build_config_tables(
        items,
        reference_pk_ids=load_reference_pk_ids(reference_configs),
    )
    configs_path = write_json(
        config_tables,
        args.output_configs
        or (SELECTED_CONFIGS_JSON if selected else OUTPUT_CONFIGS_JSON),
    )

    print(f"Wrote {len(item_rows)} Items rows to {items_path}")
    counts = ", ".join(
        f"{table}={len(rows)}" for table, rows in config_tables.items()
    )
    print(f"Wrote item config tables to {configs_path} ({counts})")
    if reference_configs:
        print(f"Reused primary key ids from {reference_configs}")

    if args.update_schemes_to_input:
        try:
            update_schemes_to_input(item_rows, config_tables)
        except ValueError as exc:
            sys.exit(f"4.3 files not updated: {exc}")


if __name__ == "__main__":
    main()
