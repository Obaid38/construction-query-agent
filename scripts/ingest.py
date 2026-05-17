"""
ingest.py — Convert a folder of CSV or Excel files into a SQLite database.

Usage:
    python scripts/ingest.py --input-dir path/to/your/files
    python scripts/ingest.py --input-dir path/to/your/files --db-path my_data.db

What it does:
    1. Reads every .csv file in the input folder.
    2. Reads every .xlsx / .xls file — each worksheet becomes a separate table.
    3. Sanitizes table names (spaces / special chars → underscores).
    4. Writes all tables to a SQLite database.
    5. Writes table_mapping.json  (original name → sanitized name).

After running this script:
    python generate_metadata.py          # LLM generates table descriptions
    python create_condensed_metadata.py  # Condenses metadata for the router LLM
    python app.py                        # Start the query server
"""

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------------------
# Name sanitization
# ---------------------------------------------------------------------------

def sanitize_name(name: str) -> str:
    """Convert a display name to a safe SQLite table name."""
    s = name.lower()
    s = re.sub(r'[^a-z0-9_]', '_', s)   # replace anything not alphanumeric/underscore
    s = re.sub(r'_+', '_', s)            # collapse repeated underscores
    s = s.strip('_')
    # SQLite table names cannot start with a digit
    if s and s[0].isdigit():
        s = 't_' + s
    return s or 'unnamed_table'


def unique_name(base: str, seen: set) -> str:
    """Append _2, _3 … until the name is unique in `seen`."""
    name = base
    counter = 2
    while name in seen:
        name = f"{base}_{counter}"
        counter += 1
    seen.add(name)
    return name


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

def read_csv(path: Path) -> list[tuple[str, pd.DataFrame]]:
    """Return [(original_name, dataframe)] for a CSV file."""
    df = pd.read_csv(path, encoding='utf-8-sig')
    return [(path.stem, df)]


def read_excel(path: Path) -> list[tuple[str, pd.DataFrame]]:
    """Return [(original_name, dataframe)] for each sheet in an Excel file."""
    xl = pd.ExcelFile(path)
    results = []
    for sheet in xl.sheet_names:
        df = xl.parse(sheet)
        # name = "filename_sheetname" so tables stay unique across files
        original = f"{path.stem}_{sheet}" if len(xl.sheet_names) > 1 else path.stem
        results.append((original, df))
    return results


# ---------------------------------------------------------------------------
# Main ingest logic
# ---------------------------------------------------------------------------

def ingest(input_dir: Path, db_path: Path, mapping_path: Path) -> None:
    print("=" * 60)
    print("NL2SQL Structural Agent — Data Ingest")
    print("=" * 60)
    print(f"\nInput  : {input_dir}")
    print(f"DB     : {db_path}")
    print(f"Mapping: {mapping_path}\n")

    # Collect all (original_name, dataframe) pairs
    pairs: list[tuple[str, pd.DataFrame]] = []
    csv_files = sorted(input_dir.glob('**/*.csv'))
    excel_files = sorted(input_dir.glob('**/*.xlsx')) + sorted(input_dir.glob('**/*.xls'))

    print(f"Found {len(csv_files)} CSV file(s) and {len(excel_files)} Excel file(s).")

    for f in csv_files:
        try:
            pairs.extend(read_csv(f))
        except Exception as e:
            print(f"  [SKIP] {f.name}: {e}")

    for f in excel_files:
        try:
            pairs.extend(read_excel(f))
        except Exception as e:
            print(f"  [SKIP] {f.name}: {e}")

    if not pairs:
        print("\nNo data files found. Nothing to do.")
        sys.exit(1)

    # Build sanitized names — ensure uniqueness
    seen_sanitized: set = set()
    table_mapping: dict = {}   # original_name → sanitized_name

    for original, _ in pairs:
        base = sanitize_name(original)
        sanitized = unique_name(base, seen_sanitized)
        table_mapping[original] = sanitized

    # Write to SQLite
    conn = sqlite3.connect(db_path)
    loaded = 0
    failed = 0

    print(f"\nLoading {len(pairs)} table(s) into {db_path.name}...\n")
    for original, df in pairs:
        sanitized = table_mapping[original]
        try:
            df.to_sql(sanitized, conn, if_exists='replace', index=False)
            print(f"  [OK]   {original!r:60s} → {sanitized}")
            loaded += 1
        except Exception as e:
            print(f"  [FAIL] {original!r}: {e}")
            failed += 1

    conn.close()

    # Write mapping file
    with open(mapping_path, 'w', encoding='utf-8') as f:
        json.dump(table_mapping, f, indent=2, ensure_ascii=False)

    print(f"\n{'=' * 60}")
    print("DONE")
    print(f"  Tables loaded : {loaded}")
    print(f"  Tables failed : {failed}")
    print(f"  Mapping saved : {mapping_path}")
    print(f"\nNext steps:")
    print(f"  1. python generate_metadata.py          # generate LLM descriptions")
    print(f"  2. python create_condensed_metadata.py  # condense for router LLM")
    print(f"  3. python app.py                        # start query server")
    print("=" * 60)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description='Ingest CSV/Excel files into SQLite for NL2SQL Structural Agent.'
    )
    parser.add_argument(
        '--input-dir', required=True, type=Path,
        help='Folder containing .csv / .xlsx / .xls files'
    )
    parser.add_argument(
        '--db-path', default='data.db', type=Path,
        help='Output SQLite database path (default: data.db)'
    )
    parser.add_argument(
        '--mapping-output', default='table_mapping.json', type=Path,
        help='Output mapping JSON path (default: table_mapping.json)'
    )
    args = parser.parse_args()

    if not args.input_dir.is_dir():
        print(f"ERROR: --input-dir '{args.input_dir}' is not a directory.")
        sys.exit(1)

    ingest(args.input_dir, args.db_path, args.mapping_output)


if __name__ == '__main__':
    main()
