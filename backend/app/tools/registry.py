"""Tool registry: manifests and built-in tool definitions."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolManifest:
    """Immutable tool manifest with metadata for discovery and validation."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema for tool parameters
    permissions: list[str] = field(default_factory=list)  # Required permission scopes
    risk: str = "low"  # low | medium | high
    source: str = "builtin"  # builtin | mcp


# JSON Schema for filesystem.read
_FILESYSTEM_READ_PARAMS = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "Absolute path to read"}
    },
    "required": ["path"],
    "additionalProperties": False,
}

# JSON Schema for filesystem.write
_FILESYSTEM_WRITE_PARAMS = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "Absolute path to write"},
        "content": {"type": "string", "description": "Content to write"}
    },
    "required": ["path", "content"],
    "additionalProperties": False,
}

# JSON Schema for filesystem.list
_FILESYSTEM_LIST_PARAMS = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "Absolute path to list"}
    },
    "required": ["path"],
    "additionalProperties": False,
}

# JSON Schema for web.fetch
_WEB_FETCH_PARAMS = {
    "type": "object",
    "properties": {
        "url": {"type": "string", "format": "uri", "description": "URL to fetch (GET only)"}
    },
    "required": ["url"],
    "additionalProperties": False,
}

# JSON Schema for web.search
_WEB_SEARCH_PARAMS = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "Search query"}
    },
    "required": ["query"],
    "additionalProperties": False,
}

# JSON Schema for code.execute
_CODE_EXECUTE_PARAMS = {
    "type": "object",
    "properties": {
        "language": {"type": "string", "enum": ["python"], "default": "python"},
        "code": {"type": "string", "description": "Python code to execute"}
    },
    "required": ["code"],
    "additionalProperties": False,
}


# Built-in tool registry
BUILTIN_TOOLS: dict[str, ToolManifest] = {
    "filesystem.read": ToolManifest(
        name="filesystem.read",
        description="Read the contents of a file from the filesystem",
        parameters=_FILESYSTEM_READ_PARAMS,
        permissions=["filesystem.read"],
        risk="low",
        source="builtin",
    ),
    "filesystem.write": ToolManifest(
        name="filesystem.write",
        description="Write content to a file on the filesystem",
        parameters=_FILESYSTEM_WRITE_PARAMS,
        permissions=["filesystem.write"],
        risk="medium",
        source="builtin",
    ),
    "filesystem.list": ToolManifest(
        name="filesystem.list",
        description="List files and directories at a given path",
        parameters=_FILESYSTEM_LIST_PARAMS,
        permissions=["filesystem.read"],
        risk="low",
        source="builtin",
    ),
    "web.fetch": ToolManifest(
        name="web.fetch",
        description="Fetch content from a URL (HTTP GET only)",
        parameters=_WEB_FETCH_PARAMS,
        permissions=["web.fetch"],
        risk="medium",
        source="builtin",
    ),
    "web.search": ToolManifest(
        name="web.search",
        description="Search the web using DuckDuckGo HTML endpoint",
        parameters=_WEB_SEARCH_PARAMS,
        permissions=["web.search"],
        risk="medium",
        source="builtin",
    ),
    "code.execute": ToolManifest(
        name="code.execute",
        description="Execute Python code in a sandboxed environment",
        parameters=_CODE_EXECUTE_PARAMS,
        permissions=["code.execute"],
        risk="high",
        source="builtin",
    ),
}


def get_manifest(tool_name: str) -> ToolManifest | None:
    """Get a tool manifest by name."""
    return BUILTIN_TOOLS.get(tool_name)


def list_manifests() -> list[ToolManifest]:
    """List all built-in tool manifests."""
    return list(BUILTIN_TOOLS.values())