"""Build a complete 4.3.8 -> 4.8.6 item ID mapping JSON.

The left side contains every 4.3.8 item ID: all 365 client item IDs
(extracted from the uber-client-4-3-8 prefabs plus the 4 hardcoded
functional items) and the 14 server-only IDs from ``input/items-4-3-8.txt``.

Values are 4.8.6 item IDs resolved in this order:

1. exact name match against ``input/items-4-8-6.json`` (same logic as
   ``main.py``, using the ``items-4-3-8.txt`` display names),
2. client prefab name match against the 4.8.6 ``PrefabName`` fields,
3. exact name match using the ``input/items-4-3-9.json`` shop names,
4. overrides from ``input/manual-item-mappings.json`` and ``RENAMED_MAPPINGS``.

Items that do not exist in 4.8.6 map to ``null`` (JSON None).

Usage:
    python create_item_id_mapping.py
    python create_item_id_mapping.py --output output/4_3_to_4_7_item_ids.json
"""

import argparse
import json
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ITEMS_4_3_8_TXT = BASE_DIR / "input/items-4-3-8.txt"
ITEMS_4_3_9_JSON = BASE_DIR / "input/items-4-3-9.json"
ITEMS_4_8_6_JSON = BASE_DIR / "input/items-4-8-6.json"
MANUAL_MAPPINGS_JSON = BASE_DIR / "input/manual-item-mappings.json"
CLIENT_ITEMS_JSON = BASE_DIR / "output/4_3_8_client_item_ids.json"
OUTPUT_JSON = BASE_DIR / "output/4_3_to_4_7_item_ids.json"

# The 4.3.8 client defines these functional items in code (no prefab).
FUNCTIONAL_ITEM_IDS = {1094, 1234, 1265, 1294}

# Fallback location used to extract client item IDs when
# output/4_3_8_client_item_ids.json does not exist (or when --client-path
# points somewhere else).
DEFAULT_CLIENT_ARTWORK_DIR = (
    BASE_DIR.parent / "uber-client-4-3-8" / "UberStrike.Unity/Assets/Artwork"
)

PREFAB_ITEM_ID_PATTERN = re.compile(
    r"^\s+_itemId:\s*(-?\d+)\s*$", re.MULTILINE
)

# 4.3.8 items whose name changed in 4.8.6 (same item, verified by prefab or
# by the 4.3.9 shop names). Everything else that has no exact name or manual
# mapping is not present in 4.8.6 and maps to None.
RENAMED_MAPPINGS = {
    # Default set renamed.
    "1084": 1084,  # Default Hair -> Default Head
    "1087": 1087,  # Jacket of Boredom -> Default UpperBody
    "1088": 1088,  # Trousers of Tedium -> Default LowerBody
    "1089": 1089,  # Ordinary Boots -> Default Boots
    # CT set renamed to Counter-Terrorist.
    "1383": 1029,
    "1385": 1027,
    "1387": 1028,
    "1388": 1026,
    "1389": 1033,
    "1390": 1032,
    "1392": 1034,
    "1393": 1036,
    "1394": 1035,
    "1395": 1030,
    # Terrorist pants renamed.
    "1400": 1278,
    "1401": 1280,
    "1402": 1281,
    "1403": 1282,
    "1416": 1283,
    # Misc renames (same prefab).
    "1118": 1142,  # The Jeans of Manliness -> Jeans of Manlines
    "1138": 1227,  # The White Skull -> The Bonehead
    "1213": 1187,  # South Korea Mask -> Korea Mask
    "1311": 121,   # The Love Gun -> The Lovewalking Gun
    "1312": 6,     # Mythic Edge Dragon Edition -> Mythic Edge
    "1337": 1031,  # Kongregate Jacket Basic -> Kongregate Jacket
    "1359": 20,    # UZI "Normal" -> UZI [Black]
}

LINE_PATTERN = re.compile(
    r'\s*\{\s*(\d+)\s*,\s*"((?:[^"\\]|\\.)*)"\s*\},?'
)


def load_4_3_8_items(path):
    items = {}
    with Path(path).open("r", encoding="utf-8") as file:
        for line in file:
            match = LINE_PATTERN.match(line)
            if not match:
                raise ValueError(f"Could not parse line in {path}: {line!r}")
            item_id, raw_name = match.groups()
            items[item_id] = bytes(raw_name, "utf-8").decode("unicode_escape")
    return items


def load_json(path):
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)


def flatten_4_8_6_items(data):
    items = []
    for value in data.values():
        if isinstance(value, list):
            items.extend(value)
    return items


def load_items_4_3_9(data):
    items = {}
    for value in data.values():
        if isinstance(value, list):
            for item in value:
                items[str(item["ID"])] = item
    return items


def prefab_stem(prefab):
    if not prefab:
        return ""
    return prefab.split("/")[-1].replace(".prefab", "").lower()


def extract_client_items_from_client(artwork_dir):
    artwork_path = Path(artwork_dir)
    if not artwork_path.is_dir():
        raise ValueError(f"Client artwork directory not found: {artwork_path}")

    prefab_ids = {}
    for prefab_file in sorted(artwork_path.rglob("*.prefab")):
        text = prefab_file.read_text(encoding="utf-8-sig")
        match = PREFAB_ITEM_ID_PATTERN.search(text)
        if not match:
            continue
        item_id = int(match.group(1))
        if item_id > 0:
            prefab_ids[str(item_id)] = str(
                prefab_file.relative_to(artwork_path)
            ).replace("\\", "/")

    client_items = {}
    for item_id, prefab in prefab_ids.items():
        client_items[item_id] = {"Prefab": prefab}
    for item_id in FUNCTIONAL_ITEM_IDS:
        client_items.setdefault(str(item_id), {"Prefab": None})
    return client_items


