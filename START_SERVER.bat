@echo off
echo ============================================================
echo NL2SQL Agent
echo ============================================================
echo.

REM Check if database exists
if not exist "data.db" (
    echo ERROR: SQLite database not found!
    echo.
    echo Please run: python scripts/ingest.py --input-dir your_data_folder/
    echo.
    pause
    exit /b 1
)

echo Starting server...
echo.
echo Server will be available at: http://localhost:8000
echo Press Ctrl+C to stop the server
echo.
echo ============================================================
echo.

python app.py
