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
from django.contrib.auth.models import User

# Third Party
from rest_framework import status

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.models import TrainerClient
from wger.gym.tests.test_trainer_client import api_as
from wger.nutrition.models import (
    Ingredient,
    UserFood,
)


URL = '/api/v2/my-food/'


class UserFoodTestCase(WgerTestCase):
    """
    Each user's own food library
    """

    def test_add_list_and_remove(self):
        api = api_as('test')
        response = api.post(URL, {'ingredient': 1, 'origin': 'scanned'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['ingredient_info']['id'], 1)
        self.assertIn('energy', response.data['ingredient_info'])

        listed = api.get(URL).data
        self.assertEqual(listed['count'], 1)
        self.assertEqual(listed['results'][0]['origin'], 'scanned')

        response = api.delete(f'{URL}{listed["results"][0]["id"]}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(api.get(URL).data['count'], 0)
        # The ingredient itself stays
        self.assertTrue(Ingredient.objects.filter(pk=1).exists())

    def test_adding_twice_keeps_one_and_upgrades_the_origin(self):
        api = api_as('test')
        api.post(URL, {'ingredient': 1}, format='json')
        again = api.post(URL, {'ingredient': 1, 'origin': 'created'}, format='json')
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertEqual(again.data['origin'], 'created')
        # A later log does not downgrade it
        api.post(URL, {'ingredient': 1, 'origin': 'logged'}, format='json')
        self.assertEqual(UserFood.objects.get(user__username='test').origin, 'created')

    def test_search_and_filter(self):
        user = User.objects.get(username='test')
        first, second = Ingredient.objects.order_by('pk')[:2]
        UserFood.objects.create(user=user, ingredient=first, origin='created')
        UserFood.objects.create(user=user, ingredient=second, origin='logged')
        api = api_as('test')
        word = first.name.split()[0][:4]
        found = api.get(URL, {'search': word}).data['results']
        self.assertIn(first.pk, [f['ingredient'] for f in found])
        created = api.get(URL, {'origin': 'created'}).data['results']
        self.assertEqual([f['ingredient'] for f in created], [first.pk])

    def test_each_user_sees_only_their_library(self):
        UserFood.objects.create(user=User.objects.get(username='test'), ingredient_id=1)
        self.assertEqual(api_as('admin').get(URL).data['count'], 0)
        food = UserFood.objects.get()
        response = api_as('admin').delete(f'{URL}{food.pk}/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_trainer_acting_uses_the_client_library(self):
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=User.objects.get(username='trainer1'), client=client)
        api = api_as('trainer1', act_as=client)
        api.post(URL, {'ingredient': 1, 'origin': 'created'}, format='json')
        self.assertTrue(UserFood.objects.filter(user=client, ingredient_id=1).exists())

    def test_needs_login(self):
        self.assertIn(self.client.get(URL).status_code, (401, 403))
