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

# Django
from django.conf import settings
from django.test import override_settings
from django.urls import reverse

# wger
from wger.core.tests.base_testcase import WgerTestCase


def without_landing(settings_dict):
    return {**settings_dict, 'LANDING_PAGE': False}


class LandingPageTestCase(WgerTestCase):
    """
    The LANDING_PAGE setting turns the public feature page into the login form
    """

    def test_default_shows_features(self):
        response = self.client.get(reverse('core:index'))
        self.assertRedirects(response, reverse('software:features'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('software:features')).status_code, 200)

    def test_disabled_sends_visitors_to_login(self):
        with override_settings(WGER_SETTINGS=without_landing(settings.WGER_SETTINGS)):
            response = self.client.get(reverse('core:index'))
            self.assertRedirects(
                response, reverse('core:user:login'), fetch_redirect_response=False
            )
            response = self.client.get(reverse('software:features'))
            self.assertRedirects(
                response, reverse('core:user:login'), fetch_redirect_response=False
            )

    def test_disabled_sends_users_to_dashboard(self):
        self.user_login('test')
        with override_settings(WGER_SETTINGS=without_landing(settings.WGER_SETTINGS)):
            response = self.client.get(reverse('software:features'))
            self.assertRedirects(response, reverse('core:dashboard'), fetch_redirect_response=False)
