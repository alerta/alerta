import re
from typing import Any, Optional

ID_RE = re.compile(r'[A-Za-z0-9_.:-]{1,128}')


def valid_id(value: Any) -> Optional[str]:
    """Return a client-chosen ID if it is safe to use in a URL path, or None if there is none."""
    if value is None or value == '':
        return None
    if not isinstance(value, str) or not ID_RE.fullmatch(value) or value in ('.', '..'):
        raise ValueError("id must be 1 to 128 characters from A-Z, a-z, 0-9, '_', '.', ':' and '-', and not '.' or '..'")
    return value
