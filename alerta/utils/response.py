from urllib.parse import urljoin

from flask import current_app, request


def jsonp(func):
    """JSONP is no longer supported: the callback parameter is ignored."""
    return func


def absolute_url(path: str = '') -> str:
    try:
        base_url = current_app.config['BASE_URL'] or request.url_root
    except Exception:
        base_url = '/'
    return urljoin(base_url.rstrip('/') + '/', path.lstrip('/')) if path else base_url


def base_url():
    return absolute_url(path='')
