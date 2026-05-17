"""
Script to generate metadata for all CSV tables in the configured input folder.
Extracts table name, columns, data types, sample rows, and generates descriptions using the LLM.
"""

import os
import json
import yaml
import pandas as pd
from pathlib import Path
from typing import Dict, List, Any
import requests
import time


def load_config() -> dict:
    """Load configuration from config.yml"""
    with open('config.yml', 'r') as f:
        return yaml.safe_load(f)


def get_csv_files(csv_folder: str) -> List[Path]:
    """Get all CSV files from the input folder"""
    csv_path = Path(csv_folder)
    csv_files = list(csv_path.glob('**/*.csv'))
    print(f"Found {len(csv_files)} CSV files")
    return csv_files


def infer_column_types(df: pd.DataFrame) -> Dict[str, str]:
    """Infer and return column data types in a readable format"""
    type_mapping = {
        'int64': 'integer',
        'float64': 'float',
        'object': 'text',
        'bool': 'boolean',
        'datetime64[ns]': 'datetime'
    }

    column_types = {}
    for col in df.columns:
        dtype = str(df[col].dtype)
        column_types[col] = type_mapping.get(dtype, dtype)

    return column_types


def get_sample_rows(df: pd.DataFrame, n: int = 3) -> List[Dict]:
    """Get first n rows as list of dictionaries"""
    # Handle case where df has fewer rows than requested
    n = min(n, len(df))
    if n == 0:
        return []

    # Convert to dict and handle NaN values
    sample = df.head(n).to_dict('records')

    # Replace NaN with None for JSON serialization
    for row in sample:
        for key, value in row.items():
            if pd.isna(value):
                row[key] = None

    return sample


def generate_table_description(table_name: str, columns: List[str], sample_data: List[Dict], config: dict) -> str:
    """Use Grok API to generate a brief description of the table"""

    # Prepare prompt for Grok
    prompt = f"""You are analyzing a structured database table.

Table name: {table_name}
Columns: {', '.join(columns[:10])}{'...' if len(columns) > 10 else ''}

Sample data (first row):
{json.dumps(sample_data[0] if sample_data else {}, indent=2)}

Write a single concise sentence (max 20 words) describing what this table contains, unique name or keyword and and its purpose in structural analysis.
Only output the description, nothing else."""

    try:
        # Call Grok API
        response = requests.post(
            f"{config['grok']['base_url']}/chat/completions",
            headers={
                "Authorization": f"Bearer {config['grok']['api_key']}",
                "Content-Type": "application/json"
            },
            json={
                "model": config['grok']['model'],
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "max_tokens": config['metadata']['max_description_tokens'],
                "temperature": 0.3
            },
            timeout=30
        )

        response.raise_for_status()
        description = response.json()['choices'][0]['message']['content'].strip()
        return description

    except Exception as e:
        print(f"  Warning: Failed to generate description for {table_name}: {str(e)}")
        return "Description generation failed - table contains structural engineering data"


def process_csv_file(csv_path: Path, config: dict) -> Dict[str, Any]:
    """Process a single CSV file and extract metadata"""

    try:
        # Read CSV
        df = pd.read_csv(csv_path, encoding='utf-8-sig')  # utf-8-sig handles BOM

        # Extract table name from filename
        table_name = csv_path.stem  # Filename without extension

        # Get column information
        column_types = infer_column_types(df)

        # Get sample rows
        sample_rows = get_sample_rows(df, config['metadata']['sample_rows'])

        # Generate description using Grok
        print(f"  Generating description for: {table_name}")
        description = generate_table_description(
            table_name,
            list(df.columns),
            sample_rows,
            config
        )

        # Compile metadata
        metadata = {
            "table_name": table_name,
            "file_path": str(csv_path),
            "description": description,
            "row_count": len(df),
            "columns": column_types,
            "sample_rows": sample_rows
        }

        return metadata

    except Exception as e:
        print(f"  Error processing {csv_path}: {str(e)}")
        return None


