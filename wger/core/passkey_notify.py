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
Tell the administrator whenever anyone adds a passkey.

A passkey is a new way into an account, so the accounts listed in
WGER_SETTINGS['PASSKEY_NOTIFY_USERS'] (usernames or emails) get a short email
naming the account, the device name and the time. Nobody else is told, and
nothing about the key itself is sent.
"""

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db.models import Q
from django.dispatch import receiver
from django.utils import timezone

# Third Party
from allauth.mfa.models import Authenticator
from allauth.mfa.signals import authenticator_added


def recipients() -> list[str]:
    listed = [
        u.strip() for u in settings.WGER_SETTINGS.get('PASSKEY_NOTIFY_USERS', []) if u.strip()
    ]
    if not listed:
        return []
    query = Q()
    for name in listed:
        query |= Q(username__iexact=name) | Q(email__iexact=name)
    emails = User.objects.filter(query, is_active=True).exclude(email='')
    return sorted({e.lower() for e in emails.values_list('email', flat=True)})


@receiver(authenticator_added)
def notify_passkey_added(sender, request, user, authenticator, **kwargs):
    if authenticator.type != Authenticator.Type.WEBAUTHN:
        return
    to = recipients()
    if not to:
        return
    name = (authenticator.data or {}).get('name') or 'sin nombre'
    when = timezone.localtime().strftime('%d/%m/%Y %H:%M')
    send_mail(
        f'CatTrainer: {user.username} ha creado una passkey',
        (
            f'La cuenta «{user.username}» ha creado una passkey ({name}) el {when}.\n\n'
            'Si no te cuadra, puedes quitarla desde el panel de administración '
            '(MFA → Authenticators) y avisar a esa persona.\n'
        ),
        None,
        to,
    )
