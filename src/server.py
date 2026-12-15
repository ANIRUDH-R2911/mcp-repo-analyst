import json
from mcp.server.mcpserver import MCPServer
from pydantic import ValidationError
from src.schemas import SymbolSearchInput, ReadOnlySQLInput, CodeSliceInput
from src.db import search_symbols_db, execute_safe_sql, read_repo_file_slice


mcp = MCPServer("RepoAnalystServer")

@mcp.tool()
def search_symbols(name_pattern: str, symbol_type: str = "all", limit: int = 20) -> str:
    try:
        validated = SymbolSearchInput(
            name_pattern=name_pattern,
            symbol_type=symbol_type,
            limit=limit,
        )
        results = search_symbols_db(
            name_pattern=validated.name_pattern,
            symbol_type=validated.symbol_type,
            limit=validated.limit,
        )
        if not results:
            return f"No symbols found matching '{name_pattern}'. Try a broader substring."
        return json.dumps(results, indent=2)
    except ValidationError as e:
        return f"Input validation error: {e.errors()[0]['msg']}"
    except Exception as e:
        return f"Tool execution error: {str(e)}"

@mcp.tool()
def run_readonly_sql(query: str) -> str:
    try:
        validated = ReadOnlySQLInput(query=query)
        rows = execute_safe_sql(validated.query)
        if not rows:
            return "Query executed successfully but returned 0 rows."
        return json.dumps(rows, indent=2)
    except (ValidationError, ValueError, PermissionError) as e:
        return f"Query rejected: {str(e)}. Fix your SQL and retry."
    except Exception as e:
        return f"SQLite error: {str(e)}. Check table/column names and retry."

@mcp.tool()
def read_code_lines(file_path: str, start_line: int, end_line: int) -> str:
    try:
        validated = CodeSliceInput(
            file_path=file_path,
            start_line=start_line,
            end_line=end_line,
        )
        return read_repo_file_slice(
            file_path=validated.file_path,
            start_line=validated.start_line,
            end_line=validated.end_line,
        )
    except (ValidationError, ValueError, PermissionError, FileNotFoundError) as e:
        return f"Read rejected: {str(e)}"
    except Exception as e:
        return f"File read error: {str(e)}"

if __name__ == "__main__":
    mcp.run(transport="stdio")