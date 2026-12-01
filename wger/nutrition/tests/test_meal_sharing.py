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

# Django
from django.contrib.auth.models import User

# Third Party
from rest_framework import status

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.models import TrainerClient
from wger.gym.tests.test_trainer_client import api_as
from wger.nutrition.meal_sharing import SAVED_MEALS_PLAN
from wger.nutrition.models import (
    Ingredient,
    Meal,
    MealItem,
    NutritionPlan,
)


URL = '/api/v2/shared-meal/'


def saved_meal(user: User, name: str, ingredient: Ingredient) -> Meal:
    plan, _ = NutritionPlan.objects.get_or_create(user=user, description=SAVED_MEALS_PLAN)
    meal = Meal.objects.create(plan=plan, name=name, order=1)
    MealItem.objects.create(meal=meal, ingredient=ingredient, amount=120, order=1)
    return meal


class MealSharingTestCase(WgerTestCase):
    """
    Saved meals between a trainer and their clients
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        self.client_user.first_name = 'Ana'
        self.client_user.save()
        self.other = User.objects.get(username='test')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)
        TrainerClient.objects.create(trainer=self.trainer, client=self.other)
        self.ingredient = Ingredient.objects.order_by('pk').first()

    def names(self, username):
        return [m['name'] for m in api_as(username).get(URL).data]

    def test_the_trainer_sees_the_client_saved_meals(self):
        saved_meal(self.client_user, 'Avena', self.ingredient)
        rows = api_as('trainer1').get(URL).data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'Avena')
        self.assertEqual(rows[0]['owner'], self.client_user.pk)
        self.assertEqual(rows[0]['owner_name'], 'Ana')
        self.assertEqual(rows[0]['items'][0]['ingredient'], self.ingredient.pk)
        # Never another client, and never their other plans
        self.assertEqual(self.names('test'), [])
        NutritionPlan.objects.create(user=self.client_user, description='Diario GT')
        self.assertEqual(self.names('trainer1'), ['Avena'])

    def test_clients_only_see_what_the_trainer_shares(self):
        meal = saved_meal(self.trainer, 'Batido', self.ingredient)
        self.assertEqual(self.names('member1'), [])

        api = api_as('trainer1')
        share = f'/api/v2/meal-share/{meal.pk}/'
        stranger = User.objects.get(username='admin')
        response = api.post(share, {'clients': [self.client_user.pk, stranger.pk]}, format='json')
        self.assertEqual(response.data, {'clients': [self.client_user.pk]})
        self.assertEqual(api.get(share).data, {'clients': [self.client_user.pk]})
        self.assertEqual(self.names('member1'), ['Batido'])
        self.assertEqual(self.names('test'), [])
        self.assertEqual(self.names('admin'), [])

        api.post(share, {'clients': []}, format='json')
        self.assertEqual(self.names('member1'), [])

    def test_a_client_no_longer_assigned_stops_seeing_it(self):
        meal = saved_meal(self.trainer, 'Batido', self.ingredient)
        api_as('trainer1').post(
            f'/api/v2/meal-share/{meal.pk}/', {'clients': [self.client_user.pk]}, format='json'
        )
        TrainerClient.objects.filter(client=self.client_user).delete()
        self.assertEqual(self.names('member1'), [])
        self.assertEqual(self.names('trainer1'), [])

    def test_only_your_own_saved_meals_can_be_shared(self):
        mine = saved_meal(self.client_user, 'Avena', self.ingredient)
        response = api_as('trainer1').post(
            f'/api/v2/meal-share/{mine.pk}/', {'clients': [self.other.pk]}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        diary = NutritionPlan.objects.create(user=self.trainer, description='Dieta')
        other = Meal.objects.create(plan=diary, name='Comida', order=1)
        response = api_as('trainer1').get(f'/api/v2/meal-share/{other.pk}/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_sharing_is_refused_while_acting_as_a_client(self):
        meal = saved_meal(self.client_user, 'Avena', self.ingredient)
        response = api_as('trainer1', act_as=self.client_user).get(f'/api/v2/meal-share/{meal.pk}/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_a_list_of_ids_is_needed(self):
        meal = saved_meal(self.trainer, 'Batido', self.ingredient)
        response = api_as('trainer1').post(
            f'/api/v2/meal-share/{meal.pk}/', {'clients': 'all'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_shared_meals_are_read_only(self):
        saved_meal(self.client_user, 'Avena', self.ingredient)
        meal_id = api_as('trainer1').get(URL).data[0]['id']
        response = api_as('trainer1').delete(f'{URL}{meal_id}/')
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