def main():
    """Main function to generate metadata for all CSV files"""

    print("=" * 60)
    print("CSV Metadata Generator")
    print("=" * 60)

    # Load configuration
    print("\n1. Loading configuration...")
    config = load_config()

    # Validate API key
    if config['grok']['api_key'] == "YOUR_GROK_API_KEY_HERE":
        print("\nERROR: Please set your Grok API key in config.yml")
        return

    # Get all CSV files
    print("\n2. Scanning for CSV files...")
    csv_files = get_csv_files(config['paths']['csv_folder'])

    if not csv_files:
        print("No CSV files found!")
        return

    # Load existing metadata if available
    output_path = config['paths']['metadata_output']
    existing_metadata = []
    existing_table_names = set()

    if os.path.exists(output_path):
        print(f"\n   Found existing metadata file: {output_path}")
        with open(output_path, 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
            existing_metadata = existing_data.get('tables', [])
            existing_table_names = {table['table_name'] for table in existing_metadata}
            print(f"   Loaded {len(existing_metadata)} existing tables")

    # Filter out already processed CSV files
    csv_files_to_process = []
    skipped_count = 0

    for csv_file in csv_files:
        table_name = csv_file.stem
        if table_name in existing_table_names:
            skipped_count += 1
        else:
            csv_files_to_process.append(csv_file)

    if skipped_count > 0:
        print(f"   Skipping {skipped_count} already processed tables")

    # Apply test mode limit if set (after filtering existing)
    test_limit = config['metadata'].get('test_mode_limit', None)
    original_to_process = len(csv_files_to_process)

    if test_limit and test_limit > 0:
        csv_files_to_process = csv_files_to_process[:test_limit]
        print(f"\n   TEST MODE: Processing {len(csv_files_to_process)} of {original_to_process} new tables")

    if not csv_files_to_process:
        print("\n   No new tables to process! All tables already exist in metadata.")
        return

    # Process each CSV file
    print(f"\n3. Processing {len(csv_files_to_process)} new CSV files...")
    print("   (This will make API calls - may take a few minutes)\n")

    all_metadata = existing_metadata.copy()  # Start with existing metadata
    failed_files = []
    new_tables_processed = 0

    for i, csv_file in enumerate(csv_files_to_process, 1):
        print(f"[{i}/{len(csv_files_to_process)}] Processing: {csv_file.name}")

        metadata = process_csv_file(csv_file, config)

        if metadata:
            all_metadata.append(metadata)
            new_tables_processed += 1
        else:
            failed_files.append(str(csv_file))

        # Small delay to avoid rate limiting
        if i < len(csv_files_to_process):  # Don't delay after last file
            time.sleep(0.5)

    # Save metadata to JSON
    print(f"\n4. Saving metadata to {config['paths']['metadata_output']}...")
    output_path = config['paths']['metadata_output']

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump({
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_tables": len(all_metadata),
            "tables": all_metadata
        }, f, indent=2, ensure_ascii=False)

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"New tables processed: {new_tables_processed}")
    print(f"Existing tables: {len(existing_metadata)}")
    print(f"Total tables in metadata: {len(all_metadata)}")
    print(f"Failed: {len(failed_files)} tables")
    if failed_files:
        print("\nFailed files:")
        for f in failed_files:
            print(f"  - {f}")
    if skipped_count > 0:
        print(f"\nSkipped {skipped_count} already processed tables")
    print(f"\nMetadata saved to: {output_path}")
    if test_limit and test_limit > 0 and original_to_process > len(csv_files_to_process):
        print(f"\nTEST MODE: Processed {len(csv_files_to_process)} of {original_to_process} new tables")
        print(f"To process ALL remaining tables, set test_mode_limit to null in config.yml")
    print("=" * 60)


if __name__ == "__main__":
    main()
