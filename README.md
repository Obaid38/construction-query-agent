# NL2SQL Agent

Ask plain English questions about your tabular data. Get SQL results instantly.

No SQL knowledge required.


## What It Does

This system accepts a natural language query, routes it to the correct database table using a language model, generates a precise SQL query scoped to that table, executes it against a SQLite database, and returns results to a web interface.

It was built to solve a real problem: structured datasets often have dozens or hundreds of tables. Sending all schemas to a single language model is expensive, slow, and degrades accuracy. This system handles that with a two-stage retrieval and generation pipeline.


## Architecture

The pipeline has two stages.

Stage 1 is the router. It receives a condensed metadata file containing table names, one-line descriptions, and column lists. This is a retrieval step: the model reads the lightweight index, identifies which table is most relevant to the user's query, and returns only the table name. No full schemas are loaded at this step.

Stage 2 is the SQL generator. It receives the full schema of only the selected table, including column names, types, and sample rows. It generates a correct SQLite SELECT query scoped entirely to that schema.

The query is then executed against SQLite and results are returned to the browser.

```
User Query
    |
    v
Router Model (condensed metadata index)
    |
    Table name selected
    |
    v
SQL Generator Model (full schema of selected table only)
    |
    SQL query generated
    |
    v
SQLite Execution
    |
    v
Results in browser
```

This design keeps token usage low, avoids hallucinated column names, and scales cleanly to hundreds of tables without prompt bloat.


## RAG and Agentic Design

The router stage follows a retrieval-augmented generation pattern. The condensed metadata file is a pre-built index over all available tables. At query time, the model retrieves the relevant table name from that index before any schema is loaded. This is architecturally equivalent to a RAG retrieval step, but the retrieval is done by the language model reading a dense index rather than by a vector search.

The overall pipeline is agentic in the sense that it involves two sequential model calls where the output of the first determines the input to the second. The router acts as a decision-making agent that controls what context the generator receives. The generator then acts on that context to produce executable output.

Both prompts are stored in `config/prompts.yml` and can be modified without changing any Python code.


## Key Features

1. Two-stage language model pipeline with explicit routing step
2. Metadata condensation to keep the router prompt small and accurate
3. Configurable system prompts via `config/prompts.yml`
4. Ingest script that converts any folder of CSV or Excel files into a SQLite database
5. Live SQL editor in the browser for testing and adjusting queries
6. Support for multi-query responses when a question spans multiple tables
7. Clean responsive web interface with no framework dependencies


## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, Uvicorn |
| Database | SQLite |
| Language Model API | xAI Grok (grok-2-1212 for routing, grok-3-fast for generation) |
| Frontend | HTML, CSS, vanilla JavaScript |


## Project Structure

```
nl2sql-structural-agent/
    app.py                        main FastAPI application
    requirements.txt
    config.example.yml            copy to config.yml before running
    .env.example                  copy to .env and add your API key

    config/
        prompts.yml               router and generator prompt templates

    ai/
        router.py                 stage 1 - table selection
        query_generator.py        stage 2 - SQL generation
        sqlite_metadata.py        table name mapping and schema loading

    scripts/
        ingest.py                 converts CSV or Excel folder to SQLite

    generate_metadata.py          generates table descriptions using the language model
    create_condensed_metadata.py  condenses metadata for the router

    static/
        index.html                web interface

    test_queries.txt              sample queries for testing
```


## Setup

### 1. Clone the repository

```
git clone https://github.com/your-username/nl2sql-structural-agent.git
cd nl2sql-structural-agent
pip install -r requirements.txt
```

### 2. Configure your API key

```
cp .env.example .env
```

Open `.env` and set your Grok API key:

```
GROK_API_KEY=xai-your-key-here
```

Get a key at https://console.x.ai

### 3. Copy the config template

```
cp config.example.yml config.yml
```

### 4. Load your data

Point the ingest script at a folder containing CSV or Excel files:

```
python scripts/ingest.py --input-dir path/to/your/data/
```

This creates `data.db` and `table_mapping.json`. Each CSV file becomes one table. Each worksheet in an Excel file becomes one table.

### 5. Generate metadata

```
python generate_metadata.py
python create_condensed_metadata.py
```

`generate_metadata.py` calls the language model to write a one-line description for each table. `create_condensed_metadata.py` strips sample rows from the output to produce a compact index used by the router.

### 6. Start the server

```
python app.py
```

Open http://localhost:8000

On Windows you can also double-click `START_SERVER.bat`.


## Configuration

### config.yml

Controls model selection, temperature, token limits, and file paths. Copy from `config.example.yml`.

### config/prompts.yml

Contains the full system prompt templates for both the router and the generator. Edit these to adapt the system for a different domain or to tune accuracy. Two placeholders are available at runtime: `{tables_info}` and `{user_query}`.


## Environment Variables

| Variable | Description |
|---|---|
| GROK_API_KEY | Your xAI Grok API key (required) |


## Adapting to Different Data

This system is not tied to any specific domain. Any tabular data source works.

Point `scripts/ingest.py` at a folder of CSV or Excel files, run the metadata scripts, and the query interface is ready. To adapt the language model behavior for your domain, edit the prompt templates in `config/prompts.yml`.


## API

| Endpoint | Method | Description |
|---|---|---|
| / | GET | Serves the web interface |
| /api/generate-query | POST | Accepts a natural language query, returns SQL |
| /api/test-query | POST | Executes a SQL query, returns rows |

Generate query request body:

```json
{ "user_query": "How many elements are in level 3?" }
```

Response:

```json
{
  "selected_table": "frame_forces_element_forces__beams",
  "sql_queries": ["SELECT COUNT(*) FROM frame_forces_element_forces__beams WHERE Story = 'Story3'"],
  "success": true
}
```


## Security Note

This is a local proof of concept. There is no authentication and no rate limiting. Do not expose it on a public network without adding an auth layer. Only SELECT queries are accepted.


## License

MIT
