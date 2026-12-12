from typing import Literal
from pydantic import BaseModel, Field, field_validator

class SymbolSearchInput(BaseModel):
    name_pattern: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Substring or SQL LIKE pattern for the symbol name (e.g., 'FoodBank' or 'parse_%').",
    )
    symbol_type: Literal["function", "async_function", "class", "all"] = Field(
        default="all",
        description="Filter by AST symbol type.",
    )
    limit: int = Field(
        default=20,
        ge=1,
        le=50,
        description="Maximum number of matching symbols to return.",
    )

class ReadOnlySQLInput(BaseModel):
    query: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="A single read-only SQLite SELECT query against tables: commits, files, symbols.",
    )

    @field_validator("query")
    @classmethod
    def must_be_select_only(cls, v: str) -> str:
        cleaned = v.strip()
        if ";" in cleaned.rstrip(";"):
            raise ValueError("Multiple SQL statements are forbidden. Provide a single SELECT query.")
        if not cleaned.upper().startswith(("SELECT", "WITH")):
            raise ValueError("Only SELECT or WITH (CTE) queries are permitted.")
        return cleaned.rstrip(";")


class CodeSliceInput(BaseModel):
    file_path: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="POSIX relative path inside the repository (e.g., 'src/main.py').",
    )
    start_line: int = Field(
        ...,
        ge=1,
        description="1-based starting line number.",
    )
    end_line: int = Field(
        ...,
        ge=1,
        description="1-based ending line number (inclusive). Max 150 lines per read.",
    )

    @field_validator("end_line")
    @classmethod
    def validate_line_range(cls, end_line: int, info) -> int:
        start_line = info.data.get("start_line")
        if start_line is not None:
            if end_line < start_line:
                raise ValueError(f"end_line ({end_line}) cannot be less than start_line ({start_line}).")
            if (end_line - start_line) > 150:
                raise ValueError("Cannot read more than 150 lines at once. Narrow your line range.")
        return end_line