import traceback
from typing import Any, Dict, List, Tuple, Type, Union

from flask import Response, current_app, g, jsonify
from werkzeug.exceptions import HTTPException
from werkzeug.routing import RoutingException

INTERNAL_ERROR = 'An internal error has occurred!'


def _database_errors() -> Tuple[Type[BaseException], ...]:
    errors: List[Type[BaseException]] = []
    try:
        import psycopg2
        errors.append(psycopg2.Error)
    except ImportError:
        pass
    try:
        import pymongo.errors
        errors.append(pymongo.errors.PyMongoError)
    except ImportError:
        pass
    return tuple(errors)


DATABASE_ERRORS = _database_errors()


def caused_by_database_error(error: BaseException) -> bool:
    seen = set()
    cause = error  # type: Any
    while cause is not None and id(cause) not in seen:
        if isinstance(cause, DATABASE_ERRORS):
            return True
        seen.add(id(cause))
        cause = cause.__cause__ or cause.__context__
    return False


class BaseError(Exception):
    code = 500
    description = 'Unhandled exception'

    def __init__(self, message, code=None, errors=None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.errors = errors
        self.request_id = None


class AlertaException(BaseError):
    pass


class RejectException(BaseError):
    """The alert was rejected because the format did not meet the required policy."""
    pass


class RateLimit(BaseError):
    """Too many alerts have been received for a resource or from an origin."""
    pass


class HeartbeatReceived(BaseError):
    """Alert was not processed because it was converted into a heartbeat."""

    def __init__(self, id):
        self.id = id
        super().__init__('Alert converted to Heartbeat')


class BlackoutPeriod(BaseError):
    """Alert was not processed because it was sent during a blackout period."""
    pass


class ForwardingLoop(BaseError):
    """Forwarding loop detected."""
    pass


class InvalidAction(BaseError):
    """Invalid or redundant action for the current alert status or severity."""
    pass


class NoCustomerMatch(BaseError):
    """There was no customer lookup found for the user or group."""
    pass


class ApiError(BaseError):
    pass


class BasicAuthError(BaseError):
    pass


class ExceptionHandlers:

    def register(self, app):
        from werkzeug.exceptions import default_exceptions
        for code in default_exceptions.keys():
            app.register_error_handler(code, handle_http_error)
        app.register_error_handler(ApiError, handle_api_error)
        app.register_error_handler(BasicAuthError, handle_basic_auth_error)
        app.register_error_handler(Exception, handle_exception)


def handle_http_error(error: HTTPException) -> Tuple[Response, int]:
    error.code = error.code or 500
    if error.code >= 500:
        current_app.logger.exception(error)
    return jsonify({
        'status': 'error',
        'message': str(error),
        'code': error.code,
        'errors': [
            error.description
        ],
        'requestId': g.request_id
    }), error.code


def handle_api_error(error: ApiError) -> Tuple[Response, int]:
    if error.code >= 500:
        current_app.logger.exception(error)
    hide_detail = error.code >= 500 and caused_by_database_error(error)
    return jsonify({
        'status': 'error',
        'message': INTERNAL_ERROR if hide_detail else error.message,
        'code': error.code,
        'errors': None if hide_detail else error.errors,
        'requestId': g.request_id
    }), error.code


def handle_basic_auth_error(error: BasicAuthError) -> Tuple[Response, int, Dict[str, Any]]:
    return jsonify({
        'status': 'error',
        'message': error.message,
        'code': error.code,
        'errors': error.errors,
        'requestId': g.request_id
    }), error.code, {'WWW-Authenticate': f"Basic realm={current_app.config['BASIC_AUTH_REALM']}"}


def handle_exception(error: Exception) -> Union[Tuple[Response, int], Exception]:
    # RoutingExceptions are used internally to trigger routing
    # actions, such as slash redirects raising RequestRedirect.
    if isinstance(error, RoutingException):
        return error

    current_app.logger.exception(error)
    current_app.logger.exception(traceback.format_exc())
    return jsonify({
        'status': 'error',
        'message': INTERNAL_ERROR,
        'code': 500,
        'errors': [],
        'requestId': g.request_id
    }), 500
