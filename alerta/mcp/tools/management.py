from alerta.mcp.server import get_client, tool


@tool('read')
async def health_check() -> dict:
    """Check system health. Returns status 'ok' if the Alerta server and database are healthy, otherwise 'error' and the reason."""
    text, status_code = await get_client().get_text('/management/healthcheck')
    return {'status': 'ok' if status_code == 200 else 'error', 'message': text}


@tool('read')
async def get_status() -> dict:
    """Get Alerta server status including uptime, metrics, and version info."""
    return await get_client().get('/management/status')
