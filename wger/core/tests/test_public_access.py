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

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache

# Third Party
from rest_framework.authtoken.models import Token

# wger
from wger.core.tests.base_testcase import WgerTestCase


LOGIN = '/allauth/app/v1/auth/login'


class PublicAccessTestCase(WgerTestCase):
    """
    Staff, gym managers and listed accounts only work from the tailnet: through
    the public gateway (X-GT-Public: 1) they can't sign in or use a token.
    """

    def setUp(self):
        super().setUp()
        cache.clear()

    def login(self, user, public):
        headers = {'HTTP_X_GT_PUBLIC': '1'} if public else {}
        return self.client.post(
            LOGIN,
            {'username': user, 'password': f'{user}{user}'},
            content_type='application/json',
            **headers,
        )

    def test_regular_user_signs_in_from_internet(self):
        self.assertEqual(self.login('test', public=True).status_code, 200)

    def test_staff_signs_in_from_the_tailnet(self):
        self.assertEqual(self.login('admin', public=False).status_code, 200)

    def test_staff_refused_from_internet_like_a_wrong_password(self):
        refused = self.login('admin', public=True)
        cache.clear()
        wrong = self.client.post(
            LOGIN, {'username': 'admin', 'password': 'nope'}, content_type='application/json'
        )
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.json(), wrong.json())

    def test_gym_manager_refused_from_internet(self):
        self.assertEqual(self.login('manager1', public=True).status_code, 400)
        self.assertEqual(self.login('manager1', public=False).status_code, 200)

    def test_listed_account_refused_from_internet(self):
        listed = {**settings.WGER_SETTINGS, 'TAILNET_ONLY_USERS': ['Test']}
        with self.settings(WGER_SETTINGS=listed):
            self.assertEqual(self.login('test', public=True).status_code, 400)

    def test_staff_token_stops_working_through_the_gateway(self):
        token = Token.objects.get_or_create(user=User.objects.get(username='admin'))[0]
        auth = {'HTTP_AUTHORIZATION': f'Token {token.key}'}
        self.assertEqual(self.client.get('/api/v2/userprofile/', **auth).status_code, 200)
        self.assertEqual(
            self.client.get('/api/v2/userprofile/', HTTP_X_GT_PUBLIC='1', **auth).status_code, 403
        )

    def test_headless_access_token_stops_working_through_the_gateway(self):
        access = self.login('manager1', public=False).json()['meta']['access_token']
        auth = {'HTTP_AUTHORIZATION': f'Bearer {access}'}
        self.assertEqual(self.client.get('/api/v2/userprofile/', **auth).status_code, 200)
        self.assertEqual(
            self.client.get('/api/v2/userprofile/', HTTP_X_GT_PUBLIC='1', **auth).status_code, 403
        )
