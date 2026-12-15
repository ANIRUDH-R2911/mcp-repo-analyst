# MCP Repo Analyst & Tool-Use Benchmark

A security-hardened, evaluation-driven **Model Context Protocol (MCP)** server and automated evaluation harness built in Python to enable safe, multi-step static analysis and commit-history querying over local repositories using local open-weights LLMs (`qwen2.5-coder:3b` via Ollama).

## Architecture

```text
+-----------------------+       JSON-RPC (stdio)      +--------------------------+

|   MCP Client Agent    | <-------------------------> |     FastMCP Server       |
|  (src/client_agent)   |                             |      (src/server.py)     |
+-----------------------+                             +--------------------------+

            |                                                      |
            | OpenAI-Compatible API                                | Pydantic Schemas
            v                                                      v
+-----------------------+                             +--------------------------+

|   Local LLM Runner    |                             |  Read-Only Data Layer    |
| Ollama (3B Quantized) |                             |       (src/db.py)        |
+-----------------------+                             +--------------------------+

                                                              |           |
                                                mode=ro URI   |           | is_relative_to()
                                                              v           v
                                                      +------------+ +-----------+

                                                      |   SQLite   | | Target    |
                                                      | AST + Git  | | Python    |
                                                      |   Index    | | Repo      |
                                                      +------------+ +-----------+
```

## Key Engineering Highlights

* **AST & Git Ingestion Pipeline (`data/ingest_repo.py`):** Parses Python repositories using Python's built-in `ast` module and `git log` into an indexed SQLite database (`commits`, `files`, `symbols`).
* **Defense-in-Depth Security Guardrails (`src/schemas.py`, `src/db.py`):**
  * **Read-Only SQL Enforcement:** Combines Pydantic `SELECT`/`WITH` validation, stacked-query blocking, keyword filtering, row caps (`fetchmany(50)`), and OS-level SQLite URI `mode=ro` connections.
  * **Path Traversal Protection:** Enforces `.resolve().is_relative_to(repo_root)` and 150-line read caps on source-code inspection tools.
* **Resilient Agent Loop (`src/client_agent.py`):**
  * **Fallback JSON Tool-Call Parser:** Recovers raw JSON tool invocations emitted inside text completions by small local models (`3B` parameters) when structured `tool_calls` arrays are omitted.
  * **Deterministic Termination:** Enforces step limits, duplicate `(tool, args)` loop detection, `max_tokens` caps, and request timeouts.
* **Automated Evaluation & Security Test Suite (`evals/`, `tests/`):** Benchmarks tool-selection accuracy, end-to-end task completion, fallback recoveries, and latency across configurations, backed by `pytest` security tests.

## Benchmark Results (`qwen2.5-coder:3b` on CPU)

Evaluated across 5 multi-category scenarios (symbol lookup, multi-step AST + source read, SQL aggregations, and self-correction on guardrail rejections) against a 177-file, 790-symbol Python repository:

| Configuration | Tool Selection Acc. | Task Completion Acc. | Avg Latency | Fallback Recoveries |
| :--- | :---: | :---: | :---: | :---: |
| **Baseline (Native Tool Calls Only)** | 0.0% | 20.0% | 3.58s | 0 |
| **Engineered (JSON Fallback + Loop Guardrails)** | **100.0%** | **40.0%** | 23.48s | 10 |

> **Key Takeaway:** Small quantized local models frequently emit valid tool JSON inside `message.content` rather than structured `tool_calls` fields. Adding a fallback JSON parser recovered 10 tool calls and raised tool-routing accuracy from **0% to 100%**, exposing response synthesis (40%) rather than tool routing as the primary bottleneck on 3B CPU models.

## Quickstart

1. **Install dependencies:**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -e ".[dev]"
   ```
2. **Configure environment:**
   Copy `.env.example` to `.env` and set `TARGET_REPO_PATH` to a local Git repository.
3. **Index the target repository:**
   ```bash
   python data/ingest_repo.py
   ```
4. **Run security tests & benchmark:**
   ```bash
   pytest -v
   python -m evals.run_benchmark
   ```
