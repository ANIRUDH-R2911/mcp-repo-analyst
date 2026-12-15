import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from src.client_agent import run_agent_query, DEFAULT_MODEL

DATASET_PATH = Path(__file__).parent / "dataset.json"
JSON_RESULTS_PATH = Path(__file__).parent / "results_summary.json"
MD_REPORT_PATH = Path(__file__).parent / "benchmark_report.md"

async def evaluate_config(dataset: list[dict], enable_json_fallback: bool) -> dict:
    mode_name = "Engineered (JSON Fallback ON)" if enable_json_fallback else "Baseline (Native Tool Calls Only)"
    print(f"\n------ Running Benchmark: {mode_name} ------")
    records = []
    tool_hits = 0
    answer_hits = 0
    total_latency = 0.0
    total_recoveries = 0
    total_self_corrections = 0

    for item in dataset:
        print(f"Running {item['id']}...")
        res = await run_agent_query(
            user_prompt=item["prompt"],
            model=DEFAULT_MODEL,
            enable_json_fallback=enable_json_fallback,
        )
        called_tools = [t["tool"] for t in res["tool_calls"]]
        expected_tools = item["expected_tools"]
        tools_matched = all(t in called_tools for t in expected_tools)
        if tools_matched:
            tool_hits += 1

        answer_lower = res["answer"].lower()
        substrings_matched = all(sub.lower() in answer_lower for sub in item["expected_substrings"])
        if substrings_matched:
            answer_hits += 1

        total_latency += res["latency_sec"]
        total_recoveries += res["fallback_recoveries"]
        total_self_corrections += res["self_corrections"]
        records.append(
            {
                "id": item["id"],
                "category": item["category"],
                "tools_called": called_tools,
                "tools_matched": tools_matched,
                "answer_matched": substrings_matched,
                "fallback_recoveries": res["fallback_recoveries"],
                "self_corrections": res["self_corrections"],
                "latency_sec": res["latency_sec"],
                "final_answer": res["answer"],
            }
        )

    n = len(dataset)
    return {
        "configuration": mode_name,
        "model": DEFAULT_MODEL,
        "total_scenarios": n,
        "tool_selection_accuracy_pct": round((tool_hits / n) * 100, 1),
        "task_completion_accuracy_pct": round((answer_hits / n) * 100, 1),
        "avg_latency_sec": round(total_latency / n, 2),
        "total_fallback_recoveries": total_recoveries,
        "total_self_corrections": total_self_corrections,
        "details": records,
    }

def generate_markdown_report(baseline: dict, engineered: dict) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# MCP Tool-Use Benchmark Report",
        "",
        f"- **Model:** `{DEFAULT_MODEL}` (Local Ollama)",
        f"- **Generated:** {timestamp}",
        f"- **Scenarios Evaluated:** {baseline['total_scenarios']}",
        "",
        "## Summary Comparison",
        "",
        "| Configuration | Tool Selection Acc. | Task Completion Acc. | Avg Latency | Fallback Recoveries | Self-Corrections |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for cfg in (baseline, engineered):
        lines.append(
            f"| {cfg['configuration']} | **{cfg['tool_selection_accuracy_pct']}%** | "
            f"**{cfg['task_completion_accuracy_pct']}%** | {cfg['avg_latency_sec']}s | "
            f"{cfg['total_fallback_recoveries']} | {cfg['total_self_corrections']} |"
        )
    lines.extend(["", "## Scenario Breakdown (Engineered Mode)", ""])
    lines.append("| Scenario ID | Category | Tools Called | Tool Pass | Answer Pass | Latency |")
    lines.append("| :--- | :--- | :--- | :---: | :---: | :---: |")
    for row in engineered["details"]:
        tools_str = ", ".join(f"`{t}`" for t in row["tools_called"]) or "None"
        t_pass = "PASS" if row["tools_matched"] else "FAIL"
        a_pass = "PASS" if row["answer_matched"] else "FAIL"
        lines.append(
            f"| `{row['id']}` | {row['category']} | {tools_str} | {t_pass} | {a_pass} | {row['latency_sec']}s |"
        )
    return "\n".join(lines) + "\n"

async def main() -> None:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    baseline = await evaluate_config(dataset, enable_json_fallback=False)
    engineered = await evaluate_config(dataset, enable_json_fallback=True)
    report = {"baseline": baseline, "engineered": engineered}
    JSON_RESULTS_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_content = generate_markdown_report(baseline, engineered)
    MD_REPORT_PATH.write_text(md_content, encoding="utf-8")

    print("\n-------------- BENCHMARK SUMMARY --------------")
    for cfg in (baseline, engineered):
        print(
            f"{cfg['configuration']}: "
            f"Tool Acc = {cfg['tool_selection_accuracy_pct']}% | "
            f"Task Acc = {cfg['task_completion_accuracy_pct']}% | "
            f"Avg Latency = {cfg['avg_latency_sec']}s | "
            f"Recoveries = {cfg['total_fallback_recoveries']}"
        )
    print(f"\nSaved raw JSON -> {JSON_RESULTS_PATH}")
    print(f"Saved Markdown report -> {MD_REPORT_PATH}")

if __name__ == "__main__":
    asyncio.run(main())