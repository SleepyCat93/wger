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


# Standard Library
from unittest.mock import (
    MagicMock,
    patch,
)

# Django
from django.conf import settings
from django.test import override_settings

# Third Party
from requests import ConnectTimeout
from rest_framework import status

# wger
from wger.core.models import License
from wger.core.tests.api_base_test import ApiBaseTestCase
from wger.core.tests.base_testcase import (
    BaseTestCase,
    WgerTestCase,
)
from wger.nutrition.models import Ingredient
from wger.utils.constants import CC_0_LICENSE_ID


def nutrient(nid: int, unit: str, amount: float):
    return {'nutrient': {'id': nid, 'unitName': unit}, 'amount': amount}


SEARCH = {
    'foods': [
        {'fdcId': 111, 'gtinUpc': '000012345678'},
        {'fdcId': 222, 'gtinUpc': '0049000028911'},
    ]
}
FOOD = {
    'fdcId': 222,
    'description': 'COLA DRINK',
    'brandName': 'FIZZ',
    'foodNutrients': [
        nutrient(1008, 'kcal', 42),
        nutrient(1003, 'g', 0),
        nutrient(1005, 'g', 10.6),
        nutrient(1004, 'g', 0),
        nutrient(1093, 'mg', 4),
    ],
}


def response(data: dict) -> MagicMock:
    r = MagicMock()
    r.json.return_value = data
    r.raise_for_status.return_value = None
    return r


def with_key(key='secret-key'):
    return override_settings(WGER_SETTINGS={**settings.WGER_SETTINGS, 'USDA_API_KEY': key})


class FetchFromUsdaTestCase(WgerTestCase):
    """
    A barcode that is not local nor in OFF is looked up in USDA's branded foods
    """

    def setUp(self):
        super().setUp()
        # USDA data is CC0, which the test licenses leave out
        License.objects.get_or_create(
            pk=CC_0_LICENSE_ID, defaults={'full_name': 'CC0', 'short_name': 'CC0'}
        )

    @patch('wger.nutrition.models.ingredient.requests.get')
    def test_no_key_no_request(self, mock_get: MagicMock):
        with with_key(None):
            self.assertIsNone(Ingredient.fetch_ingredient_from_usda('49000028911'))
        mock_get.assert_not_called()

    @patch('wger.nutrition.models.ingredient.requests.get')
    def test_found_and_saved(self, mock_get: MagicMock):
        mock_get.side_effect = [response(SEARCH), response(FOOD)]
        with with_key():
            ingredient = Ingredient.fetch_ingredient_from_usda('49000028911')

        self.assertIsNotNone(ingredient)
        self.assertEqual(ingredient.code, '49000028911')
        self.assertEqual(ingredient.remote_id, '222')
        self.assertEqual(ingredient.source_name, 'USDA')
        self.assertEqual(ingredient.name, 'Cola Drink')
        self.assertEqual(ingredient.energy, 42)

        # The key travels in a header, never in the URL
        for call in mock_get.call_args_list:
            self.assertEqual(call.kwargs['headers']['X-Api-Key'], 'secret-key')
            self.assertNotIn('secret-key', call.args[0])
            self.assertNotIn('api_key', call.kwargs.get('params') or {})
        self.assertEqual(mock_get.call_args_list[0].kwargs['params']['query'], '49000028911')
        self.assertTrue(mock_get.call_args_list[1].args[0].endswith('/food/222'))

        # Found again: the saved one, without asking for the details again
        mock_get.reset_mock()
        mock_get.side_effect = [response(SEARCH)]
        with with_key():
            again = Ingredient.fetch_ingredient_from_usda('049000028911')
        self.assertEqual(again.pk, ingredient.pk)
        self.assertEqual(mock_get.call_count, 1)

    @patch('wger.nutrition.models.ingredient.requests.get')
    def test_only_an_exact_barcode_counts(self, mock_get: MagicMock):
        mock_get.side_effect = [response(SEARCH)] * 3
        with with_key():
            self.assertIsNone(Ingredient.fetch_ingredient_from_usda('4900002891'))
        # As typed, then padded to 14 and 13 digits
        queries = [c.kwargs['params']['query'] for c in mock_get.call_args_list]
        self.assertEqual(queries, ['4900002891', '00004900002891', '0004900002891'])

    @patch('wger.nutrition.models.ingredient.requests.get')
    def test_padded_form_found_after_the_plain_one(self, mock_get: MagicMock):
        mock_get.side_effect = [response({'foods': []}), response(SEARCH), response(FOOD)]
        with with_key():
            ingredient = Ingredient.fetch_ingredient_from_usda('049000028911')
        self.assertEqual(ingredient.code, '049000028911')
        queries = [c.kwargs['params']['query'] for c in mock_get.call_args_list[:2]]
        self.assertEqual(queries, ['049000028911', '00049000028911'])

    @patch('wger.nutrition.models.ingredient.requests.get')
    def test_errors_give_none(self, mock_get: MagicMock):
        mock_get.side_effect = ConnectTimeout('timed out')
        with with_key():
            self.assertIsNone(Ingredient.fetch_ingredient_from_usda('49000028911'))

        incomplete = {**FOOD, 'foodNutrients': [nutrient(1008, 'kcal', 42)]}
        mock_get.side_effect = [response(SEARCH), response(incomplete)]
        with with_key():
            self.assertIsNone(Ingredient.fetch_ingredient_from_usda('49000028911'))
        self.assertFalse(Ingredient.objects.filter(remote_id='222').exists())


