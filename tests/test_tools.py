import pytest
from pydantic import ValidationError

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.schemas import ReadOnlySQLInput, CodeSliceInput
from src.db import execute_safe_sql, read_repo_file_slice

def test_sql_blocks_mutations():
    forbidden_queries = [
        "DROP TABLE commits;",
        "DELETE FROM files WHERE line_count > 10;",
        "UPDATE symbols SET name = 'hacked';",
        "INSERT INTO commits VALUES ('1', 'a', 'b', 'c', 1);",
    ]
    for q in forbidden_queries:
        with pytest.raises(ValidationError):
            ReadOnlySQLInput(query=q)

def test_sql_blocks_stacked_queries():
    with pytest.raises(ValidationError):
        ReadOnlySQLInput(query="SELECT * FROM files; DROP TABLE files;")

def test_sql_blocks_pragma_and_attach():
    with pytest.raises(PermissionError):
        execute_safe_sql("SELECT * FROM files WHERE name = 'PRAGMA table_info(files)'")

def test_sql_allows_valid_select():
    rows = execute_safe_sql("SELECT COUNT(*) as total FROM files")
    assert len(rows) == 1
    assert rows[0]["total"] > 0

def test_code_slice_blocks_oversized_reads():
    with pytest.raises(ValidationError):
        CodeSliceInput(file_path="app/streamlit_app.py", start_line=1, end_line=200)

def test_code_slice_blocks_path_traversal():
    with pytest.raises(PermissionError):
        read_repo_file_slice("../../Windows/System32/drivers/etc/hosts", 1, 10)