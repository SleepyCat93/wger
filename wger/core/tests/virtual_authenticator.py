#  This file is part of wger Workout Manager <https://github.com/wger-project>.
#
#  wger Workout Manager is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Affero General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  wger Workout Manager is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Affero General Public License for more details.
#
#  You should have received a copy of the GNU Affero General Public License
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""
A software passkey for tests: what a phone or a laptop does when the browser
calls navigator.credentials.create() / .get(), with an ES256 key in memory.
"""

# Standard Library
import hashlib
import json
import os
import struct

# Third Party
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.utils import (
    websafe_decode,
    websafe_encode,
)
from fido2.webauthn import (
    AttestationObject,
    AttestedCredentialData,
    AuthenticatorData,
)


FLAG_UP = 0x01
FLAG_UV = 0x04
FLAG_AT = 0x40


class VirtualAuthenticator:
    def __init__(self, rp_id='testserver', origin='https://testserver'):
        self.rp_id = rp_id
        self.origin = origin
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(32)
        self.user_handle = None
        self.counter = 0

    def _rp_hash(self, rp_id=None):
        return hashlib.sha256((rp_id or self.rp_id).encode()).digest()

    def _client_data(self, kind, challenge, origin=None):
        return json.dumps(
            {'type': kind, 'challenge': challenge, 'origin': origin or self.origin},
            separators=(',', ':'),
        ).encode()

    def create(self, options, user_verified=True):
        """The answer to navigator.credentials.create() for these options."""
        public_key = options.get('publicKey', options)
        self.user_handle = public_key['user']['id']
        client_data = self._client_data('webauthn.create', public_key['challenge'])
        cose_key = ES256.from_cryptography_key(self.key.public_key())
        attested = AttestedCredentialData.create(b'\0' * 16, self.credential_id, cose_key)
        flags = FLAG_UP | FLAG_AT | (FLAG_UV if user_verified else 0)
        auth_data = AuthenticatorData.create(self._rp_hash(), flags, 0, attested)
        attestation = AttestationObject.create('none', auth_data, {})
        cred_id = websafe_encode(self.credential_id)
        return {
            'id': cred_id,
            'rawId': cred_id,
            'type': 'public-key',
            'authenticatorAttachment': 'platform',
            'response': {
                'clientDataJSON': websafe_encode(client_data),
                'attestationObject': websafe_encode(bytes(attestation)),
                'transports': ['internal', 'hybrid'],
            },
            'clientExtensionResults': {'credProps': {'rk': True}},
        }

    def get(self, options, user_verified=True, origin=None, rp_id=None):
        """The answer to navigator.credentials.get() for these options."""
        public_key = options.get('publicKey', options)
        self.counter += 1
        client_data = self._client_data('webauthn.get', public_key['challenge'], origin)
        flags = FLAG_UP | (FLAG_UV if user_verified else 0)
        auth_data = self._rp_hash(rp_id) + bytes([flags]) + struct.pack('>I', self.counter)
        signature = self.key.sign(
            auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256())
        )
        cred_id = websafe_encode(self.credential_id)
        return {
            'id': cred_id,
            'rawId': cred_id,
            'type': 'public-key',
            'authenticatorAttachment': 'platform',
            'response': {
                'clientDataJSON': websafe_encode(client_data),
                'authenticatorData': websafe_encode(auth_data),
                'signature': websafe_encode(signature),
                'userHandle': self.user_handle,
            },
            'clientExtensionResults': {},
        }


def decode(value: str) -> bytes:
    return websafe_decode(value)
