import argparse
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from mcp.types import ToolAnnotations

from alerta.mcp import config
from alerta.mcp.client import AlertaClient
from alerta.mcp.compat import FastMCP

_client: AlertaClient | None = None
_sessions = 0


@asynccontextmanager
async def lifespan(server: FastMCP):
    global _client, _sessions
    _sessions += 1
    try:
        yield
    finally:
        _sessions -= 1
        if _sessions == 0 and _client is not None:
            await _client.close()
            _client = None


mcp = FastMCP(
    name='Alerta',
    instructions='MCP server for Alerta alert monitoring system. Query, manage, and interact with alerts, blackouts, heartbeats, and admin resources.',
    lifespan=lifespan,
)


def get_client() -> AlertaClient:
    global _client
    if _client is None:
        _client = AlertaClient()
    return _client


_tools: list[tuple[str, Callable[..., Any]]] = []


def tool(level: str):
    """Mark a function as an MCP tool needing the given level: read, write or admin."""
    if level not in config.LEVELS:
        raise ValueError(f'unknown tool level: {level}')

    def register(fn):
        _tools.append((level, fn))
        return fn
    return register


def add_tools(server: FastMCP, levels: set[str]) -> None:
    for level, fn in _tools:
        if level in levels:
            server.add_tool(fn, annotations=ToolAnnotations.model_validate({'readOnlyHint': level == 'read'}))


from alerta.mcp import resources  # noqa: E402, F401
# Register all tools
from alerta.mcp.tools import (admin, alerts, blackouts,  # noqa: E402, F401
                              bulk, heartbeats, management)


def main():
    parser = argparse.ArgumentParser(
        prog='alerta-mcp',
        description='MCP server for the Alerta API, over stdio.',
        epilog='Set ALERTA_ENDPOINT (default http://localhost:8080) and ALERTA_API_KEY. '
               'Tools only read unless ALERTA_MCP_ALLOW is set: write adds tools that change alerts, '
               'blackouts and heartbeats; admin adds tools for users, groups, customers, permissions '
               'and API keys, and includes write. Example: ALERTA_MCP_ALLOW=write,admin',
    )
    parser.parse_args()
    try:
        levels = config.allowed_levels(config.ALERTA_MCP_ALLOW)
    except ValueError as e:
        parser.error(str(e))
    add_tools(mcp, levels)
    mcp.run(transport='stdio')


if __name__ == '__main__':
    main()
