import os

from flask import Flask


class Config:

    def __init__(self, app: Flask = None) -> None:
        self.app = None
        if app:
            self.init_app(app)

    def init_app(self, app: Flask) -> None:
        config = self.get_user_config()
        app.config.update(config)

    @staticmethod
    def get_user_config():
        from flask import Config
        config = Config('/')

        config.from_object('alerta.settings')
        config.from_pyfile('/etc/alertad.conf', silent=True)
        config.from_envvar('ALERTA_SVR_CONF_FILE', silent=True)

        config['DEBUG'] = get_config('DEBUG', default=True, type=bool, config=config)
        config['BASE_URL'] = get_config('BASE_URL', default='', type=str, config=config)
        config['DASHBOARD_URL'] = get_config('DASHBOARD_URL', default='', type=str, config=config)
        config['USE_PROXYFIX'] = get_config('USE_PROXYFIX', default=False, type=bool, config=config)
        config['SECRET_KEY'] = get_config('SECRET_KEY', default='', type=str, config=config)

        database_url = (
            # The following database settings are deprecated.
            os.environ.get('MONGO_URI', None)
            or os.environ.get('MONGODB_URI', None)
            or os.environ.get('MONGOHQ_URL', None)
            or os.environ.get('MONGOLAB_URI', None)
        )
        # Use app config for DATABASE_URL if no env var from above override it
        config['DATABASE_URL'] = get_config('DATABASE_URL', default=database_url, type=str, config=config)
        config['DATABASE_NAME'] = get_config('DATABASE_NAME', default=None, type=str, config=config)
        config['DATABASE_SCHEMA'] = get_config('DATABASE_SCHEMA', default='public', type=str, config=config)

        config['AUTH_REQUIRED'] = get_config('AUTH_REQUIRED', default=None, type=bool, config=config)
        config['AUTH_PROVIDER'] = get_config('AUTH_PROVIDER', default=None, type=str, config=config)
        config['ADMIN_USERS'] = get_config('ADMIN_USERS', default=[], type=list, config=config)
        config['SIGNUP_ENABLED'] = get_config('SIGNUP_ENABLED', default=True, type=bool, config=config)
        config['CUSTOMER_VIEWS'] = get_config('CUSTOMER_VIEWS', default=False, type=bool, config=config)

        config['OAUTH2_CLIENT_ID'] = get_config('OAUTH2_CLIENT_ID', default=None, type=str, config=config)
        config['OAUTH2_CLIENT_SECRET'] = get_config('OAUTH2_CLIENT_SECRET', default=None, type=str, config=config)
        config['ALLOWED_EMAIL_DOMAINS'] = get_config('ALLOWED_EMAIL_DOMAINS', default=[], type=list, config=config)

        config['AZURE_TENANT'] = get_config('AZURE_TENANT', default=None, type=str, config=config)

        config['GITHUB_URL'] = get_config('GITHUB_URL', default=None, type=str, config=config)
        config['ALLOWED_GITHUB_ORGS'] = get_config('ALLOWED_GITHUB_ORGS', default=[], type=list, config=config)

        config['GITLAB_URL'] = get_config('GITLAB_URL', default=None, type=str, config=config)
        if 'ALLOWED_GITLAB_GROUPS' in os.environ:
            config['ALLOWED_OIDC_ROLES'] = get_config('ALLOWED_GITLAB_GROUPS', default=[], type=list, config=config)

        config['KEYCLOAK_URL'] = get_config('KEYCLOAK_URL', default=None, type=str, config=config)
        config['KEYCLOAK_REALM'] = get_config('KEYCLOAK_REALM', default=None, type=str, config=config)
        if 'ALLOWED_KEYCLOAK_ROLES' in os.environ:
            config['ALLOWED_OIDC_ROLES'] = get_config('ALLOWED_KEYCLOAK_ROLES', default=[], type=list, config=config)

        config['LDAP_BIND_PASSWORD'] = get_config('LDAP_BIND_PASSWORD', default=None, type=str, config=config)
        config['LDAP_USE_EMAIL_DOMAIN_WHITELIST'] = get_config('LDAP_USE_EMAIL_DOMAIN_WHITELIST', default=None, type=bool, config=config)

        config['OIDC_ISSUER_URL'] = get_config('OIDC_ISSUER_URL', default=None, type=str, config=config)
        oidc_scopes = get_config('OIDC_SCOPES', default=[], type=list, config=config)
        if isinstance(oidc_scopes, str):
            oidc_scopes = oidc_scopes.replace(',', ' ').split()
        config['OIDC_SCOPES'] = [s.strip() for s in oidc_scopes if s.strip()]
        config['ALLOWED_OIDC_ROLES'] = get_config('ALLOWED_OIDC_ROLES', default=[], type=list, config=config)
        config['OIDC_ACCEPT_ACCESS_TOKENS'] = get_config('OIDC_ACCEPT_ACCESS_TOKENS', default=False, type=bool, config=config)
        config['OIDC_ACCESS_TOKEN_AUDIENCE'] = get_config('OIDC_ACCESS_TOKEN_AUDIENCE', default=[], type=list, config=config)
        config['OIDC_ASSUME_EMAIL_VERIFIED'] = get_config('OIDC_ASSUME_EMAIL_VERIFIED', default=False, type=bool, config=config)

        config['CORS_ORIGINS'] = get_config('CORS_ORIGINS', default=[], type=list, config=config)

        config['MAIL_FROM'] = get_config('MAIL_FROM', default=None, type=str, config=config)
        config['SMTP_PASSWORD'] = get_config('SMTP_PASSWORD', default=None, type=str, config=config)

        config['GOOGLE_TRACKING_ID'] = get_config('GOOGLE_TRACKING_ID', default=None, type=str, config=config)

        config['CAS_SERVER'] = get_config('CAS_SERVER', default=None, type=str, config=config)
        config['CAS_VALIDATE_ROUTE'] = get_config('CAS_VALIDATE_ROUTE', default='/serviceValidate', type=str, config=config)
        config['CAS_ROLE_CLAIM'] = get_config('CAS_ROLE_CLAIM', default='roles', type=str, config=config)
        config['CAS_GROUP_CLAIM'] = get_config('CAS_GROUP_CLAIM', default='groups', type=str, config=config)
        config['CAS_RESPONSE_TYPE'] = get_config('CAS_RESPONSE_TYPE', default='AUTO', type=str, config=config)

        # housekeeping
        config['DELETE_EXPIRED_AFTER'] = (
            get_config('DEFAULT_EXPIRED_DELETE_HRS', default=0, type=int, config=config) * 60 * 60
            or get_config('HK_EXPIRED_DELETE_HRS', default=0, type=int) * 60 * 60
            or get_config('DELETE_EXPIRED_AFTER', default=None, type=int, config=config)
        )

        config['DELETE_INFO_AFTER'] = (
            get_config('DEFAULT_INFO_DELETE_HRS', default=0, type=int, config=config) * 60 * 60
            or get_config('HK_INFO_DELETE_HRS', default=0, type=int) * 60 * 60
            or get_config('DELETE_INFO_AFTER', default=None, type=int, config=config)
        )

        # plugins
        config['PLUGINS'] = get_config('PLUGINS', default=[], type=list, config=config)

        # blackout plugin
        config['BLACKOUT_DURATION'] = get_config('BLACKOUT_DURATION', default=None, type=int, config=config)
        config['NOTIFICATION_BLACKOUT'] = get_config('NOTIFICATION_BLACKOUT', default=None, type=bool, config=config)
        config['BLACKOUT_ACCEPT'] = get_config('BLACKOUT_ACCEPT', default=[], type=list, config=config)

        # reject plugin
        config['ORIGIN_BLACKLIST'] = get_config('ORIGIN_BLACKLIST', default=[], type=list, config=config)
        config['ALLOWED_ENVIRONMENTS'] = get_config('ALLOWED_ENVIRONMENTS', default=[], type=list, config=config)

        # webhooks
        config['DEFAULT_ENVIRONMENT'] = get_config('DEFAULT_ENVIRONMENT', default=None, type=str, config=config)
        config['PROMETHEUS_TEXT_ANNOTATIONS'] = get_config('PROMETHEUS_TEXT_ANNOTATIONS', default=['description', 'summary'], type=list, config=config)

        config['CLIPBOARD_TEMPLATE'] = get_config('CLIPBOARD_TEMPLATE', default=None, type=str, config=config)

        config['HISTORY_ON_DUPLICATE'] = get_config('HISTORY_ON_DUPLICATE', default=False, type=bool, config=config)
        config['TAGS_ON_DUPLICATE'] = get_config('TAGS_ON_DUPLICATE', default='merge', type=str, config=config)
        config['REQUIRE_NOTE_FOR_ACTIONS'] = get_config('REQUIRE_NOTE_FOR_ACTIONS', default=[], type=list, config=config)

        # Runtime config check
        if config['CUSTOMER_VIEWS'] and not config['AUTH_REQUIRED']:
            raise RuntimeError('Must enable authentication to use customer views')

        if config['CUSTOMER_VIEWS'] and not config['ADMIN_USERS']:
            raise RuntimeError('Customer views is enabled but there are no admin users')

        if config['TAGS_ON_DUPLICATE'] not in ('merge', 'replace'):
            raise RuntimeError(f"TAGS_ON_DUPLICATE must be 'merge' or 'replace', not \"{config['TAGS_ON_DUPLICATE']}\"")

        if config['DEFAULT_ENVIRONMENT'] not in config['ALLOWED_ENVIRONMENTS']:
            raise RuntimeError(f"Default environment \"{config['DEFAULT_ENVIRONMENT']}\" not in list of allowed environments")

        return config


def get_config(key, default=None, type=None, **kwargs):

    if key in os.environ:
        rv = os.environ[key]
        if type == bool:
            return rv.lower() in ['yes', 'on', 'true', 't', '1']
        elif type == list:
            return rv.split(',')
        elif type is not None:
            try:
                rv = type(rv)
            except ValueError:
                rv = default
        return rv

    try:
        rv = kwargs['config'].get(key, default)
    except KeyError:
        rv = default
    return rv
