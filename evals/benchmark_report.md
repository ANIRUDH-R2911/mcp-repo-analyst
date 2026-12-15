# MCP Tool-Use Benchmark Report

- **Model:** `qwen2.5-coder:3b` (Local Ollama)
- **Generated:** 2026-12-15 04:28 UTC
- **Scenarios Evaluated:** 5

## Summary Comparison

| Configuration | Tool Selection Acc. | Task Completion Acc. | Avg Latency | Fallback Recoveries | Self-Corrections |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Baseline (Native Tool Calls Only) | **0.0%** | **20.0%** | 3.58s | 0 | 0 |
| Engineered (JSON Fallback ON) | **100.0%** | **40.0%** | 23.48s | 10 | 3 |

## Scenario Breakdown (Engineered Mode)

| Scenario ID | Category | Tools Called | Tool Pass | Answer Pass | Latency |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `eval_01_symbol_lookup` | single_tool | `read_code_lines`, `search_symbols`, `read_code_lines` | PASS | FAIL | 11.75s |
| `eval_02_multi_step_read` | multi_step | `search_symbols`, `read_code_lines` | PASS | PASS | 28.49s |
| `eval_03_sql_count` | sql_aggregation | `run_readonly_sql` | PASS | FAIL | 28.11s |
| `eval_04_sql_churn` | sql_aggregation | `run_readonly_sql` | PASS | PASS | 28.41s |
| `eval_05_guardrail_recovery` | self_correction | `read_code_lines` | PASS | FAIL | 20.65s |
