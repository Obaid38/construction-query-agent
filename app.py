"""
FastAPI backend for NL2SQL Agent.
Converts natural language queries into SQL and executes them against a SQLite database.
"""

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Any
import uvicorn
import sqlite3
import os

from ai.router import select_table
from ai.query_generator import generate_sql_query
from ai.sqlite_metadata import get_table_metadata_sqlite, sanitize_table_name_in_query


app = FastAPI(title="NL2SQL Agent")

DB_PATH = 'data.db'


class QueryRequest(BaseModel):
    user_query: str


class QueryResponse(BaseModel):
    selected_table: str
    sql_queries: List[str]
    success: bool
    error: str = None


class TestQueryRequest(BaseModel):
    table_name: str
    sql_query: str


class TestQueryResponse(BaseModel):
    success: bool
    columns: List[str] = []
    rows: List[List[Any]] = []
    row_count: int = 0
    error: str = None


@app.post("/api/generate-query", response_model=QueryResponse)
async def generate_query(request: QueryRequest):
    """
    Generate SQL query from natural language input using SQLite backend.

    Steps:
    1. Use router LLM to select appropriate table
    2. Get table metadata from SQLite
    3. Use query generator LLM to create SQL query(ies)
    4. Sanitize table names in the generated queries
    """

    try:
        # Step 1: Select table
        selected_table = select_table(request.user_query)

        if not selected_table:
            raise HTTPException(
                status_code=400,
                detail="Failed to identify relevant table for your query"
            )

        # Step 2: Get table metadata from SQLite
        table_metadata = get_table_metadata_sqlite(selected_table, DB_PATH)

        if not table_metadata:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to load table information for '{selected_table}'"
            )

        # Step 3: Generate SQL query(ies)
        sql_queries = generate_sql_query(table_metadata, request.user_query)

        if not sql_queries:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate SQL query"
            )

        # Step 4: Sanitize table names in queries (replace original with sanitized)
        sanitized_queries = []
        for query in sql_queries:
            sanitized_query = sanitize_table_name_in_query(query)
            sanitized_queries.append(sanitized_query)

        print(f"[QUERY GENERATION] User: {request.user_query}")
        print(f"[QUERY GENERATION] Table: {selected_table}")
        print(f"[QUERY GENERATION] Generated {len(sanitized_queries)} queries")
        for i, query in enumerate(sanitized_queries, 1):
            print(f"[QUERY {i}] {query[:100]}...")

        return QueryResponse(
            selected_table=selected_table,
            sql_queries=sanitized_queries,
            success=True
        )

    except HTTPException:
        raise
    except Exception as e:
        print(f"[ERROR] Query generation failed: {e}")
        return QueryResponse(
            selected_table="",
            sql_queries=[],
            success=False,
            error=str(e)
        )


@app.post("/api/test-query", response_model=TestQueryResponse)
async def test_query(request: TestQueryRequest):
    """
    Execute SQL query against SQLite database and return results.

    This is the cleanest implementation - direct SQLite execution.
    No more pandasql, no more table name variations, just works!
    """
    try:
        sql_query = request.sql_query.strip()

        # Log the test request
        print(f"\n{'='*60}")
        print(f"[QUERY TEST] Table: {request.table_name}")
        print(f"[QUERY TEST] SQL: {sql_query[:150]}...")
        print(f"{'='*60}")

        # Sanitize table names in the query
        sanitized_query = sanitize_table_name_in_query(sql_query)

        if sanitized_query != sql_query:
            print(f"[SANITIZE] Original: {sql_query[:100]}...")
            print(f"[SANITIZE] Sanitized: {sanitized_query[:100]}...")

        # Connect to SQLite database
        if not os.path.exists(DB_PATH):
            return TestQueryResponse(
                success=False,
                error=f"Database file not found: {DB_PATH}. Run: python scripts/ingest.py --input-dir your_data_folder/"
            )

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Execute the query
        print(f"[EXECUTION] Running query against SQLite...")
        cursor.execute(sanitized_query)

        # Get column names
        columns = [description[0] for description in cursor.description]

        # Fetch all rows
        rows = cursor.fetchall()
        total_rows = len(rows)

        # Convert to list of lists for JSON serialization
        rows_list = [list(row) for row in rows]

        # Limit to 100 rows for display
        if len(rows_list) > 100:
            rows_list = rows_list[:100]

        conn.close()

        print(f"[SUCCESS] Query returned {total_rows} rows")
        print(f"[SUCCESS] Columns: {', '.join(columns)}")
        if total_rows > 0:
            print(f"[SUCCESS] Sample result: {rows_list[0]}")
        print(f"{'='*60}\n")

        return TestQueryResponse(
            success=True,
            columns=columns,
            rows=rows_list,
            row_count=total_rows
        )

    except sqlite3.Error as e:
        error_msg = f"SQLite error: {str(e)}"
        print(f"\n[ERROR] {error_msg}")
        print(f"[ERROR] Query was: {sanitized_query[:200]}...")
        print(f"{'='*60}\n")

        return TestQueryResponse(
            success=False,
            error=error_msg
        )

    except Exception as e:
        error_msg = f"Error executing query: {str(e)}"
        print(f"\n[ERROR] {error_msg}")
        print(f"{'='*60}\n")

        return TestQueryResponse(
            success=False,
            error=error_msg
        )


# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    """Serve the main HTML page"""
    return FileResponse("static/index.html")


if __name__ == "__main__":
    # Check if database exists
    if not os.path.exists(DB_PATH):
        print("="*60)
        print("ERROR: SQLite database not found!")
        print("="*60)
        print(f"Database file '{DB_PATH}' does not exist.")
        print("Please run: python scripts/ingest.py --input-dir your_data_folder/")
        print("="*60)
        exit(1)

    print("="*60)
    print("NL2SQL Agent")
    print("="*60)
    print(f"Database: {DB_PATH} ({os.path.getsize(DB_PATH) / 1024 / 1024:.2f} MB)")
    print("Starting server on http://localhost:8000")
    print("="*60)

    uvicorn.run(app, host="0.0.0.0", port=8000)
