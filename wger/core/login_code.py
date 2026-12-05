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
Second factor by email for trainers (Luis's decision: a code sent to the
address the account was registered with).

After a correct password, a trainer without a code gets a 6-digit code by
email and the login answers «email_code_required». The client asks for the
code and repeats the login with it in the X-Login-Code header. A code lasts
10 minutes, works once, allows 5 wrong tries, and at most 5 are sent an hour.
Only a hash of the code is kept (in the cache). Off unless
EMAIL_2FA_FOR_TRAINERS is set.

The email address cannot be changed through the public gateway (the API
serializer has it read-only and the gateway closes allauth's email routes),
so someone with only the password cannot redirect the codes.
"""

# Standard Library
import hashlib
import hmac
import secrets

# Django
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail


HEADER = 'HTTP_X_LOGIN_CODE'
TTL = 600
MAX_TRIES = 5
MAX_SENDS_PER_HOUR = 5


def required(user) -> bool:
    if not settings.WGER_SETTINGS.get('EMAIL_2FA_FOR_TRAINERS'):
        return False
    return bool(user.email) and (
        user.has_perm('gym.gym_trainer')
        or user.has_perm('gym.manage_gym')
        or user.has_perm('gym.manage_gyms')
    )


def _key(user) -> str:
    return f'login-code:{user.pk}'


def _sends_key(user) -> str:
    return f'login-code-sends:{user.pk}'


def _hash(user, code: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(), f'{user.pk}:{code}'.encode(), hashlib.sha256
    ).hexdigest()


def send_code(user) -> bool:
    """Email a new code; False when the hourly limit is reached."""
    cache.add(_sends_key(user), 0, timeout=3600)
    if cache.incr(_sends_key(user)) > MAX_SENDS_PER_HOUR:
        return False
    code = f'{secrets.randbelow(1_000_000):06d}'
    cache.set(_key(user), {'hash': _hash(user, code), 'tries': 0}, timeout=TTL)
    send_mail(
        'Tu código de acceso a CatTrainer',
        (
            f'Hola {user.username}:\n\n'
            f'Tu código para entrar en CatTrainer es: {code}\n\n'
            'Caduca en 10 minutos y solo sirve una vez.\n'
            'Si no has intentado entrar tú, cambia tu contraseña y avisa al administrador.\n'
        ),
        None,
        [user.email],
    )
    return True


def check_code(user, code: str) -> bool:
    entry = cache.get(_key(user))
    if not entry or not code.isdigit() or len(code) != 6:
        return False
    if hmac.compare_digest(entry['hash'], _hash(user, code)):
        cache.delete(_key(user))
        return True
    entry['tries'] += 1
    if entry['tries'] >= MAX_TRIES:
        cache.delete(_key(user))
    else:
        cache.set(_key(user), entry, timeout=TTL)
    return False


def verify_login(request, user) -> str | None:
    """None when the user may sign in, else the error code for the client."""
    if not required(user):
        return None
    code = (request.META.get(HEADER) or '').strip()
    if not code:
        return 'email_code_required' if send_code(user) else 'email_code_limit'
    return None if check_code(user, code) else 'email_code_invalid'
