"""Serves our own tools over MCP, to the gateway only (compose.yaml: no published port).

Every other file of this folder is a connection. It holds TOOLS, a list of `tool(...)`, and may hold
NEEDS, the environment variables without which it is left out. Nothing to register here.
"""

import importlib
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROTOCOL = "2025-06-18"


class Refused(Exception):
    """Told to the model as it is: what went wrong, and what to do."""


def tool(function, description, properties=None, required=(), read_only=True):
    return {"function": function, "described": {
        "name": function.__name__, "description": description,
        "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required)},
        "annotations": {"readOnlyHint": read_only}}}


def load(folder):
    tools = {}
    for path in sorted(folder.glob("*.py")):
        if path.stem == "server":
            continue
        module = importlib.import_module(path.stem)
        if missing := [name for name in getattr(module, "NEEDS", ()) if not os.environ.get(name)]:
            print(f"{path.stem}: left out, no {', '.join(missing)}", flush=True)
            continue
        for item in module.TOOLS:
            tools[item["described"]["name"]] = item
        print(f"{path.stem}: ready", flush=True)
    return tools


def call(tools, name, arguments):
    refused = True
    if name not in tools:
        text = "Unknown tool."
    else:
        schema = tools[name]["described"]["inputSchema"]
        unknown = set(arguments) - set(schema["properties"])
        missing = [n for n in schema["required"] if arguments.get(n) in (None, "")]
        try:
            if unknown or missing:
                raise Refused(f"Wrong arguments: {', '.join(sorted(unknown) or missing)}.")
            text = tools[name]["function"](**arguments)
            refused = False
        except Refused as error:
            text = str(error)
        except Exception as error:  # Its message may hold what was read: only its kind is logged.
            print(f"{name}: {type(error).__name__}", file=sys.stderr, flush=True)
            text = "Failed: the service does not answer as expected. Say so, do not guess."
    return {"content": [{"type": "text", "text": text}], "isError": refused}


def answer(tools, message):
    method, parameters = message.get("method"), message.get("params") or {}
    if method == "initialize":
        result = {"protocolVersion": parameters.get("protocolVersion") or PROTOCOL,
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "home", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": [item["described"] for item in tools.values()]}
    elif method == "tools/call":
        result = call(tools, parameters.get("name"), parameters.get("arguments") or {})
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "Method not found"}}
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def handler(tools):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            self.reply(200 if self.path == "/healthz" else 405)

        def do_POST(self):
            try:
                message = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                if not isinstance(message, dict):
                    raise ValueError
            except ValueError:
                return self.reply(400)
            return self.reply(200, answer(tools, message)) if "id" in message else self.reply(202)

        def reply(self, status, body=None):
            data = json.dumps(body, ensure_ascii=False).encode() if body is not None else b""
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    return Handler


if __name__ == "__main__":
    # So that the connections import this very module.
    sys.modules["server"] = sys.modules["__main__"]
    ThreadingHTTPServer(("0.0.0.0", 8000), handler(load(Path(__file__).resolve().parent))).serve_forever()
