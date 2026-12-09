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

# Django
from django.core.cache import cache

# wger
from wger.core.tests.base_testcase import WgerTestCase


LOGIN = '/allauth/app/v1/auth/login'
SESSION = '/allauth/app/v1/auth/session'
REFRESH = '/allauth/app/v1/tokens/refresh'


class AppLogoutTestCase(WgerTestCase):
    """
    Signing out of the GT app ends the session on the server: a refresh token
    copied before (another device, a leaked backup) stops working at once
    instead of lasting until it expires.
    """

    def setUp(self):
        super().setUp()
        cache.clear()

    def sign_in(self) -> dict:
        response = self.client.post(
            LOGIN,
            {'username': 'test', 'password': 'testtest'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['meta']

    def refresh(self, token: str):
        return self.client.post(REFRESH, {'refresh_token': token}, content_type='application/json')

    def test_refresh_works_while_signed_in(self):
        tokens = self.sign_in()
        self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 200)

    def test_logout_ends_the_refresh_token(self):
        tokens = self.sign_in()
        self.client.cookies.clear()
        response = self.client.delete(
            SESSION, HTTP_AUTHORIZATION=f'Bearer {tokens["access_token"]}'
        )
        # allauth answers 401: the session is gone, nobody is signed in
        self.assertEqual(response.status_code, 401)
        self.assertNotEqual(self.refresh(tokens['refresh_token']).status_code, 200)
