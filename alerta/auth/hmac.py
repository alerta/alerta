import threading
import time
from collections import OrderedDict
from typing import Tuple

from flask import Request, current_app
from mohawk import Receiver

TIMESTAMP_SKEW = 300  # seconds


def get_credentials(key_id: str):
    credentials_map = {
        creds['key']: dict(
            id=creds['key'],  # access_key
            key=creds['secret'],  # secret_key
            algorithm=creds.get('algorithm', 'sha256')
        ) for creds in current_app.config['HMAC_AUTH_CREDENTIALS']}

    if key_id in credentials_map:
        return credentials_map[key_id]
    else:
        raise LookupError('Unknown sender')


class NonceCache:

    def __init__(self, ttl: int, max_size: int) -> None:
        self.ttl = ttl
        self.max_size = max_size
        self._expiry: 'OrderedDict[Tuple[str, str, str], float]' = OrderedDict()
        self._lock = threading.Lock()

    def seen(self, sender_id: str, nonce: str, timestamp: str) -> bool:
        key = (sender_id, nonce, timestamp)
        now = time.monotonic()
        with self._lock:
            while self._expiry and (len(self._expiry) >= self.max_size or next(iter(self._expiry.values())) < now):
                self._expiry.popitem(last=False)
            if key in self._expiry:
                return True
            self._expiry[key] = now + self.ttl
            return False


nonces = NonceCache(ttl=2 * TIMESTAMP_SKEW, max_size=100000)  # a timestamp up to the skew ahead stays valid for twice the skew


class HmacAuth:

    @staticmethod
    def authenticate(r: Request):
        return Receiver(
            get_credentials,
            r.headers.get('Authorization'),
            url=r.url,
            method=r.method,
            content=r.data,
            content_type=r.content_type,
            seen_nonce=nonces.seen,
            timestamp_skew_in_seconds=TIMESTAMP_SKEW
        )
