from typing import Iterable, List, Optional, Sequence

from flask import current_app, g

from alerta.exceptions import ApiError
from alerta.models.enums import ADMIN_SCOPES
from alerta.models.permission import Permission


def scopes_for(logins: Iterable[Optional[str]], roles: List[str]) -> Sequence[str]:
    """Scopes given at login to a user with any of these logins or e-mail addresses and these roles or group names."""
    admin_users = {a.lower() for a in current_app.config['ADMIN_USERS']}
    if any(login and str(login).lower() in admin_users for login in logins):
        return ADMIN_SCOPES
    return Permission.lookup(login='', roles=roles)


def require_scopes(scopes: Iterable[str], message: str = "Requested scope '{}' not in existing scopes: {}") -> None:
    for scope in scopes:
        if not Permission.is_in_scope(scope, have_scopes=g.scopes):
            raise ApiError(message.format(scope, ','.join(g.scopes)), 403)
