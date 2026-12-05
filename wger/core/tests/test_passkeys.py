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

# Standard Library
import re

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import (
    Client,
    override_settings,
)

# Third Party
from allauth.mfa.models import Authenticator

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.core.tests.virtual_authenticator import VirtualAuthenticator


LOGIN = '/allauth/app/v1/auth/login'
PASSKEYS = '/allauth/app/v1/account/authenticators/webauthn'
PASSKEY_LOGIN = '/allauth/app/v1/auth/webauthn/login'
REAUTHENTICATE = '/allauth/app/v1/auth/reauthenticate'
PUBLIC = {'HTTP_X_GT_PUBLIC': '1'}


@override_settings(MFA_ALLOW_UNVERIFIED_EMAIL=True)
class PasskeyTestCase(WgerTestCase):
    """Sign in with a passkey (fingerprint, face or PIN) instead of the password."""

    def setUp(self):
        super().setUp()
        cache.clear()

    def password_login(self, username='test', client=None, **headers):
        return (client or Client()).post(
            LOGIN,
            {'username': username, 'password': f'{username}{username}'},
            content_type='application/json',
            **headers,
        )

    def add_passkey(self, username='test'):
        token = self.password_login(username).json()['meta']['access_token']
        auth = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
        client = Client()
        # Adding a passkey asks for the password again first
        self.assertEqual(client.get(f'{PASSKEYS}?passwordless', **auth).status_code, 401)
        again = client.post(
            REAUTHENTICATE,
            {'password': f'{username}{username}'},
            content_type='application/json',
            **auth,
        )
        self.assertEqual(again.status_code, 200, again.content)
        options = client.get(f'{PASSKEYS}?passwordless', **auth)
        self.assertEqual(options.status_code, 200, options.content)
        device = VirtualAuthenticator()
        response = client.post(
            PASSKEYS,
            {
                'name': 'Mi móvil',
                'credential': device.create(options.json()['data']['creation_options']),
            },
            content_type='application/json',
            **auth,
        )
        self.assertEqual(response.status_code, 200, response.content)
        return device

    def passkey_login(self, device, **kwargs):
        headers = kwargs.pop('headers', {})
        client = Client()
        options = client.get(PASSKEY_LOGIN, **headers)
        self.assertEqual(options.status_code, 200, options.content)
        answer = device.get(options.json()['data']['request_options'], **kwargs)
        # The challenge is kept in the session the GET answer names
        session = {'HTTP_X_SESSION_TOKEN': options.json()['meta']['session_token']}
        return client.post(
            PASSKEY_LOGIN,
            {'credential': answer},
            content_type='application/json',
            **headers,
            **session,
        )

    def test_passkey_login_gives_tokens(self):
        device = self.add_passkey()
        response = self.passkey_login(device)
        self.assertEqual(response.status_code, 200, response.content)
        meta = response.json()['meta']
        self.assertTrue(meta['access_token'])
        self.assertTrue(meta['refresh_token'])
        self.assertEqual(response.json()['data']['user']['username'], 'test')

    def test_passkey_is_stored_as_a_public_key_only(self):
        self.add_passkey()
        authenticator = Authenticator.objects.get(
            user__username='test', type=Authenticator.Type.WEBAUTHN
        )
        self.assertEqual(authenticator.data['name'], 'Mi móvil')
        self.assertNotIn('private', str(authenticator.data).lower())

    def test_login_needs_the_fingerprint_or_pin(self):
        device = self.add_passkey()
        response = self.passkey_login(device, user_verified=False)
        self.assertNotEqual(response.status_code, 200)

    def test_login_from_another_site_is_refused(self):
        device = self.add_passkey()
        response = self.passkey_login(device, origin='https://evil.example')
        self.assertNotEqual(response.status_code, 200)

    def test_password_login_unchanged_after_adding_a_passkey(self):
        self.add_passkey()
        response = self.password_login()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['meta']['access_token'])

    def test_public_gateway_lets_members_in(self):
        device = self.add_passkey()
        response = self.passkey_login(device, headers=PUBLIC)
        self.assertEqual(response.status_code, 200, response.content)

    def test_public_gateway_keeps_tailnet_only_accounts_out(self):
        device = self.add_passkey('admin')
        response = self.passkey_login(device, headers=PUBLIC)
        self.assertNotEqual(response.status_code, 200)
        self.assertNotIn('access_token', response.json().get('meta', {}))
        # From the tailnet the same passkey works
        self.assertEqual(self.passkey_login(device).status_code, 200)

    def test_listed_account_kept_out_of_public_gateway(self):
        device = self.add_passkey()
        listed = {**settings.WGER_SETTINGS, 'TAILNET_ONLY_USERS': ['test']}
        with self.settings(WGER_SETTINGS=listed):
            response = self.passkey_login(device, headers=PUBLIC)
        self.assertNotIn('access_token', response.json().get('meta', {}))

    def test_trainer_with_passkey_needs_no_email_code(self):
        User.objects.filter(username='trainer1').update(email='trainer1@example.com')
        device = self.add_passkey('trainer1')
        on = {**settings.WGER_SETTINGS, 'EMAIL_2FA_FOR_TRAINERS': True}
        with self.settings(
            WGER_SETTINGS=on, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'
        ):
            response = self.passkey_login(device, headers=PUBLIC)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(len(mail.outbox), 0)
            # The password still asks for the code
            self.assertEqual(self.password_login('trainer1').status_code, 400)

    def test_adding_a_passkey_needs_a_signed_in_user(self):
        self.assertEqual(Client().get(f'{PASSKEYS}?passwordless').status_code, 401)

    def test_confirming_the_password_asks_no_email_code(self):
        User.objects.filter(username='trainer1').update(email='trainer1@example.com')
        on = {**settings.WGER_SETTINGS, 'EMAIL_2FA_FOR_TRAINERS': True}
        with self.settings(
            WGER_SETTINGS=on, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'
        ):
            first = self.password_login('trainer1')
            code = re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)
            signed_in = self.password_login('trainer1', HTTP_X_LOGIN_CODE=code)
            token = signed_in.json()['meta']['access_token']
            sent = len(mail.outbox)
            again = Client().post(
                REAUTHENTICATE,
                {'password': 'trainer1trainer1'},
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {token}',
            )
        self.assertEqual(first.status_code, 400)
        self.assertEqual(again.status_code, 200, again.content)
        self.assertEqual(len(mail.outbox), sent)

    def test_confirming_a_wrong_password_fails(self):
        token = self.password_login().json()['meta']['access_token']
        again = Client().post(
            REAUTHENTICATE,
            {'password': 'wrong'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(again.status_code, 400)

    def test_listed_admin_is_told_when_anyone_adds_a_passkey(self):
        listed = {**settings.WGER_SETTINGS, 'PASSKEY_NOTIFY_USERS': ['admin']}
        with self.settings(
            WGER_SETTINGS=listed, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'
        ):
            self.add_passkey('test')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['admin@example.com'])
        self.assertIn('test', mail.outbox[0].subject)
        self.assertIn('Mi móvil', mail.outbox[0].body)

    def test_nobody_is_told_without_the_setting(self):
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            self.add_passkey('test')
        self.assertEqual(len(mail.outbox), 0)
