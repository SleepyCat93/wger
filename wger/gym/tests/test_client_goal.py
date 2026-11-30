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
from wger.gym.models import (
    ClientGoal,
    TrainerClient,
)
from wger.gym.tests.test_trainer_client import api_as


URL = '/api/v2/client-goal/'


class ClientGoalTestCase(WgerTestCase):
    """
    Steps and cardio goals: set by the trainer, read by the client
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)

    def test_client_reads_empty_goals(self):
        response = api_as('member1').get(URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['steps_per_day'])
        self.assertIsNone(response.data['cardio_minutes_week'])
        self.assertIsNone(response.data['use_macros'])
        # Reading does not write
        self.assertFalse(ClientGoal.objects.filter(user=self.client_user).exists())

    def test_client_cannot_change_goals(self):
        response = api_as('member1').patch(URL, {'steps_per_day': 3000}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_trainer_sets_client_goals(self):
        api = api_as('trainer1', act_as=self.client_user)
        response = api.patch(
            URL,
            {'steps_per_day': 10000, 'cardio_minutes_week': 150, 'use_macros': True},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        goal = ClientGoal.objects.get(user=self.client_user)
        self.assertEqual(goal.steps_per_day, 10000)
        self.assertEqual(goal.cardio_minutes_week, 150)
        self.assertTrue(goal.use_macros)
        self.assertFalse(ClientGoal.objects.filter(user=self.trainer).exists())

        response = api_as('member1').get(URL)
        self.assertEqual(response.data['steps_per_day'], 10000)

    def test_trainer_sets_own_goals(self):
        response = api_as('trainer1').patch(URL, {'steps_per_day': 8000}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(ClientGoal.objects.get(user=self.trainer).steps_per_day, 8000)

    def test_limits(self):
        api = api_as('trainer1', act_as=self.client_user)
        response = api.patch(URL, {'steps_per_day': 200000}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_anonymous(self):
        # Third Party
        from rest_framework.test import APIClient

        response = APIClient().get(URL)
        self.assertIn(response.status_code, (401, 403))


class PlanGoalsByTrainerTestCase(WgerTestCase):
    """
    With GOALS_SET_BY_TRAINER only the trainer changes a plan's goals
    """

    def setUp(self):
        super().setUp()
        # Django
        from django.conf import settings

        # wger
        from wger.nutrition.models import NutritionPlan

        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)
        self.plan = NutritionPlan.objects.create(
            user=self.client_user, description='Diario GT', only_logging=True, goal_energy=2000
        )
        self.url = f'/api/v2/nutritionplan/{self.plan.pk}/'
        self.settings_patch = self.settings(
            WGER_SETTINGS={**settings.WGER_SETTINGS, 'GOALS_SET_BY_TRAINER': True}
        )
        self.settings_patch.enable()

    def tearDown(self):
        self.settings_patch.disable()
        super().tearDown()

    def test_client_cannot_change_goals(self):
        response = api_as('member1').patch(self.url, {'goal_energy': 3000}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.goal_energy, 2000)

    def test_client_can_send_goals_unchanged(self):
        response = api_as('member1').patch(
            self.url, {'goal_energy': 2000, 'description': 'Diario GT'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_client_cannot_create_plan_with_goals(self):
        response = api_as('member1').post(
            '/api/v2/nutritionplan/', {'description': 'Otro', 'goal_energy': 5000}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        response = api_as('member1').post(
            '/api/v2/nutritionplan/', {'description': 'Otro'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_trainer_acting_changes_goals(self):
        api = api_as('trainer1', act_as=self.client_user)
        response = api.patch(self.url, {'goal_energy': 2400, 'goal_protein': 170}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.goal_energy, 2400)

    def test_off_by_default(self):
        self.settings_patch.disable()
        try:
            response = api_as('member1').patch(self.url, {'goal_energy': 3000}, format='json')
            self.assertEqual(response.status_code, status.HTTP_200_OK)
        finally:
            self.settings_patch.enable()
