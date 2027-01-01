import argparse, asyncio, os, httpx
from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    parser.parse_args()
    key = os.environ.get("INTENTSQL_MCP_TOKEN")
    if not key:
        raise SystemExit("Set INTENTSQL_MCP_TOKEN from the integration center.")
    headers = {
        "Authorization": "Bearer " + key,
        "Accept": "application/json, text/event-stream",
    }
    async with (
        stdio_server() as (reader, writer),
        httpx.AsyncClient(headers=headers, timeout=90, trust_env=False) as client,
    ):
        async for item in reader:
            if isinstance(item, Exception):
                continue
            payload = item.message.model_dump(
                mode="json", by_alias=True, exclude_none=True
            )
            try:
                r = await client.post("http://127.0.0.1:8000/mcp", json=payload)
            except httpx.HTTPError:
                r = None
            if r is not None and r.is_success and r.content:
                data = r.json()
                if payload.get("method") == "initialize" and "result" in data:
                    client.headers["MCP-Protocol-Version"] = data["result"][
                        "protocolVersion"
                    ]
            elif "id" in payload:
                data = {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "error": {
                        "code": -32001,
                        "message": "IntentSQL access unavailable",
                    },
                }
            else:
                continue
            await writer.send(SessionMessage(JSONRPCMessage.model_validate(data)))


if __name__ == "__main__":
    asyncio.run(main())
