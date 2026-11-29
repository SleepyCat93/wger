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

# Third Party
from rest_framework import status

# wger
from wger.core.tests.api_base_test import ApiBaseTestCase
from wger.core.tests.base_testcase import BaseTestCase
from wger.nutrition.models import Ingredient


class IngredientCreateApiTestCase(BaseTestCase, ApiBaseTestCase):
    """
    Tests adding ingredients with POST /api/v2/ingredient/
    """

    url = '/api/v2/ingredient/'
    data = {
        'name': 'Tortilla de patatas',
        'brand': 'Casera',
        'code': '8400000000017',
        'energy': 190,
        'protein': '6.5',
        'carbohydrates': '14.2',
        'carbohydrates_sugar': '1.1',
        'fat': '12.0',
        'fat_saturated': '2.0',
        'fiber': '1.5',
        'sodium': '0.4',
    }

    def setUp(self):
        super().setUp()
        self._allow = settings.WGER_SETTINGS['ALLOW_USER_INGREDIENTS']
        settings.WGER_SETTINGS['ALLOW_USER_INGREDIENTS'] = True

    def tearDown(self):
        settings.WGER_SETTINGS['ALLOW_USER_INGREDIENTS'] = self._allow
        super().tearDown()

    def test_create(self):
        self.authenticate('test')
        count_before = Ingredient.objects.count()

        response = self.client.post(self.url, data=self.data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Ingredient.objects.count(), count_before + 1)
        ingredient = Ingredient.objects.get(pk=response.data['id'])
        self.assertEqual(ingredient.name, 'Tortilla de patatas')
        self.assertEqual(ingredient.code, '8400000000017')
        self.assertEqual(ingredient.energy, 190)
        self.assertEqual(ingredient.license_author, 'test')
        self.assertEqual(ingredient.language.short_name, 'en')
        self.assertEqual(response.data['uuid'], str(ingredient.uuid))

    def test_create_with_language(self):
        self.authenticate('test')
        response = self.client.post(self.url, data={**self.data, 'language': 1})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Ingredient.objects.get(pk=response.data['id']).language_id, 1)

    def test_server_sets_author(self):
        self.authenticate('test')
        response = self.client.post(self.url, data={**self.data, 'license_author': 'someone'})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Ingredient.objects.get(pk=response.data['id']).license_author, 'test')

    def test_disabled(self):
        settings.WGER_SETTINGS['ALLOW_USER_INGREDIENTS'] = False
        self.authenticate('test')
        count_before = Ingredient.objects.count()

        response = self.client.post(self.url, data=self.data)

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(Ingredient.objects.count(), count_before)

    def test_anonymous(self):
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_guest_user(self):
        self.authenticate('demo')
        response = self.client.post(self.url, data=self.data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_macros_over_100_g(self):
        self.authenticate('test')
        response = self.client.post(
            self.url,
            data={**self.data, 'protein': '40', 'carbohydrates': '40', 'fat': '30'},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sugar_over_carbohydrates(self):
        self.authenticate('test')
        response = self.client.post(self.url, data={**self.data, 'carbohydrates_sugar': '20'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_short_name(self):
        self.authenticate('test')
        response = self.client.post(self.url, data={**self.data, 'name': 'ab'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_no_edit(self):
        self.authenticate('test')
        response = self.client.post(self.url, data=self.data)
        url = f'{self.url}{response.data["id"]}/'

        self.assertIn(
            self.client.patch(url, data={'name': 'Otra cosa'}).status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_405_METHOD_NOT_ALLOWED),
        )
        self.assertIn(
            self.client.delete(url).status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_405_METHOD_NOT_ALLOWED),
        )
