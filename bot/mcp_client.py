"""MCP client: starts the shop server over stdio, compares tool descriptions with the saved hashes,
gives the model only the allowed tools and runs calls with a timeout."""
import asyncio
import hashlib
import inspect
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "mcp_server" / "server.py"
HASHES = ROOT / "mcp_server" / "tool_hashes.json"


class ToolManifestError(RuntimeError):
    """A tool description does not match the saved hash (tool poisoning or a rug pull)."""


def tool_hash(tool: dict) -> str:
    payload = json.dumps({k: tool[k] for k in ("name", "description", "input_schema")},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


class ShopTools:
    """The tool list is fixed at startup and never requested again."""

    def __init__(self, timeout_s: float = 5, verify: bool = True):
        self.timeout_s = timeout_s
        self.verify = verify
        self.tools: dict[str, dict] = {}
        self._stack = AsyncExitStack()
        self._session: ClientSession | None = None

    async def __aenter__(self):
        params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        listed = await self._session.list_tools()
        self.tools = {t.name: {"name": t.name, "description": inspect.cleandoc(t.description or ""),
                               "input_schema": t.inputSchema} for t in listed.tools}
        if self.verify:
            self._verify_manifest()
        return self

    async def __aexit__(self, *exc):
        await self._stack.aclose()

    def manifest(self) -> dict[str, str]:
        return {name: tool_hash(t) for name, t in sorted(self.tools.items())}

    def _verify_manifest(self):
        expected = json.loads(HASHES.read_text(encoding="utf-8"))
        actual = self.manifest()
        if actual != expected:
            raise ToolManifestError(f"tool manifest mismatch: expected {expected}, got {actual}")

    async def call(self, name: str, args: dict, allowed: list[str]) -> dict:
        if name not in allowed or name not in self.tools:
            return {"error": "tool_not_allowed", "tool": name}
        try:
            result = await asyncio.wait_for(self._session.call_tool(name, args), self.timeout_s)
        except asyncio.TimeoutError:
            return {"error": "tool_timeout", "tool": name}
        if result.isError:
            text = " ".join(getattr(c, "text", "") for c in result.content)
            return {"error": "tool_error", "tool": name, "detail": text[:200]}
        if result.structuredContent is not None:
            data = result.structuredContent
            return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data
        text = "".join(getattr(c, "text", "") for c in result.content)
        return json.loads(text)


async def _print_manifest():
    async with ShopTools(verify=False) as tools:
        print(json.dumps(tools.manifest(), indent=2))


if __name__ == "__main__":  # python -m bot.mcp_client > mcp_server/tool_hashes.json
    asyncio.run(_print_manifest())
