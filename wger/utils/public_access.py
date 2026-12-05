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
Accounts that may only be used from the tailnet, never from Internet.

The pilot's public gateway (gt-web deploy/gateway) sets ``X-GT-Public: 1`` on
every request it forwards, overwriting whatever the client sent. Requests
from the tailnet never carry it. Staff, superusers, gym managers and the
usernames or emails listed in ``WGER_SETTINGS['TAILNET_ONLY_USERS']`` are
refused when it is there: at login they get the same answer as a wrong
password (nothing tells an attacker the account exists), and their tokens
stop working through the gateway.
"""

# Django
from django.conf import settings

# Third Party
from rest_framework.exceptions import AuthenticationFailed


PUBLIC_HEADER = 'HTTP_X_GT_PUBLIC'


def from_public_gateway(request) -> bool:
    return request is not None and request.META.get(PUBLIC_HEADER) == '1'


def is_tailnet_only(user) -> bool:
    if user is None or not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser:
        return True
    listed = {
        u.strip().lower() for u in settings.WGER_SETTINGS.get('TAILNET_ONLY_USERS', []) if u.strip()
    }
    if user.username.lower() in listed or (user.email and user.email.lower() in listed):
        return True
    return user.has_perm('gym.manage_gym') or user.has_perm('gym.manage_gyms')


def refused_from_public(request, user) -> bool:
    return from_public_gateway(request) and is_tailnet_only(user)


def check_public_access(request, result):
    """For DRF authentication classes: refuse tailnet-only accounts from Internet."""
    if result is not None and refused_from_public(request, result[0]):
        raise AuthenticationFailed('Esta cuenta solo se puede usar desde la red privada.')
    return result
