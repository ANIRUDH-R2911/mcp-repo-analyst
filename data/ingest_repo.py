import ast
import os
import sqlite3
import subprocess
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path(__file__).parent / "repo_index.db"
IGNORE_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "build", "dist"}


def init_db(conn: sqlite3.Connection) -> None:
    """Create normalized tables with indexes for fast agent queries."""
    conn.executescript(
        """
        DROP TABLE IF EXISTS commits;
        DROP TABLE IF EXISTS files;
        DROP TABLE IF EXISTS symbols;

        CREATE TABLE commits (
            commit_hash TEXT PRIMARY KEY,
            author TEXT NOT NULL,
            committed_at TEXT NOT NULL,
            message TEXT NOT NULL,
            files_changed INTEGER DEFAULT 0
        );

        CREATE TABLE files (
            file_path TEXT PRIMARY KEY,
            line_count INTEGER NOT NULL,
            commit_count INTEGER DEFAULT 0,
            import_count INTEGER DEFAULT 0
        );

        CREATE TABLE symbols (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            symbol_type TEXT NOT NULL, -- 'function', 'async_function', or 'class'
            file_path TEXT NOT NULL,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            has_docstring BOOLEAN NOT NULL,
            arg_count INTEGER DEFAULT 0,
            FOREIGN KEY (file_path) REFERENCES files(file_path)
        );

        CREATE INDEX idx_symbols_name ON symbols(name);
        CREATE INDEX idx_symbols_file ON symbols(file_path);
        """
    )

def extract_git_history(repo_path: Path, conn: sqlite3.Connection) -> dict[str, int]:
    """Parse git log to populate commits and compute per-file edit frequency."""
    file_churn: dict[str, int] = {}
    cmd = [
        "git",
        "-C",
        str(repo_path),
        "log",
        "--pretty=format:COMMIT_START|%H|%an|%aI|%s",
        "--name-only",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    current_commit = None
    changed_files: list[str] = []

    def flush_commit() -> None:
        if current_commit:
            conn.execute(
                "INSERT OR IGNORE INTO commits VALUES (?, ?, ?, ?, ?)",
                (*current_commit, len(changed_files)),
            )
            for f in changed_files:
                file_churn[f] = file_churn.get(f, 0) + 1

    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("COMMIT_START|"):
            flush_commit()
            parts = line.split("|", 4)
            current_commit = (parts[1], parts[2], parts[3], parts[4])
            changed_files = []
        else:
            changed_files.append(line)

    flush_commit()
    return file_churn


def parse_python_files(repo_path: Path, conn: sqlite3.Connection, file_churn: dict[str, int]) -> None:
    """Walk Python files and use AST to extract structural code metadata."""
    for root, dirs, filenames in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]

        for filename in filenames:
            if not filename.endswith(".py"):
                continue

            full_path = Path(root) / filename
            rel_path = full_path.relative_to(repo_path).as_posix()
            source = full_path.read_text(encoding="utf-8", errors="ignore")
            line_count = len(source.splitlines())
            try:
                tree = ast.parse(source, filename=rel_path)
            except SyntaxError:
                continue

            import_count = 0
            symbols_to_insert = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    import_count += 1
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    sym_type = (
                        "class"
                        if isinstance(node, ast.ClassDef)
                        else "async_function"
                        if isinstance(node, ast.AsyncFunctionDef)
                        else "function"
                    )
                    arg_count = (
                        len(node.args.args)
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                        else 0
                    )
                    has_doc = ast.get_docstring(node) is not None
                    end_line = getattr(node, "end_lineno", node.lineno)
                    symbols_to_insert.append(
                        (
                            node.name,
                            sym_type,
                            rel_path,
                            node.lineno,
                            end_line,
                            has_doc,
                            arg_count,
                        )
                    )

            conn.execute(
                "INSERT INTO files VALUES (?, ?, ?, ?)",
                (rel_path, line_count, file_churn.get(rel_path, 0), import_count),
            )
            conn.executemany(
                """
                INSERT INTO symbols (name, symbol_type, file_path, start_line, end_line, has_docstring, arg_count)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                symbols_to_insert,
            )

def main() -> None:
    repo_env = os.getenv("TARGET_REPO_PATH")
    if not repo_env:
        raise ValueError("TARGET_REPO_PATH is not set in .env")

    repo_path = Path(repo_env).resolve()
    if not (repo_path / ".git").exists():
        raise ValueError(f"{repo_path} is not a valid git repository")

    with sqlite3.connect(DB_PATH) as conn:
        init_db(conn)
        churn = extract_git_history(repo_path, conn)
        parse_python_files(repo_path, conn, churn)
        conn.commit()

        file_total = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        sym_total = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
        commit_total = conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0]

    print(f"Indexed {repo_path.name} -> {DB_PATH}")
    print(f"Summary: {commit_total} commits | {file_total} Python files | {sym_total} symbols")

if __name__ == "__main__":
    main()