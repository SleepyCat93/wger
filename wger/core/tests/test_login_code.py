#  This file is part of wger Workout Manager <https://github.com/wger-project>.
#  Copyright (C) 2013 - 2021 wger Team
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

# wger
from wger.core.tests.base_testcase import WgerTestCase


LOGIN = '/allauth/app/v1/auth/login'


class LoginCodeTestCase(WgerTestCase):
    """Trainers need a code sent by email; other members don't."""

    def setUp(self):
        super().setUp()
        cache.clear()
        on = {**settings.WGER_SETTINGS, 'EMAIL_2FA_FOR_TRAINERS': True}
        self.override = self.settings(
            WGER_SETTINGS=on, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'
        )
        self.override.enable()
        User.objects.filter(username='trainer1').update(email='trainer1@example.com')

    def tearDown(self):
        self.override.disable()
        super().tearDown()

    def login(self, user='trainer1', code=None, password=None):
        headers = {'HTTP_X_LOGIN_CODE': code} if code else {}
        return self.client.post(
            LOGIN,
            {'username': user, 'password': password or f'{user}{user}'},
            content_type='application/json',
            **headers,
        )

    def codes(self, response):
        return [e.get('code') for e in response.json().get('errors', [])]

    def sent_code(self):
        return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)

    def test_member_signs_in_without_a_code(self):
        self.assertEqual(self.login('test').status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_trainer_gets_a_code_then_signs_in_with_it(self):
        first = self.login()
        self.assertEqual(first.status_code, 400)
        self.assertIn('email_code_required', self.codes(first))
        self.assertEqual(mail.outbox[0].to, ['trainer1@example.com'])
        self.assertEqual(self.login(code=self.sent_code()).status_code, 200)

    def test_a_code_works_once(self):
        self.login()
        code = self.sent_code()
        self.assertEqual(self.login(code=code).status_code, 200)
        self.assertIn('email_code_invalid', self.codes(self.login(code=code)))

    def test_wrong_password_sends_no_code(self):
        self.assertEqual(self.login(password='nope').status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_five_wrong_codes_burn_the_code(self):
        self.login()
        good = self.sent_code()
        wrong = '000000' if good != '000000' else '111111'
        for _ in range(5):
            self.assertIn('email_code_invalid', self.codes(self.login(code=wrong)))
        self.assertIn('email_code_invalid', self.codes(self.login(code=good)))

    def test_hourly_send_limit(self):
        for _ in range(5):
            self.login()
        self.assertIn('email_code_limit', self.codes(self.login()))
        self.assertEqual(len(mail.outbox), 5)

    def test_off_by_default(self):
        off = {**settings.WGER_SETTINGS, 'EMAIL_2FA_FOR_TRAINERS': False}
        with self.settings(WGER_SETTINGS=off):
            self.assertEqual(self.login().status_code, 200)
