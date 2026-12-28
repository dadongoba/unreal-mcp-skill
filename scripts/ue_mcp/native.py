"""Decode native UE tool results in either MCP response format."""
import json


def unpack(result):
    if not isinstance(result, dict):
        raise ValueError("Expected a native MCP response object")
    data = result.get("structuredContent")
    if data is None:
        for item in result.get("content") or []:
            if (isinstance(item, dict) and item.get("type") == "text"
                    and isinstance(item.get("text"), str)):
                try:
                    candidate = json.loads(item["text"])
                except ValueError:
                    continue
                if isinstance(candidate, dict) and "returnValue" in candidate:
                    data = candidate
                    break
    if not isinstance(data, dict) or "returnValue" not in data:
        raise ValueError("Missing native returnValue")
    return data["returnValue"]
