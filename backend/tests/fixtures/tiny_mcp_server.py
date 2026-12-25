#!/usr/bin/env python3
"""Tiny MCP test server for testing MCP client functionality.

A minimal JSON-RPC 2.0 server over stdio that exposes:
- echo {text} - echoes back the text
- list_files {path} - lists files in a path
"""

import json
import os
import sys


def handle_initialize(params):
    """Handle initialize request."""
    return {
        "protocolVersion": "2024-11-05",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "tiny-mcp-server", "version": "1.0.0"},
    }


def handle_list_tools():
    """Handle tools/list request."""
    return {
        "tools": [
            {
                "name": "echo",
                "description": "Echo back the provided text",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Text to echo"}
                    },
                    "required": ["text"]
                }
            },
            {
                "name": "list_files",
                "description": "List files and directories in a path",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path to list"}
                    },
                    "required": ["path"]
                }
            }
        ]
    }


def handle_call_tool(name, arguments):
    """Handle tools/call request."""
    if name == "echo":
        text = arguments.get("text", "")
        return {
            "content": [
                {"type": "text", "text": text}
            ],
            "isError": False
        }

    elif name == "list_files":
        path = arguments.get("path", ".")
        try:
            entries = []
            for entry in os.listdir(path):
                full_path = os.path.join(path, entry)
                entries.append({
                    "name": entry,
                    "type": "directory" if os.path.isdir(full_path) else "file",
                    "path": full_path
                })
            return {
                "content": [
                    {"type": "text", "text": json.dumps(entries, indent=2)}
                ],
                "isError": False
            }
        except FileNotFoundError:
            return {
                "content": [
                    {"type": "text", "text": f"Path not found: {path}"}
                ],
                "isError": True
            }
        except PermissionError:
            return {
                "content": [
                    {"type": "text", "text": f"Permission denied: {path}"}
                ],
                "isError": True
            }
        except Exception as e:
            return {
                "content": [
                    {"type": "text", "text": f"Error: {e}"}
                ],
                "isError": True
            }

    else:
        return {
            "content": [
                {"type": "text", "text": f"Unknown tool: {name}"}
            ],
            "isError": True
        }


def process_request(request):
    """Process a single JSON-RPC request."""
    method = request.get("method")
    params = request.get("params", {})
    request_id = request.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": handle_initialize(params)
        }

    elif method in ("initialized", "notifications/initialized"):
        # Notification, no response needed
        return None

    elif method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": handle_list_tools()
        }

    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments", {})
        result = handle_call_tool(name, arguments)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": result
        }

    else:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {
                "code": -32601,
                "message": f"Method not found: {method}"
            }
        }


def main():
    """Main entry point for the MCP server."""
    # Send initialized notification after receiving initialize
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            # Send error response
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32700,
                    "message": "Parse error"
                }
            }
            print(json.dumps(response), flush=True)
            continue

        response = process_request(request)

        # After initialize, send initialized notification
        if response and response.get("id") == 1 and response.get("result"):
            print(json.dumps({"jsonrpc": "2.0", "method": "initialized"}), flush=True)

        if response:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()