def load_client_items(items_4_3_8, items_4_3_9, client_path=None):
    if client_path:
        client_items = extract_client_items_from_client(client_path)
    elif CLIENT_ITEMS_JSON.exists():
        client_items = load_json(CLIENT_ITEMS_JSON)
        for item_id, info in client_items.items():
            info.setdefault("Prefab", None)
    else:
        client_items = extract_client_items_from_client(
            DEFAULT_CLIENT_ARTWORK_DIR
        )

    for item_id, info in client_items.items():
        info["Name"] = (
            items_4_3_9.get(item_id, {}).get("Name")
            or items_4_3_8.get(item_id, "")
        )
    return client_items


def build_mapping(
    items_4_3_8,
    items_4_8_6,
    manual_mappings,
    client_items,
    items_4_3_9,
):
    valid_4_8_6_ids = {item["ID"] for item in items_4_8_6}

    all_ids = set(client_items) | set(items_4_3_8)

    unknown_manual_keys = sorted(set(manual_mappings) - all_ids, key=int)
    if unknown_manual_keys:
        raise ValueError(
            "Manual mappings contain 4.3 IDs not present in the client or "
            "items-4-3-8.txt: " + ", ".join(unknown_manual_keys)
        )
    invalid_manual_values = sorted(
        {
            item_id
            for item_id in manual_mappings.values()
            if item_id not in valid_4_8_6_ids
        }
    )
    if invalid_manual_values:
        raise ValueError(
            "Manual mappings contain IDs not present in items-4-8-6.json: "
            + ", ".join(map(str, invalid_manual_values))
        )

    # Same behavior as main.py: exact name matching, later matches win.
    name_to_4_8_6_id = {}
    for item in items_4_8_6:
        name_to_4_8_6_id[item["Name"]] = item["ID"]

    prefab_to_4_8_6_id = {}
    for item in items_4_8_6:
        prefab = prefab_stem(item.get("PrefabName"))
        if prefab and prefab not in prefab_to_4_8_6_id:
            prefab_to_4_8_6_id[prefab] = item["ID"]

    mapping = {}
    for item_id_4_3_8 in sorted(all_ids, key=int):
        # 1. Exact name match with the 4.3.8 display name.
        name_4_3_8 = items_4_3_8.get(item_id_4_3_8)
        if name_4_3_8 in name_to_4_8_6_id:
            mapping[item_id_4_3_8] = name_to_4_8_6_id[name_4_3_8]
            continue

        # 2. Prefab match for client items.
        prefab = prefab_stem(client_items.get(item_id_4_3_8, {}).get("Prefab"))
        if prefab in prefab_to_4_8_6_id:
            mapping[item_id_4_3_8] = prefab_to_4_8_6_id[prefab]
            continue

        # 3. Exact name match with the 4.3.9 shop name.
        name_4_3_9 = items_4_3_9.get(item_id_4_3_8, {}).get("Name")
        if name_4_3_9 in name_to_4_8_6_id:
            mapping[item_id_4_3_8] = name_to_4_8_6_id[name_4_3_9]
            continue

        mapping[item_id_4_3_8] = None

    # Manual mappings override automatic matches, same as main.py.
    mapping.update(manual_mappings)

    # Renamed items resolve to their new 4.8.6 ID.
    for item_id_4_3_8, item_id_4_8_6 in RENAMED_MAPPINGS.items():
        if item_id_4_8_6 not in valid_4_8_6_ids:
            raise ValueError(
                f"RENAMED_MAPPINGS value {item_id_4_8_6} for "
                f"{item_id_4_3_8} is not a 4.8.6 item ID."
            )
        if item_id_4_3_8 not in all_ids:
            raise ValueError(
                f"RENAMED_MAPPINGS key {item_id_4_3_8} is not a 4.3.8 item ID."
            )
        mapping[item_id_4_3_8] = item_id_4_8_6

    return {
        item_id: mapping[item_id]
        for item_id in sorted(mapping, key=int)
    }


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Create a complete 4.3.8 -> 4.8.6 item ID mapping JSON object."
        )
    )
    parser.add_argument(
        "--client-path",
        default=None,
        help=(
            "Uber client Assets/Artwork directory used to extract the 4.3.8 "
            "item IDs (bypasses the cached "
            f"{CLIENT_ITEMS_JSON.relative_to(BASE_DIR)}). Default: "
            f"{DEFAULT_CLIENT_ARTWORK_DIR}"
        ),
    )
    parser.add_argument(
        "--output",
        default=str(OUTPUT_JSON),
        help=f"Output JSON path. Default: {OUTPUT_JSON.relative_to(BASE_DIR)}",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    items_4_3_8 = load_4_3_8_items(ITEMS_4_3_8_TXT)
    items_4_3_9 = load_items_4_3_9(load_json(ITEMS_4_3_9_JSON))
    items_4_8_6 = flatten_4_8_6_items(load_json(ITEMS_4_8_6_JSON))
    manual_mappings = load_json(MANUAL_MAPPINGS_JSON)
    client_items = load_client_items(
        items_4_3_8, items_4_3_9, client_path=args.client_path
    )

    mapping = build_mapping(
        items_4_3_8,
        items_4_8_6,
        manual_mappings,
        client_items,
        items_4_3_9,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(mapping, file, indent=4, ensure_ascii=False)
        file.write("\n")

    mapped = sum(1 for value in mapping.values() if value is not None)
    missing = len(mapping) - mapped
    print(
        f"Wrote {len(mapping)} item ID mappings to {output_path} "
        f"({mapped} mapped to a 4.8.6 item ID, {missing} set to None)."
    )


if __name__ == "__main__":
    main()
