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
import base64
import hashlib
import json

# Django
from django.conf import settings
from django.core.cache import cache

# wger
from wger.core import login_challenge
from wger.core.tests.base_testcase import WgerTestCase


LOGIN = '/allauth/app/v1/auth/login'
CHALLENGE = '/api/v2/login-challenge/'


def solve(c: dict) -> str:
    """What the client does: find the number, send the solution as base64 JSON."""
    for n in range(c['maxnumber'] + 1):
        if hashlib.sha256(f'{c["salt"]}{n}'.encode()).hexdigest() == c['challenge']:
            payload = {
                **{k: c[k] for k in ('algorithm', 'challenge', 'salt', 'signature')},
                'number': n,
            }
            return base64.b64encode(json.dumps(payload).encode()).decode()
    raise AssertionError('unsolvable')


class LoginChallengeTestCase(WgerTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        on = {**settings.WGER_SETTINGS, 'ALTCHA_HMAC_KEY': 'k' * 32, 'ALTCHA_MAX_NUMBER': 2000}
        self.settings_override = self.settings(WGER_SETTINGS=on)
        self.settings_override.enable()

    def tearDown(self):
        self.settings_override.disable()
        super().tearDown()

    def login(self, solution=None):
        headers = {'HTTP_X_ALTCHA': solution} if solution else {}
        return self.client.post(
            LOGIN,
            {'username': 'test', 'password': 'testtest'},
            content_type='application/json',
            **headers,
        )

    def test_challenge_is_public_and_not_cached(self):
        response = self.client.get(CHALLENGE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(response.json()['algorithm'], 'SHA-256')

    def test_login_with_a_solution(self):
        self.assertEqual(self.login(solve(self.client.get(CHALLENGE).json())).status_code, 200)

    def test_login_without_a_solution_is_refused(self):
        response = self.login()
        self.assertEqual(response.status_code, 400)
        self.assertIn('login_challenge_failed', json.dumps(response.json()))

    def test_a_solution_works_once(self):
        solution = solve(self.client.get(CHALLENGE).json())
        self.assertEqual(self.login(solution).status_code, 200)
        self.assertEqual(self.login(solution).status_code, 400)

    def test_forged_and_expired_solutions_fail(self):
        c = login_challenge.create_challenge()
        forged = {**c, 'signature': '0' * 64}
        self.assertFalse(login_challenge.verify(solve(forged)))
        old = login_challenge.create_challenge(now=1)
        self.assertFalse(login_challenge.verify(solve(old)))
        self.assertFalse(login_challenge.verify('not base64!'))

    def test_off_without_a_key(self):
        off = {**settings.WGER_SETTINGS, 'ALTCHA_HMAC_KEY': None}
        with self.settings(WGER_SETTINGS=off):
            self.assertEqual(self.client.get(CHALLENGE).status_code, 404)
            self.assertEqual(self.login().status_code, 200)
