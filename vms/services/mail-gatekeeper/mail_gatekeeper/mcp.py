"""MCP over HTTP, as far as Hermes needs it: a list of tools, and calls to them.

Each use has its own address and token, and only sees its own tools.

    POST /<use>/mcp      MCP
    GET  /<use>/waiting  asked by the script that runs before a job: is there something to do?
"""

import hmac
import json

from .log import log, log_error
from .mailbox import MailboxDown

PROTOCOL = "2025-06-18"
METHOD_NOT_FOUND, INVALID_REQUEST = -32601, -32600


class ToolError(Exception):
    """What the model is told when a tool refuses."""


class Door:
    """`uses`: name -> (token, toolset). A toolset has `tools`, a list of MCP tools, `call(name,
    arguments)`, which returns text or raises ToolError, and `waiting()` when a job depends on it."""

    def __init__(self, uses, called, failed):
        self._uses = uses
        self._called = called
        self._failed = failed

    def answer(self, method, url, headers, body):
        if (method, url.path) == ("GET", "/healthz"):
            return 200, {}
        _, _, rest = url.path.partition("/")
        name, _, action = rest.partition("/")
        token, toolset = self._uses.get(name, (None, None))
        if not token or not same(headers.get("Authorization") or "", f"Bearer {token}"):
            return 401, {"error": "unauthorized"}
        self._called()
        if (method, action) == ("GET", "waiting") and hasattr(toolset, "waiting"):
            return self._waiting(name, toolset)
        if action != "mcp":
            return 404, {"error": "not_found"}
        if method != "POST":
            return 405, {"error": "no_stream"}
        return self._message(name, toolset, body)

    def _waiting(self, name, toolset):
        try:
            return 200, {"waiting": toolset.waiting()}
        except MailboxDown as error:
            self._failed(name, error.cause)
            return 502, {"error": error.cause}
        except Exception as error:
            log_error("waiting_failed", error, use=name)
            self._failed(name, "internal_error")
            return 500, {"error": "internal_error"}

    def _message(self, name, toolset, body):
        if not isinstance(body, dict) or not isinstance(body.get("method"), str):
            return 400, _error(None, INVALID_REQUEST, "Invalid request")
        if "id" not in body:
            return 202, None  # A notification.
        parameters = body.get("params") if isinstance(body.get("params"), dict) else {}
        match body["method"]:
            case "initialize":
                result = {
                    "protocolVersion": parameters.get("protocolVersion") or PROTOCOL,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": f"mail-{name}", "version": "1"},
                }
            case "ping":
                result = {}
            case "tools/list":
                result = {"tools": toolset.tools}
            case "tools/call":
                result = self._call(name, toolset, parameters)
            case _:
                return 200, _error(body["id"], METHOD_NOT_FOUND, "Method not found")
        return 200, {"jsonrpc": "2.0", "id": body["id"], "result": result}

    def _call(self, use, toolset, parameters):
        tool, arguments = parameters.get("name"), parameters.get("arguments") or {}
        refused = True
        try:
            if tool not in [t["name"] for t in toolset.tools]:
                raise ToolError("Unknown tool.")
            if not isinstance(arguments, dict):
                raise ToolError("The arguments must be an object.")
            text = toolset.call(tool, arguments)
            refused = False
        except ToolError as error:
            log("tool_refused", use=use)
            text = str(error)
        except MailboxDown as error:
            self._failed(use, error.cause)
            text = "The mailbox does not answer. Stop here."
        except Exception as error:
            log_error("tool_failed", error, use=use)
            self._failed(use, "internal_error")
            text = "Something failed. Stop here."
        return {"content": [{"type": "text", "text": text}], "isError": refused}


def same(given, expected):
    return hmac.compare_digest(given.encode(errors="replace"), expected.encode())


def _error(identifier, code, message):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


def tool(name, description, properties=None, required=()):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": properties or {}, "required": list(required),
        "additionalProperties": False}}


def text_of(value):
    return json.dumps(value, ensure_ascii=False)
