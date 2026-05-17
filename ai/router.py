"""
Router LLM - First LLM call that analyzes user query and selects the appropriate table.
"""

import json
import os
import yaml
import requests
from typing import Optional, Dict


def load_config() -> dict:
    with open('config.yml', 'r') as f:
        cfg = yaml.safe_load(f)
    # Prefer env var over config file value so the key is never committed
    env_key = os.environ.get('GROK_API_KEY', '')
    if env_key:
        cfg['grok']['api_key'] = env_key
    return cfg


def load_prompts() -> dict:
    with open('config/prompts.yml', 'r') as f:
        return yaml.safe_load(f)


def load_condensed_metadata(config: dict) -> dict:
    """Load the condensed metadata for table selection"""
    metadata_path = config['paths']['metadata_condensed']

    try:
        with open(metadata_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(
            f"Condensed metadata file not found: {metadata_path}\n"
            f"Run 'python create_condensed_metadata.py' first to generate it."
        )


def create_router_prompt(tables_info: list, user_query: str) -> str:
    tables_text = "\n\n".join([
        f"Table: {table['table_name']}\n"
        f"Description: {table['description']}\n"
        f"Columns: {', '.join(table['columns'])}"
        for table in tables_info
    ])

    template = load_prompts()['router']['system_prompt_template']
    return template.format(tables_info=tables_text, user_query=user_query)


def select_table(user_query: str, config: dict = None) -> Optional[str]:
    """
    Main function to select the appropriate table based on user query.

    Args:
        user_query: The user's natural language query
        config: Optional config dict (loads from file if not provided)

    Returns:
        Selected table name, or None if selection failed
    """

    # Load config if not provided
    if config is None:
        config = load_config()

    # Load condensed metadata
    metadata = load_condensed_metadata(config)

    # Create router prompt
    prompt = create_router_prompt(metadata['tables'], user_query)

    # Call Grok API
    try:
        response = requests.post(
            f"{config['grok']['base_url']}/chat/completions",
            headers={
                "Authorization": f"Bearer {config['grok']['api_key']}",
                "Content-Type": "application/json"
            },
            json={
                "model": config['router']['model'],
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": config['router']['temperature'],
                "max_tokens": config['router']['max_tokens']
            },
            timeout=30
        )

        response.raise_for_status()

        # Extract selected table name
        selected_table = response.json()['choices'][0]['message']['content'].strip()

        # Validate that the selected table exists
        valid_tables = {table['table_name'] for table in metadata['tables']}

        if selected_table in valid_tables:
            return selected_table
        else:
            print(f"Warning: LLM selected invalid table: {selected_table}")
            print(f"Valid tables: {valid_tables}")
            return None

    except requests.exceptions.RequestException as e:
        print(f"Error calling Grok API: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error in table selection: {e}")
        return None


def get_table_metadata(table_name: str, config: dict = None) -> Optional[Dict]:
    """
    Get the full metadata for a selected table from SQLite database.

    Args:
        table_name: The name of the selected table
        config: Optional config dict

    Returns:
        Full metadata dict for the table, or None if not found
    """
    # Import here to avoid circular imports
    from ai.sqlite_metadata import get_table_metadata_sqlite

    try:
        # Use SQLite metadata loader
        metadata = get_table_metadata_sqlite(table_name, db_path='data.db')
        return metadata

    except Exception as e:
        print(f"Error loading metadata for table '{table_name}': {e}")
        return None


# Test function
if __name__ == "__main__":
    print("=" * 60)
    print("ROUTER LLM TEST")
    print("=" * 60)

    # Test queries
    test_queries = [
        "Show me the forces on beams in Story4",
        "What are the joint displacements?",
        "Show me area assignments for diaphragms"
    ]

    for query in test_queries:
        print(f"\nQuery: {query}")
        selected = select_table(query)
        if selected:
            print(f"Selected table: {selected}")
        else:
            print("Failed to select table")
        print("-" * 60)
