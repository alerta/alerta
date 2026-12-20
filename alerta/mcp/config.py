import os

ALERTA_ENDPOINT = os.environ.get('ALERTA_ENDPOINT', 'http://localhost:8080')
ALERTA_API_KEY = os.environ.get('ALERTA_API_KEY', '')
ALERTA_MCP_ALLOW = os.environ.get('ALERTA_MCP_ALLOW', '')

LEVELS = ('read', 'write', 'admin')


def allowed_levels(value: str) -> set[str]:
    """Parse ALERTA_MCP_ALLOW, e.g. "write,admin". Read is always allowed; admin includes write."""
    levels = {'read'}
    for item in value.split(','):
        level = item.strip().lower()
        if not level:
            continue
        if level not in LEVELS:
            raise ValueError(f"ALERTA_MCP_ALLOW: unknown value '{item.strip()}', expected write or admin")
        levels.add(level)
    if 'admin' in levels:
        levels.add('write')
    return levels
