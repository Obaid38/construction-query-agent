"""
Query Generator LLM - Second LLM call that generates SQL query(ies) based on selected table and user query.
Can generate single or multiple SQL queries depending on the user's needs.
"""

import json
import os
import yaml
import requests
from typing import Optional, Dict, List, Union


def load_config() -> dict:
    with open('config.yml', 'r') as f:
        cfg = yaml.safe_load(f)
    env_key = os.environ.get('GROK_API_KEY', '')
    if env_key:
        cfg['grok']['api_key'] = env_key
    return cfg


def load_prompts() -> dict:
    with open('config/prompts.yml', 'r') as f:
        return yaml.safe_load(f)


def create_sql_prompt(table_metadata: Union[Dict, List[Dict]], user_query: str) -> str:
    if isinstance(table_metadata, dict):
        table_metadata = [table_metadata]

    tables_info = []
    for table in table_metadata:
        sql_table_name = table.get('sanitized_name', table['table_name'])
        display_name = table['table_name']

        columns_info = "\n".join([
            f"  - {col_name} ({col_type})"
            for col_name, col_type in table['columns'].items()
        ])

        sample_data_text = json.dumps(table['sample_rows'][:2], indent=2)

        table_info = f"""
TABLE: {sql_table_name}
Display Name: {display_name}
Description: {table['description']}

COLUMNS:
{columns_info}

SAMPLE DATA:
{sample_data_text}
"""
        tables_info.append(table_info)

    all_tables_text = "\n" + "=" * 60 + "\n".join(tables_info)

    template = load_prompts()['query_generator']['system_prompt_template']
    return template.format(tables_info=all_tables_text, user_query=user_query)


def fix_unquoted_table_names(sql_query: str, table_names: List[str]) -> str:
    """
    Post-process SQL to automatically quote table names that contain spaces or hyphens.
    This is a safety measure in case the LLM forgets to quote them.

    Args:
        sql_query: The SQL query to fix
        table_names: List of actual table names from metadata

    Returns:
        Fixed SQL query with properly quoted table names
    """
    import re

    original_query = sql_query
    fixed = False

    for table_name in table_names:
        # Only fix if table name has spaces, hyphens, or other special chars
        if ' ' in table_name or '-' in table_name:
            # Check if already quoted
            if f'"{table_name}"' in sql_query or f'`{table_name}`' in sql_query or f'[{table_name}]' in sql_query:
                continue  # Already quoted, skip

            # Find unquoted occurrences using regex
            # Pattern: FROM or JOIN followed by the unquoted table name
            pattern = r'(FROM|JOIN)\s+(' + re.escape(table_name) + r')(?=\s|$)'

            # Replace with quoted version
            new_query = re.sub(pattern, r'\1 "' + table_name + '"', sql_query, flags=re.IGNORECASE)

            if new_query != sql_query:
                print(f"[AUTO-FIX] Quoted unquoted table name: '{table_name}'")
                sql_query = new_query
                fixed = True

    if fixed:
        print(f"[AUTO-FIX] Before: {original_query}")
        print(f"[AUTO-FIX] After:  {sql_query}")

    return sql_query


def parse_sql_output(raw_output: str, table_names: List[str] = None) -> List[str]:
    """
    Parse the LLM output into a list of SQL queries.

    Args:
        raw_output: Raw output from LLM
        table_names: Optional list of table names to auto-quote if needed

    Returns:
        List of SQL query strings
    """
    # Check if multiple queries are present
    if "---NEXT QUERY---" in raw_output:
        queries = [q.strip() for q in raw_output.split("---NEXT QUERY---")]
    else:
        queries = [raw_output.strip()]

    # Clean up each query (remove markdown code blocks if present)
    cleaned_queries = []
    for query in queries:
        # Remove markdown code blocks
        query = query.replace("```sql", "").replace("```", "")
        query = query.strip()

        if query:  # Only add non-empty queries
            # Auto-fix unquoted table names if table_names provided
            if table_names:
                query = fix_unquoted_table_names(query, table_names)

            cleaned_queries.append(query)

    return cleaned_queries


def generate_sql_query(
    table_metadata: Union[Dict, List[Dict]],
    user_query: str,
    config: dict = None
) -> Optional[List[str]]:
    """
    Generate SQL query(ies) based on table metadata and user query.

    Args:
        table_metadata: Full metadata dict for the selected table, or list of dicts for multiple tables
        user_query: The user's natural language query
        config: Optional config dict (loads from file if not provided)

    Returns:
        List of generated SQL query strings, or None if generation failed
    """

    # Load config if not provided
    if config is None:
        config = load_config()

    # Extract table names from metadata for auto-fixing
    if isinstance(table_metadata, dict):
        table_names = [table_metadata['table_name']]
    else:
        table_names = [table['table_name'] for table in table_metadata]

    # Create SQL generation prompt
    prompt = create_sql_prompt(table_metadata, user_query)

    # Call Grok API
    try:
        response = requests.post(
            f"{config['grok']['base_url']}/chat/completions",
            headers={
                "Authorization": f"Bearer {config['grok']['api_key']}",
                "Content-Type": "application/json"
            },
            json={
                "model": config['query_generator']['model'],
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": config['query_generator']['temperature'],
                "max_tokens": config['query_generator']['max_tokens']
            },
            timeout=30
        )

        response.raise_for_status()

        # Extract generated SQL
        raw_output = response.json()['choices'][0]['message']['content'].strip()

        # Parse into list of queries (with auto-fix for unquoted table names)
        sql_queries = parse_sql_output(raw_output, table_names=table_names)

        # Basic validation - all queries should start with SELECT
        for i, query in enumerate(sql_queries):
            if not query.upper().startswith('SELECT'):
                print(f"Warning: Query {i+1} doesn't start with SELECT: {query}")

        return sql_queries

    except requests.exceptions.RequestException as e:
        print(f"Error calling Grok API: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error in SQL generation: {e}")
        return None


# Test function
if __name__ == "__main__":
    from router import select_table, get_table_metadata

    print("=" * 60)
    print("QUERY GENERATOR LLM TEST")
    print("=" * 60)

    # Test queries
    test_queries = [
        "Show me area assignments for diaphragms",
        "Show me all diaphragm assignments and their auto edge constraints",  # Multi-query test
    ]

    for user_query in test_queries:
        print(f"\n{'='*60}")
        print(f"User Query: {user_query}")
        print("=" * 60)

        # Step 1: Select table using router
        print("\n[Step 1] Selecting table...")
        selected_table = select_table(user_query)

        if not selected_table:
            print("Failed to select table")
            continue

        print(f"Selected table: {selected_table}")

        # Step 2: Get full metadata for the table
        print("\n[Step 2] Loading table metadata...")
        table_metadata = get_table_metadata(selected_table)

        if not table_metadata:
            print("Failed to load table metadata")
            continue

        print(f"Table has {len(table_metadata['columns'])} columns and {table_metadata['row_count']} rows")

        # Step 3: Generate SQL query(ies)
        print("\n[Step 3] Generating SQL query(ies)...")
        sql_queries = generate_sql_query(table_metadata, user_query)

        if sql_queries:
            print(f"\nGenerated {len(sql_queries)} SQL query(ies):")
            print("=" * 60)
            for i, query in enumerate(sql_queries, 1):
                if len(sql_queries) > 1:
                    print(f"\nQuery {i}:")
                print(query)
            print("=" * 60)
        else:
            print("Failed to generate SQL query")
