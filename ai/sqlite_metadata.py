"""
SQLite Metadata Loader - Reads table metadata from SQLite database instead of CSV files.
Uses table_mapping.json to translate between original names and sanitized table names.
"""

import sqlite3
import json
import os
from typing import Dict, List, Optional


# Load table mapping once at module level
TABLE_MAPPING = {}
REVERSE_MAPPING = {}

def load_table_mapping():
    """Load table name mappings from JSON file."""
    global TABLE_MAPPING, REVERSE_MAPPING

    mapping_file = 'table_mapping.json'
    if os.path.exists(mapping_file):
        with open(mapping_file, 'r') as f:
            TABLE_MAPPING = json.load(f)
            # Create reverse mapping (sanitized -> original)
            REVERSE_MAPPING = {v: k for k, v in TABLE_MAPPING.items()}
    else:
        print(f"Warning: {mapping_file} not found. Run: python scripts/ingest.py --input-dir your_data_folder/")

# Load mappings on import
load_table_mapping()


def get_db_connection(db_path='data.db'):
    """Get a connection to the SQLite database."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    return sqlite3.connect(db_path)


def get_all_table_names(db_path='data.db') -> List[Dict[str, str]]:
    """
    Get all table names from SQLite database with both original and sanitized names.

    Returns:
        List of dicts with 'original_name' and 'sanitized_name' keys
    """
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    # Get all table names from SQLite
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    sanitized_names = [row[0] for row in cursor.fetchall()]

    conn.close()

    # Build result with both names
    result = []
    for sanitized in sanitized_names:
        original = REVERSE_MAPPING.get(sanitized, sanitized)
        result.append({
            'original_name': original,
            'sanitized_name': sanitized
        })

    return result


def get_table_metadata_sqlite(table_identifier: str, db_path='data.db') -> Optional[Dict]:
    """
    Get full metadata for a table from SQLite database.

    Args:
        table_identifier: Either original name or sanitized name
        db_path: Path to SQLite database

    Returns:
        Dict with table metadata including:
        - table_name: original name (for display)
        - sanitized_name: clean name for SQL queries
        - columns: dict of column names and types
        - sample_rows: list of sample data dicts
        - row_count: total number of rows
        - description: human-readable description
    """
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    # Determine sanitized name
    if table_identifier in TABLE_MAPPING:
        # It's an original name
        sanitized_name = TABLE_MAPPING[table_identifier]
        original_name = table_identifier
    elif table_identifier in REVERSE_MAPPING:
        # It's already sanitized
        sanitized_name = table_identifier
        original_name = REVERSE_MAPPING[table_identifier]
    else:
        # Try case-insensitive match
        lower_identifier = table_identifier.lower()
        for orig, san in TABLE_MAPPING.items():
            if orig.lower() == lower_identifier or san.lower() == lower_identifier:
                sanitized_name = san
                original_name = orig
                break
        else:
            print(f"Warning: Table '{table_identifier}' not found in mappings")
            conn.close()
            return None

    try:
        # Get column information
        cursor.execute(f"PRAGMA table_info({sanitized_name})")
        columns_info = cursor.fetchall()

        columns = {}
        for col in columns_info:
            col_name = col[1]  # Column name
            col_type = col[2]  # Column type
            # Map SQLite types to pandas-like types
            if col_type.upper() in ['INTEGER', 'INT']:
                col_type = 'int64'
            elif col_type.upper() in ['REAL', 'FLOAT', 'DOUBLE']:
                col_type = 'float64'
            else:
                col_type = 'object'
            columns[col_name] = col_type

        # Get row count
        cursor.execute(f"SELECT COUNT(*) FROM {sanitized_name}")
        row_count = cursor.fetchone()[0]

        # Get sample rows (first 3)
        cursor.execute(f"SELECT * FROM {sanitized_name} LIMIT 3")
        col_names = [description[0] for description in cursor.description]
        rows = cursor.fetchall()

        sample_rows = []
        for row in rows:
            sample_rows.append(dict(zip(col_names, row)))

        # Generate description from original name
        description = f"Table containing {original_name.replace('_', ' ')} data"

        conn.close()

        return {
            'table_name': original_name,  # Original name for display
            'sanitized_name': sanitized_name,  # Clean name for SQL
            'columns': columns,
            'sample_rows': sample_rows,
            'row_count': row_count,
            'description': description
        }

    except sqlite3.Error as e:
        print(f"Error reading table metadata: {e}")
        conn.close()
        return None


def sanitize_table_name_in_query(sql_query: str) -> str:
    """
    Replace original table names with sanitized names in SQL query.
    Handles quoted and unquoted table names.

    Args:
        sql_query: SQL query with original table names

    Returns:
        SQL query with sanitized table names
    """
    import re

    result = sql_query

    # Sort by length (longest first) to handle substrings correctly
    sorted_mappings = sorted(TABLE_MAPPING.items(), key=lambda x: len(x[0]), reverse=True)

    for original, sanitized in sorted_mappings:
        # Pattern to match table name with various quote styles
        patterns = [
            rf'"{re.escape(original)}"',  # Double quotes
            rf'`{re.escape(original)}`',  # Backticks
            rf'\[{re.escape(original)}\]',  # Square brackets
        ]

        for pattern in patterns:
            # Replace quoted original with sanitized (no quotes needed)
            result = re.sub(pattern, sanitized, result, flags=re.IGNORECASE)

    return result


# Test function
if __name__ == "__main__":
    print("="*60)
    print("SQLite Metadata Loader Test")
    print("="*60)

    # Test 1: Get all table names
    print("\nTest 1: Getting all table names...")
    tables = get_all_table_names()
    print(f"Found {len(tables)} tables")
    print("\nFirst 5 tables:")
    for i, table in enumerate(tables[:5], 1):
        print(f"  {i}. Original: {table['original_name']}")
        print(f"     Sanitized: {table['sanitized_name']}")

    # Test 2: Get metadata for a specific table
    print("\n" + "="*60)
    print("Test 2: Getting metadata for a specific table...")
    test_table = "objects_elements_Objects and Elements - Frames"
    metadata = get_table_metadata_sqlite(test_table)

    if metadata:
        print(f"\nTable: {metadata['table_name']}")
        print(f"Sanitized: {metadata['sanitized_name']}")
        print(f"Columns: {len(metadata['columns'])}")
        print(f"Rows: {metadata['row_count']}")
        print(f"\nColumn names: {', '.join(list(metadata['columns'].keys())[:5])}...")
        print(f"\nSample data (first row):")
        if metadata['sample_rows']:
            for key, value in list(metadata['sample_rows'][0].items())[:5]:
                print(f"  {key}: {value}")

    # Test 3: Sanitize a SQL query
    print("\n" + "="*60)
    print("Test 3: Sanitizing SQL query...")
    test_query = 'SELECT COUNT(*) FROM "objects_elements_Objects and Elements - Frames" WHERE Story = \'Story4\''
    print(f"Original: {test_query}")
    sanitized_query = sanitize_table_name_in_query(test_query)
    print(f"Sanitized: {sanitized_query}")
