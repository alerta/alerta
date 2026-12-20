import argparse
from contextlib import asynccontextmanager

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


from alerta.mcp import resources  # noqa: E402, F401
# Register all tools
from alerta.mcp.tools import (admin, alerts, blackouts,  # noqa: E402, F401
                              bulk, heartbeats, management)


def main():
    parser = argparse.ArgumentParser(
        prog='alerta-mcp',
        description='MCP server for the Alerta API.',
        epilog='Set ALERTA_API_URL (default http://localhost:8080) and ALERTA_API_KEY. '
               'The http transport listens on 127.0.0.1:8000 and does not authenticate clients.',
    )
    parser.add_argument('transport', nargs='?', choices=['stdio', 'http'], default='stdio',
                        help='stdio (default) or streamable HTTP')
    args = parser.parse_args()
    if args.transport == 'http':
        mcp.run(transport='streamable-http')
    else:
        mcp.run(transport='stdio')


if __name__ == '__main__':
    main()
