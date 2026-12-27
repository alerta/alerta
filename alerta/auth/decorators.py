import base64
import re
from functools import wraps
from typing import TYPE_CHECKING
from uuid import uuid4

import mohawk
from flask import current_app, g, request
from jwt import (DecodeError, ExpiredSignatureError, InvalidAudienceError,
                 InvalidTokenError)

from alerta.auth.hmac import HmacAuth
from alerta.auth.utils import get_customers, not_authorized
from alerta.exceptions import ApiError, BasicAuthError
from alerta.models.key import ApiKey
from alerta.models.permission import Permission
from alerta.models.token import Jwt
from alerta.models.user import User

if TYPE_CHECKING:
    from typing import List  # noqa

    from alerta.models.enums import Scope  # noqa

# An empty customer list means every customer; this name matches none.
NO_CUSTOMER = str(uuid4())


def get_proxy_user(username: str, roles: 'List[str]') -> User:
    user = User.find_by_username(username)
    if user:
        return user
    if not current_app.config['AUTH_PROXY_AUTO_SIGNUP']:
        raise ApiError('user auto-signup is disabled', 403)
    try:
        return User(name=username, login=username, password='', email=None, roles=roles, text='Proxy user').create()
    except Exception as e:
        current_app.logger.exception(e)
        raise ApiError('create user failed', 500)


def permission(scope=None):
    def decorated(f):
        @wraps(f)
        def wrapped(*args, **kwargs):

            # API Key (Authorization: Key <key>)
            if 'Authorization' in request.headers and request.headers['Authorization'].startswith('Key '):
                auth_header = request.headers['Authorization']
                m = re.match(r'Key (\S+)', auth_header)
                key = m.group(1) if m else None
            # API Key (X-API-Key: <key>)
            elif 'X-API-Key' in request.headers:
                key = request.headers['X-API-Key']
            # API Key (/foo?api-key=<key>)
            else:
                key = request.args.get('api-key', None)

            if key:
                key_info = ApiKey.verify_key(key)
                if not key_info:
                    raise ApiError(f"API key parameter '{key}' is invalid", 401)
                key_user = User.find_by_username(key_info.user)
                if key_user and not key_user.is_active:
                    raise ApiError(f'User {key_info.user} not active', 403)
                g.user_id = None
                g.login = key_info.user
                g.customers = [key_info.customer] if key_info.customer else []
                g.scopes = key_info.scopes  # type: List[Scope]

                if not Permission.is_in_scope(scope, have_scopes=g.scopes):
                    raise ApiError(f'Missing required scope: {scope}', 403)
                else:
                    return f(*args, **kwargs)

            # Hawk HMAC Signature (Authorization: Hawk mac=...)
            if request.headers.get('Authorization', '').startswith('Hawk'):
                try:
                    receiver = HmacAuth.authenticate(request)
                except mohawk.exc.HawkFail as e:
                    raise ApiError(str(e), 401)

                g.user_id = None
                g.login = receiver.parsed_header.get('id')
                g.customers = []
                g.scopes = current_app.config['HMAC_AUTH_SCOPES']

                if not Permission.is_in_scope(scope, have_scopes=g.scopes):
                    raise ApiError(f'Missing required scope: {scope}', 403)
                else:
                    return f(*args, **kwargs)

            # Bearer Token
            auth_header = request.headers.get('Authorization', '')
            m = re.match(r'Bearer (\S+)', auth_header)
            token = m.group(1) if m else None

            if token:
                try:
                    jwt = Jwt.parse(token)
                except DecodeError:
                    raise ApiError('Token is invalid', 401)
                except ExpiredSignatureError:
                    raise ApiError('Token has expired', 401)
                except InvalidAudienceError:
                    raise ApiError('Invalid audience', 401)
                except InvalidTokenError:
                    raise ApiError('Token is invalid', 401)
                g.user_id = jwt.oid or jwt.subject
                g.login = jwt.preferred_username
                g.customers = jwt.customers
                g.scopes = jwt.scopes  # type: List[Scope]

                token_user = User.find_by_id(g.user_id) if g.user_id else None
                if not token_user:
                    raise ApiError('Token user does not exist', 401)
                if not token_user.is_active:
                    raise ApiError(f'User {token_user.login} not active', 403)

                if not Permission.is_in_scope(scope, have_scopes=g.scopes):
                    raise ApiError(f'Missing required scope: {scope}', 403)
                else:
                    return f(*args, **kwargs)

            # AuthProxy
            proxy_user_header = current_app.config['AUTH_PROXY_USER_HEADER']
            proxy_roles_header = current_app.config['AUTH_PROXY_ROLES_HEADER']
            proxy_roles_header_sep = current_app.config['AUTH_PROXY_ROLES_SEPARATOR']

            if current_app.config['AUTH_PROXY'] and proxy_user_header in request.headers:
                username = request.headers[proxy_user_header]
                roles = request.headers.get(proxy_roles_header, '').split(proxy_roles_header_sep)

                user = get_proxy_user(username, roles)
                if not user.is_active:
                    raise BasicAuthError(f'User {user.login} not active', 403)

                g.user_id = user.id
                g.login = user.login
                g.customers = get_customers(user.login, groups=[group.name for group in user.get_groups()])
                g.scopes = Permission.lookup(user.login, roles=roles)  # type: List[Scope]

                if not Permission.is_in_scope(scope, have_scopes=g.scopes):
                    raise BasicAuthError(f'Missing required scope: {scope}', 403)
                else:
                    return f(*args, **kwargs)

            # Basic Auth
            auth_header = request.headers.get('Authorization', '')
            m = re.match(r'Basic (\S+)', auth_header)
            credentials = m.group(1) if m else None

            if credentials:
                try:
                    username, password = base64.b64decode(credentials).decode('utf-8').split(':', 1)
                except Exception as e:
                    raise BasicAuthError('Invalid credentials', 400, errors=[str(e)])

                user = User.check_credentials(username, password)
                if not user:
                    raise BasicAuthError('Authorization required', 401)

                if not user.is_active:
                    raise BasicAuthError(f'User {user.login} not active', 403)

                if current_app.config['EMAIL_VERIFICATION'] and not user.email_verified:
                    raise BasicAuthError('email not verified', 401)

                if not_authorized('ALLOWED_EMAIL_DOMAINS', groups=[user.domain]):
                    raise BasicAuthError('Unauthorized domain', 403)

                g.user_id = user.id
                g.login = user.email
                g.customers = get_customers(user.email, groups=[user.domain])
                g.scopes = Permission.lookup(user.email, roles=user.roles)  # type: List[Scope]

                if not Permission.is_in_scope(scope, have_scopes=g.scopes):
                    raise BasicAuthError(f'Missing required scope: {scope}', 403)
                else:
                    return f(*args, **kwargs)

            # auth not required
            if not current_app.config['AUTH_REQUIRED']:
                g.user_id = None
                g.login = None
                g.customers = []
                g.scopes = []  # type: List[Scope]
                return f(*args, **kwargs)

            # auth required for admin/write, but readonly is allowed
            if current_app.config['AUTH_REQUIRED'] and current_app.config['ALLOW_READONLY']:
                if Permission.is_in_scope(scope, have_scopes=current_app.config['READONLY_SCOPES']):
                    g.user_id = None
                    g.login = None
                    g.customers = [NO_CUSTOMER] if current_app.config['CUSTOMER_VIEWS'] else []
                    g.scopes = current_app.config['READONLY_SCOPES']
                    return f(*args, **kwargs)

            raise ApiError('Missing authorization API Key or Bearer Token', 401)

        return wrapped
    return decorated
