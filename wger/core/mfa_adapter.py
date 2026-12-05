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
Passkeys are a way in, not a lock.

allauth treats a WebAuthn key as a second factor: once someone has one, a
password login has to be confirmed with it too. Here a passkey is only a
faster sign-in (fingerprint, face or PIN on the person's own device), so a
password login stays as it was (ALTCHA, and the email code for trainers) and
losing the phone never locks anyone out. A TOTP app still works as a second
factor.
"""

# Third Party
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator


class WgerMFAAdapter(DefaultMFAAdapter):
    def is_mfa_enabled(self, user, types=None) -> bool:
        if user.is_anonymous:
            return False
        if types is None:
            types = [t for t in Authenticator.Type if t != Authenticator.Type.WEBAUTHN]
        types = [t for t in types if t != Authenticator.Type.WEBAUTHN]
        return bool(types) and super().is_mfa_enabled(user, types=types)
