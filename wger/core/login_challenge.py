# -*- coding: utf-8 -*-

# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.


"""
Proof-of-work challenge for the login (ALTCHA format, https://altcha.org).

Bots that try many passwords (OWASP OAT-007/008) must solve one challenge per
attempt: the client searches the number whose SHA-256 with the salt gives the
challenge, about a second on a phone, a real cost at thousands of attempts.
No third party is involved: challenges are made and checked here, signed with
an HMAC key (env ALTCHA_HMAC_KEY). Without a key the check is off.

The client sends the solution as the X-Altcha header of the login request: a
base64 JSON {algorithm, challenge, number, salt, signature}. Each solution is
accepted once (kept in the cache until it expires).
"""

# Standard Library
import base64
import hashlib
import hmac
import json
import secrets
import time

# Django
from django.conf import settings
from django.core.cache import cache


ALGORITHM = 'SHA-256'
HEADER = 'HTTP_X_ALTCHA'
CACHE_PREFIX = 'altcha-used:'


def _key() -> str | None:
    return settings.WGER_SETTINGS.get('ALTCHA_HMAC_KEY') or None


def enabled() -> bool:
    return _key() is not None


def _sign(challenge: str) -> str:
    return hmac.new(_key().encode(), challenge.encode(), hashlib.sha256).hexdigest()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def create_challenge(now: float | None = None) -> dict:
    max_number = settings.WGER_SETTINGS.get('ALTCHA_MAX_NUMBER', 100_000)
    ttl = settings.WGER_SETTINGS.get('ALTCHA_TTL_SECONDS', 300)
    expires = int((now or time.time()) + ttl)
    salt = f'{secrets.token_hex(12)}?expires={expires}'
    number = secrets.randbelow(max_number)
    challenge = _sha256(f'{salt}{number}')
    return {
        'algorithm': ALGORITHM,
        'challenge': challenge,
        'maxnumber': max_number,
        'salt': salt,
        'signature': _sign(challenge),
    }


def _expires(salt: str) -> int | None:
    _, _, query = salt.partition('?')
    for part in query.split('&'):
        name, _, value = part.partition('=')
        if name == 'expires' and value.isdigit():
            return int(value)
    return None


def verify(payload: str | None, now: float | None = None) -> bool:
    """True for a correct, signed, unexpired solution that was not used before."""
    if not payload:
        return False
    try:
        data = json.loads(base64.b64decode(payload, validate=True))
        salt = str(data['salt'])
        challenge = str(data['challenge'])
        number = int(data['number'])
        signature = str(data['signature'])
    except (ValueError, KeyError, TypeError):
        return False
    if data.get('algorithm') != ALGORITHM:
        return False
    expires = _expires(salt)
    now = now or time.time()
    if expires is None or expires < now:
        return False
    if not hmac.compare_digest(_sign(challenge), signature):
        return False
    if not hmac.compare_digest(_sha256(f'{salt}{number}'), challenge):
        return False
    # Once only: cache.add fails if the key is already there.
    return cache.add(CACHE_PREFIX + signature, 1, timeout=max(int(expires - now), 1))


def check_request(request) -> bool:
    """True when the check is off or the request carries a valid solution."""
    if not enabled():
        return True
    return verify(request.META.get(HEADER))
