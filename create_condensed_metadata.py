"""
Script to create a condensed metadata file optimized for LLM system prompts.
This removes sample data and keeps only essential information.
"""

import json
import yaml


def load_config():
    """Load configuration from config.yml"""
    with open('config.yml', 'r') as f:
        return yaml.safe_load(f)


def create_condensed_metadata(full_metadata_path: str, condensed_output_path: str):
    """Create a condensed version of metadata for LLM prompts"""

    # Load full metadata
    with open(full_metadata_path, 'r', encoding='utf-8') as f:
        full_data = json.load(f)

    # Create condensed version
    condensed_tables = []

    for table in full_data['tables']:
        condensed = {
            "table_name": table['table_name'],
            "description": table['description'],
            "columns": list(table['columns'].keys())  # Only column names, no types
        }
        condensed_tables.append(condensed)

    condensed_data = {
        "generated_at": full_data['generated_at'],
        "total_tables": full_data['total_tables'],
        "tables": condensed_tables
    }

    # Save condensed version
    with open(condensed_output_path, 'w', encoding='utf-8') as f:
        json.dump(condensed_data, f, indent=2, ensure_ascii=False)

    # Calculate token savings
    full_size = len(json.dumps(full_data))
    condensed_size = len(json.dumps(condensed_data))
    savings = ((full_size - condensed_size) / full_size) * 100

    print("=" * 60)
    print("CONDENSED METADATA CREATED")
    print("=" * 60)
    print(f"Full metadata size: ~{full_size:,} characters")
    print(f"Condensed size: ~{condensed_size:,} characters")
    print(f"Reduction: ~{savings:.1f}%")
    print(f"\nCondensed metadata saved to: {condensed_output_path}")
    print("=" * 60)


if __name__ == "__main__":
    config = load_config()

    full_path = config['paths']['metadata_output']
    condensed_path = 'table_metadata_condensed.json'

    create_condensed_metadata(full_path, condensed_path)
