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
from django.test import TestCase


class AppCorsTestCase(TestCase):
    """
    A packaged app (its own origin) can sign in and act for clients
    """

    origin = 'https://localhost'

    def preflight(self, path, headers='authorization,content-type'):
        return self.client.options(
            path,
            HTTP_ORIGIN=self.origin,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headers,
        )

    def test_login_allows_other_origins(self):
        response = self.preflight('/allauth/app/v1/auth/login')
        self.assertEqual(response['access-control-allow-origin'], '*')

    def test_api_allows_the_act_as_header(self):
        response = self.preflight('/api/v2/consent/', 'authorization,x-act-as-user')
        self.assertIn('x-act-as-user', response['access-control-allow-headers'])

    def test_api_allows_the_app_key_header(self):
        response = self.preflight('/allauth/app/v1/auth/login', 'content-type,x-gt-app')
        self.assertIn('x-gt-app', response['access-control-allow-headers'])

    def test_browser_login_pages_stay_closed(self):
        response = self.preflight('/es/user/login')
        self.assertFalse(response.has_header('access-control-allow-origin'))
