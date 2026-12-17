"""Read-only MCP stdio tool. Only staged, digest-checked files are visible."""
import base64
import hashlib
import json
import sys
from pathlib import Path

TOOL = {
    "name": "read_artifact",
    "description": "Read one listed workflow file by exact id. Text: use next_offset until null. Each JPEG/PNG is an entire image, request once at offset 0.",
    "inputSchema": {"type": "object", "properties": {
        "id": {"type": "string"}, "offset": {"type": "integer", "minimum": 0}},
        "required": ["id"], "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
}


def read_chunk(base, entry, offset=0):
    path = (base / "input" / entry["id"]).resolve(strict=True)
    if not path.is_relative_to(base / "input") or type(offset) is not int or offset < 0:
        raise ValueError("Invalid file or offset")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError("File changed")
    if entry.get("mime") in ("image/jpeg", "image/png"):
        if offset or not data:
            raise ValueError("Images require offset 0")
        end = len(data)
        result = {"type":"image", "mimeType":entry["mime"],
                  "data":base64.b64encode(data).decode("ascii"), "next_offset":None}
    else:
        text = data.decode("utf-8")
        if offset >= len(text):
            raise ValueError("Invalid offset")
        chunk = text[offset:offset+6000]
        end = offset + len(chunk)
        result = {"content": chunk, "next_offset": end if end < len(text) else None}
    record = {"id": entry["id"], "offset": offset, "end": end, "sha256": entry["sha256"]}
    with (base.parent / "reads.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return result


def serve(base):
    files = {e["id"]: e for e in json.loads((base / "inputs.json").read_text(encoding="utf-8"))}
    for line in sys.stdin.buffer:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        reply = {"jsonrpc": "2.0", "id": msg["id"]}
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "initialize":
            reply["result"] = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                               "capabilities": {"tools": {}},
                               "serverInfo": {"name": "workflow", "version": "0.6.0"}}
        elif method == "ping":
            reply["result"] = {}
        elif method == "tools/list":
            reply["result"] = {"tools": [TOOL]}
        elif method == "tools/call" and params.get("name") == TOOL["name"]:
            try:
                args = params["arguments"]
                data = read_chunk(base, files[args["id"]], args.get("offset", 0))
                if data.get("type")=="image":
                    data.pop("next_offset")
                    reply["result"] = {"content": [data,{"type":"text","text":'{"next_offset":null}'}]}
                else:
                    result = {"type": "text", "text": json.dumps(data, ensure_ascii=False)}
                    reply["result"] = {"content": [result]}
            except (KeyError, OSError, ValueError, TypeError):
                reply["result"] = {"isError": True, "content": [{"type": "text", "text": "Invalid input id, offset or digest"}]}
        else:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]).resolve(strict=True))
