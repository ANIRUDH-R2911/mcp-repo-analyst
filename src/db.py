import os
import re
import sqlite3
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "repo_index.db"

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)

def get_readonly_connection() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found at {DB_PATH}. Run data/ingest_repo.py first.")

    uri = f"{DB_PATH.as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn

def execute_safe_sql(query: str, max_rows: int = 50) -> list[dict[str, Any]]:
    if FORBIDDEN_SQL_PATTERN.search(query):
        raise PermissionError("Security guardrail blocked a forbidden SQL keyword.")

    with get_readonly_connection() as conn:
        cursor = conn.execute(query)
        rows = cursor.fetchmany(max_rows)
        return [dict(row) for row in rows]


def search_symbols_db(name_pattern: str, symbol_type: str = "all", limit: int = 20) -> list[dict[str, Any]]:
    """Parameterized lookup in the symbols table."""
    like_pattern = name_pattern if "%" in name_pattern else f"%{name_pattern}%"
    with get_readonly_connection() as conn:
        if symbol_type == "all":
            cursor = conn.execute(
                """
                SELECT name, symbol_type, file_path, start_line, end_line, has_docstring, arg_count
                FROM symbols
                WHERE name LIKE ?
                ORDER BY file_path, start_line
                LIMIT ?
                """,
                (like_pattern, limit),
            )
        else:
            cursor = conn.execute(
                """
                SELECT name, symbol_type, file_path, start_line, end_line, has_docstring, arg_count
                FROM symbols
                WHERE name LIKE ? AND symbol_type = ?
                ORDER BY file_path, start_line
                LIMIT ?
                """,
                (like_pattern, symbol_type, limit),
            )
        return [dict(row) for row in cursor.fetchall()]


def read_repo_file_slice(file_path: str, start_line: int, end_line: int) -> str:
    repo_env = os.getenv("TARGET_REPO_PATH")
    if not repo_env:
        raise ValueError("TARGET_REPO_PATH is not configured in .env")

    repo_root = Path(repo_env).resolve()
    target_file = (repo_root / file_path).resolve()
    if not target_file.is_relative_to(repo_root):
        raise PermissionError(f"Access denied: '{file_path}' resolves outside the target repository.")

    if not target_file.is_file():
        raise FileNotFoundError(f"File '{file_path}' does not exist in the repository.")

    lines = target_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    total_lines = len(lines)
    if start_line > total_lines:
        raise ValueError(f"start_line ({start_line}) exceeds file length ({total_lines} lines).")

    clamped_end = min(end_line, total_lines)
    selected = lines[start_line - 1 : clamped_end]
    numbered_lines = [f"{idx}: {text}" for idx, text in enumerate(selected, start=start_line)]
    return "\n".join(numbered_lines)