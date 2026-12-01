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
import importlib

# Django
from django.apps import apps as django_apps
from django.contrib.auth.models import User

# Third Party
from rest_framework import status

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.models import TrainerClient
from wger.gym.tests.test_trainer_client import api_as
from wger.nutrition.models import (
    Ingredient,
    LogItem,
    Meal,
    MealItem,
    NutritionPlan,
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


class UserFoodSharingTestCase(WgerTestCase):
    """
    Libraries shared between a trainer and their clients
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        self.client_user.first_name, self.client_user.last_name = 'Ana', 'López'
        self.client_user.save()
        self.other = User.objects.get(username='test')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)
        TrainerClient.objects.create(trainer=self.trainer, client=self.other)
        self.first, self.second = Ingredient.objects.order_by('pk')[:2]

    def test_trainer_gets_the_client_foods_with_their_name(self):
        api_as('member1').post(
            URL, {'ingredient': self.first.pk, 'origin': 'scanned'}, format='json'
        )
        rows = api_as('trainer1').get(URL).data['results']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['ingredient'], self.first.pk)
        self.assertEqual(rows[0]['added_by'], self.client_user.pk)
        self.assertEqual(rows[0]['added_by_name'], 'Ana López')
        # Another client of the same trainer never sees it
        self.assertEqual(api_as('test').get(URL).data['count'], 0)

    def test_clients_get_what_the_trainer_created_but_not_what_they_logged(self):
        api = api_as('trainer1')
        api.post(URL, {'ingredient': self.first.pk, 'origin': 'created'}, format='json')
        api.post(URL, {'ingredient': self.second.pk, 'origin': 'logged'}, format='json')
        for username in ('member1', 'test'):
            rows = api_as(username).get(URL).data['results']
            self.assertEqual([r['ingredient'] for r in rows], [self.first.pk])
            self.assertEqual(rows[0]['added_by'], self.trainer.pk)

    def test_shared_filter(self):
        api_as('member1').post(URL, {'ingredient': self.first.pk}, format='json')
        api_as('trainer1').post(URL, {'ingredient': self.second.pk}, format='json')
        api = api_as('trainer1')
        self.assertEqual(
            [r['ingredient'] for r in api.get(URL, {'shared': 'true'}).data['results']],
            [self.first.pk],
        )
        self.assertEqual(
            [r['ingredient'] for r in api.get(URL, {'shared': 'false'}).data['results']],
            [self.second.pk],
        )

    def test_scanning_a_shared_food_makes_it_your_own(self):
        api_as('member1').post(URL, {'ingredient': self.first.pk}, format='json')
        again = api_as('trainer1').post(
            URL, {'ingredient': self.first.pk, 'origin': 'scanned'}, format='json'
        )
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertIsNone(again.data['added_by'])
        self.assertEqual(again.data['origin'], 'scanned')
        # ... and now the trainer's clients get it from the trainer
        self.assertEqual(
            UserFood.objects.get(user=self.other, ingredient=self.first).added_by, self.trainer
        )

    def test_a_new_assignment_exchanges_the_libraries(self):
        newcomer = User.objects.get(username='admin')
        UserFood.objects.create(user=newcomer, ingredient=self.first, origin='logged')
        UserFood.objects.create(
            user=self.trainer, ingredient=self.second, origin='created', added_by=None
        )
        TrainerClient.objects.create(trainer=self.trainer, client=newcomer)
        self.assertEqual(
            UserFood.objects.get(user=self.trainer, ingredient=self.first).added_by, newcomer
        )
        self.assertEqual(
            UserFood.objects.get(user=newcomer, ingredient=self.second).added_by, self.trainer
        )

    def test_logging_and_planning_fill_the_library(self):
        plan = NutritionPlan.objects.create(user=self.client_user, description='Diario')
        meal = Meal.objects.create(plan=plan, name='Desayuno', order=1)
        LogItem.objects.create(plan=plan, ingredient=self.first, amount=100)
        MealItem.objects.create(meal=meal, ingredient=self.second, amount=50, order=1)
        own = UserFood.objects.filter(user=self.client_user, added_by=None)
        self.assertEqual(
            sorted(own.values_list('ingredient_id', flat=True)),
            sorted([self.first.pk, self.second.pk]),
        )
        self.assertEqual(
            UserFood.objects.filter(user=self.trainer, added_by=self.client_user).count(), 2
        )

    def test_the_migration_fills_libraries_from_the_history(self):
        plan = NutritionPlan.objects.create(user=self.client_user, description='Diario')
        LogItem.objects.create(plan=plan, ingredient=self.first, amount=100)
        UserFood.objects.all().delete()
        fill = importlib.import_module(
            'wger.nutrition.migrations.0040_user_food_added_by'
        ).fill_libraries
        fill(django_apps, None)
        fill(django_apps, None)  # Running it again changes nothing
        self.assertTrue(
            UserFood.objects.filter(
                user=self.client_user, ingredient=self.first, added_by=None
            ).exists()
        )
        self.assertEqual(
            UserFood.objects.get(user=self.trainer, ingredient=self.first).added_by,
            self.client_user,
        )
        # Nothing of one client reaches another
        self.assertFalse(
            UserFood.objects.filter(user=self.other, added_by=self.client_user).exists()
        )
