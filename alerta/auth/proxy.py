from flask import current_app, jsonify, request
from flask_cors import cross_origin

from alerta.auth.decorators import get_proxy_user
from alerta.auth.utils import create_token, get_customers
from alerta.exceptions import ApiError
from alerta.models.permission import Permission
from alerta.utils.audit import auth_audit_trail

from . import auth


@auth.route('/auth/proxy', methods=['OPTIONS', 'GET'])
@cross_origin(supports_credentials=True)
def proxy_login():
    username = request.headers.get(current_app.config['AUTH_PROXY_USER_HEADER'])
    if not current_app.config['AUTH_PROXY'] or not username:
        raise ApiError('proxy authentication required', 401)
    roles = request.headers.get(current_app.config['AUTH_PROXY_ROLES_HEADER'], '').split(current_app.config['AUTH_PROXY_ROLES_SEPARATOR'])

    user = get_proxy_user(username, roles)
    if user.status != 'active':
        raise ApiError(f'User {user.login} not active', 403)
    user.update_last_login()

    groups = [group.name for group in user.get_groups()]
    scopes = Permission.lookup(login=user.login, roles=roles)
    customers = get_customers(login=user.login, groups=groups)

    auth_audit_trail.send(current_app._get_current_object(), event='proxy-auth-login', message='user login via auth proxy',
                          user=user.login, customers=customers, scopes=scopes, roles=roles, groups=groups,
                          resource_id=user.id, type='user', request=request)

    token = create_token(user_id=user.id, name=user.name, login=user.login, provider='proxy',
                         customers=customers, scopes=scopes, roles=roles, groups=groups,
                         email=user.email, email_verified=user.email_verified)
    return jsonify(token=token.tokenize())
