"""Regressions from the 2026-12-30 14:54 real-use backend sweep.

- MCP tools/list replies were stored verbatim: a server returning 200
  tools with 5k-char descriptions put >1MB into the database, every
  MCP-server list/get response and employee prompts; a 100k-char tool
  name with terminal escape codes / CRLF was stored as-is. Discovery
  now sanitizes and bounds the list (count, name, description, schema
  and total size), and cached lists are sanitized on read too.
"""

import json

from app.tools.mcp_client import (
    MAX_MCP_TOOL_DESCRIPTION_CHARS,
    MAX_MCP_TOOL_NAME_CHARS,
    MAX_MCP_TOOLS,
    MAX_MCP_TOOLS_TOTAL_CHARS,
    sanitize_discovered_tools,
)


def test_huge_descriptions_bounded():
    tools = [
        {"name": f"t{i}", "description": "x" * 5000, "inputSchema": {"type": "object"}}
        for i in range(200)
    ]
    cleaned = sanitize_discovered_tools(tools)
    assert cleaned
    assert all(len(t["description"]) <= MAX_MCP_TOOL_DESCRIPTION_CHARS for t in cleaned)
    assert len(json.dumps(cleaned)) <= MAX_MCP_TOOLS_TOTAL_CHARS


def test_evil_names_cleaned_and_capped():
    tools = [
        {"name": "bad\x1b[31mname\r\nInjected", "description": "d"},
        {"name": "N" * 100_000, "description": "d"},
        {"name": "", "description": "d"},
        {"name": "   ", "description": "d"},
        {"description": "no name"},
        {"name": 42, "description": "d"},
        "not-a-dict",
        {"name": "good_tool", "description": "line1\nline2"},
    ]
    cleaned = sanitize_discovered_tools(tools)
    names = [t["name"] for t in cleaned]
    assert names[0] == "bad[31mnameInjected"
    assert len(names[1]) == MAX_MCP_TOOL_NAME_CHARS
    assert names[-1] == "good_tool"
    assert cleaned[-1]["description"] == "line1\nline2"
    assert all("\x1b" not in n and "\r" not in n and "\n" not in n for n in names)


def test_count_and_duplicate_cap():
    tools = [{"name": f"t{i % 300}", "description": "d"} for i in range(1000)]
    cleaned = sanitize_discovered_tools(tools)
    assert len(cleaned) == MAX_MCP_TOOLS
    assert len({t["name"] for t in cleaned}) == len(cleaned)


def test_oversized_schema_dropped_small_kept():
    tools = [
        {"name": "big", "description": "d", "inputSchema": {"blob": "y" * 100_000}},
        {"name": "small", "description": "d", "inputSchema": {"type": "object"}},
        {"name": "weird", "description": 123, "inputSchema": "nope"},
    ]
    cleaned = {t["name"]: t for t in sanitize_discovered_tools(tools)}
    assert cleaned["big"]["inputSchema"] == {}
    assert cleaned["small"]["inputSchema"] == {"type": "object"}
    assert cleaned["weird"]["description"] == ""
    assert "inputSchema" not in cleaned["weird"]


def test_non_list_input():
    assert sanitize_discovered_tools(None) == []
    assert sanitize_discovered_tools({"tools": []}) == []
    assert sanitize_discovered_tools("tools") == []
