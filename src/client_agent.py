import asyncio
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import AsyncOpenAI

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
DEFAULT_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:3b")

SYSTEM_PROMPT = """You are a precise Python Codebase Analyst with access to MCP tools inspecting a repository.
Rules:
1. Always rely on tool outputs rather than guessing file paths, line numbers, or commit counts.
2. When asked about how a function or class works, first find its location with `search_symbols`, then inspect its implementation with `read_code_lines`.
3. If a tool returns an error message, read the error carefully and retry with corrected arguments.
4. Keep final answers concise, factual, and cite exact file paths and line numbers."""

def mcp_tools_to_openai_schema(mcp_tools: list[Any]) -> list[dict[str, Any]]:
    formatted = []
    for tool in mcp_tools:
        formatted.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.input_schema,
                },
            }
        )
    return formatted

def extract_fallback_tool_call(
    content: str | None, valid_tool_names: set[str]
    ) -> tuple[str, dict[str, Any]] | None:
    if not content:
        return None

    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return None

    if isinstance(parsed, dict):
        name = parsed.get("name")
        args = parsed.get("arguments") or parsed.get("parameters") or {}
        if isinstance(name, str) and name in valid_tool_names and isinstance(args, dict):
            return name, args
    return None

async def run_agent_query(
    user_prompt: str,
    model: str = DEFAULT_MODEL,
    max_steps: int = 6,
    enable_json_fallback: bool = True,
    ) -> dict[str, Any]:
    start_time = time.perf_counter()
    llm_client = AsyncOpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama", timeout=30.0)
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(PROJECT_ROOT),
        env=os.environ.copy(),
    )
    tool_calls_made: list[dict[str, Any]] = []
    self_corrections = 0
    fallback_recoveries = 0
    seen_calls: set[tuple[str, str]] = set()
    loop_breaks = 0


    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools_response = await session.list_tools()
            openai_tools = mcp_tools_to_openai_schema(tools_response.tools)
            valid_tool_names = {t.name for t in tools_response.tools}
            messages: list[dict[str, Any]] = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ]
            final_answer = ""
            for step in range(max_steps):
                response = await llm_client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=openai_tools,
                    temperature=0.0,
                    max_tokens=512,
                )
                assistant_msg = response.choices[0].message
                pending_calls: list[tuple[str, str, dict[str, Any]]] = []
                if assistant_msg.tool_calls:
                    messages.append(assistant_msg.model_dump(exclude_none=True))
                    for tc in assistant_msg.tool_calls:
                        try:
                            args = json.loads(tc.function.arguments)
                        except json.JSONDecodeError:
                            args = {}
                        pending_calls.append((tc.id, tc.function.name, args))
                elif enable_json_fallback:
                    recovered = extract_fallback_tool_call(assistant_msg.content, valid_tool_names)
                    if recovered:
                        fn_name, fn_args = recovered
                        synthetic_id = f"call_{uuid.uuid4().hex[:8]}"
                        fallback_recoveries += 1
                        messages.append(
                            {
                                "role": "assistant",
                                "tool_calls": [
                                    {
                                        "id": synthetic_id,
                                        "type": "function",
                                        "function": {
                                            "name": fn_name,
                                            "arguments": json.dumps(fn_args),
                                        },
                                    }
                                ],
                            }
                        )
                        pending_calls.append((synthetic_id, fn_name, fn_args))
                if not pending_calls:
                    final_answer = assistant_msg.content or ""
                    break

                for call_id, fn_name, fn_args in pending_calls:
                    call_sig = (fn_name, json.dumps(fn_args, sort_keys=True))
                    if call_sig in seen_calls:
                        loop_breaks += 1
                        final_answer = f"Stopped: Duplicate tool call loop detected on '{fn_name}'."
                        break
                    seen_calls.add(call_sig)
                    mcp_result = await session.call_tool(fn_name, arguments=fn_args)
                    tool_output = "\n".join(
                        block.text for block in mcp_result.content if hasattr(block, "text")
                    )
                    is_error = tool_output.startswith(
                        ("Input validation error:", "Query rejected:", "Read rejected:", "SQLite error:")
                    )
                    if is_error:
                        self_corrections += 1

                    tool_calls_made.append(
                        {
                            "step": step + 1,
                            "tool": fn_name,
                            "args": fn_args,
                            "is_error": is_error,
                        }
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": tool_output,
                        }
                    )
                    if loop_breaks > 0:
                        break

            else:
                final_answer = "Stopped: Reached maximum reasoning steps without a final answer."

    latency_sec = round(time.perf_counter() - start_time, 2)
    return {
        "prompt": user_prompt,
        "model": model,
        "answer": final_answer,
        "tool_calls": tool_calls_made,
        "self_corrections": self_corrections,
        "fallback_recoveries": fallback_recoveries,
        "loop_breaks": loop_breaks,
        "latency_sec": latency_sec,
    }

async def main() -> None:
    test_question = (
        "Find the function display_inventory_record, check what file and lines it is on, "
        "and summarize what it does by reading its source code."
    )
    print(f"Running query on {DEFAULT_MODEL}...\n")
    result = await run_agent_query(test_question)
    print(f"Tools called: {[t['tool'] for t in result['tool_calls']]}")
    print(
        f"Self-corrections: {result['self_corrections']} | "
        f"Fallback recoveries: {result['fallback_recoveries']} | "
        f"Latency: {result['latency_sec']}s\n"
    )
    print("Final Answer:\n", result["answer"])

if __name__ == "__main__":
    asyncio.run(main())