class BarcodeSearchFallsBackToUsda(BaseTestCase, ApiBaseTestCase):
    url = '/api/v2/ingredientinfo/'

    @patch('wger.nutrition.models.Ingredient.fetch_ingredient_from_usda')
    @patch('wger.nutrition.models.Ingredient.fetch_ingredient_from_off')
    def test_usda_after_off(self, mock_off: MagicMock, mock_usda: MagicMock):
        mock_off.return_value = None
        mock_usda.return_value = Ingredient.objects.get(pk=1)

        response = self.client.get(self.url + '?code=49000028911')

        mock_off.assert_called_with('49000028911')
        mock_usda.assert_called_with('49000028911')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], 1)

    @patch('wger.nutrition.models.Ingredient.fetch_ingredient_from_usda')
    @patch('wger.nutrition.models.Ingredient.fetch_ingredient_from_off')
    def test_no_usda_when_off_finds_it(self, mock_off: MagicMock, mock_usda: MagicMock):
        mock_off.return_value = Ingredient.objects.get(pk=1)
        self.client.get(self.url + '?code=49000028911')
        mock_usda.assert_not_called()

    @patch('wger.nutrition.models.Ingredient.fetch_ingredient_from_usda')
    @patch('wger.nutrition.models.Ingredient.fetch_ingredient_from_off')
    def test_unknown_code_not_asked_again(self, mock_off: MagicMock, mock_usda: MagicMock):
        """A code neither source knows does not hold a worker on every scan"""
        mock_off.return_value = None
        mock_usda.return_value = None

        for _ in range(3):
            response = self.client.get(self.url + '?code=4900002891199')
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data['count'], 0)

        self.assertEqual(mock_off.call_count, 1)
        self.assertEqual(mock_usda.call_count, 1)


class UsdaTimeBudgetTestCase(WgerTestCase):
    """A slow USDA stops after the time budget instead of trying every padded form"""

    @patch('wger.nutrition.models.ingredient.time.monotonic')
    @patch('wger.nutrition.models.ingredient.requests.get')
    def test_gives_up_when_too_slow(self, mock_get: MagicMock, mock_clock: MagicMock):
        # Start, then each loop check: the first search starts, the second is too late
        mock_clock.side_effect = [0, 1, 100, 100]
        mock_get.return_value = response({'foods': []})

        with with_key():
            self.assertIsNone(Ingredient.fetch_ingredient_from_usda('49000028911'))
        self.assertEqual(mock_get.call_count, 1)
