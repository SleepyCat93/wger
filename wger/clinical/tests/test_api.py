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
from wger.clinical.models import (
    LabResult,
    Medication,
    MedicationLog,
)
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.models import TrainerClient
from wger.gym.tests.test_trainer_client import api_as


class MedicationApiTestCase(WgerTestCase):
    """
    Medicines, supplements and their doses
    """

    def test_create_with_schedule_and_log_a_dose(self):
        api = api_as('test')
        response = api.post(
            '/api/v2/medication/',
            {
                'name': 'Semaglutida',
                'kind': 'glp1',
                'dose': '0.25',
                'unit': 'mg',
                'times': ['09:00'],
                'weekdays': [6, 6],
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['weekdays'], [6])
        med = Medication.objects.get(pk=response.data['id'])
        self.assertEqual(med.user.username, 'test')
        log = api.post(
            '/api/v2/medication-log/',
            {'medication': med.pk, 'datetime': '2026-12-01T09:05:00Z', 'site': 'Abdomen'},
            format='json',
        )
        self.assertEqual(log.status_code, status.HTTP_201_CREATED)
        listed = api.get('/api/v2/medication-log/', {'datetime__date': '2026-12-01'}).data
        self.assertEqual(listed['count'], 1)

    def test_bad_times_days_and_dates_are_refused(self):
        api = api_as('test')
        for body in (
            {'name': 'x', 'times': ['9am']},
            {'name': 'x', 'weekdays': [7]},
            {'name': 'x', 'start': '2026-12-02', 'end': '2026-12-01'},
        ):
            response = api.post('/api/v2/medication/', body, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, body)

    def test_nobody_else_sees_or_logs_on_it(self):
        med = Medication.objects.create(user=User.objects.get(username='test'), name='Vitamina D')
        self.assertEqual(api_as('admin').get('/api/v2/medication/').data['count'], 0)
        response = api_as('admin').post(
            '/api/v2/medication-log/',
            {'medication': med.pk, 'datetime': '2026-12-01T09:00:00Z'},
            format='json',
        )
        self.assertIn(
            response.status_code, (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN)
        )
        self.assertFalse(MedicationLog.objects.exists())

    def test_trainer_acting_for_a_client(self):
        trainer = User.objects.get(username='trainer1')
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=trainer, client=client)
        Medication.objects.create(user=client, name='Creatina', kind='supplement')
        api = api_as('trainer1', act_as=client)
        # The trainer sees the client's medication but does not change it
        response = api.get('/api/v2/medication/')
        self.assertEqual([m['name'] for m in response.data['results']], ['Creatina'])
        response = api.post('/api/v2/medication/', {'name': 'Otra', 'kind': 'supplement'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class LabResultApiTestCase(WgerTestCase):
    """
    Lab test values
    """

    def test_create_filter_and_validate_range(self):
        api = api_as('test')
        ok = api.post(
            '/api/v2/lab-result/',
            {
                'date': '2026-11-20',
                'test': 'glucose',
                'name': 'Glucosa',
                'value': '92',
                'unit': 'mg/dL',
                'reference_low': '70',
                'reference_high': '100',
            },
            format='json',
        )
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED)
        bad = api.post(
            '/api/v2/lab-result/',
            {
                'date': '2026-11-20',
                'test': 'custom',
                'name': 'x',
                'value': '1',
                'reference_low': '5',
                'reference_high': '1',
            },
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(api.get('/api/v2/lab-result/', {'test': 'glucose'}).data['count'], 1)
        self.assertEqual(api_as('admin').get('/api/v2/lab-result/').data['count'], 0)
        self.assertEqual(LabResult.objects.get().user.username, 'test')


class DailyCheckApiTestCase(WgerTestCase):
    """
    Sleep, mood, stress and water, one row per day
    """

    def test_one_per_day_within_the_scales(self):
        api = api_as('test')
        day = {'date': '2026-12-01', 'sleep_hours': '7.5', 'sleep_quality': 4, 'mood': 3}
        response = api.post('/api/v2/daily-check/', day, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['water_ml'], 0)
        again = api.post('/api/v2/daily-check/', day, format='json')
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)
        bad = api.patch(f'/api/v2/daily-check/{response.data["id"]}/', {'stress': 6}, format='json')
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        ok = api.patch(
            f'/api/v2/daily-check/{response.data["id"]}/', {'water_ml': 750}, format='json'
        )
        self.assertEqual(ok.data['water_ml'], 750)
        # Somebody else's day is invisible.
        other = api_as('admin').get('/api/v2/daily-check/?date=2026-12-01')
        self.assertEqual(other.data['count'], 0)
        mine = api.get('/api/v2/daily-check/?date__gte=2026-11-01')
        self.assertEqual(mine.data['count'], 1)

    def test_trainer_sets_the_water_goal(self):
        trainer = User.objects.get(username='trainer1')
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=trainer, client=client)
        refused = api_as('member1').patch('/api/v2/client-goal/', {'water_ml_day': 3000})
        self.assertEqual(refused.status_code, status.HTTP_403_FORBIDDEN)
        response = api_as('trainer1', act_as=client).patch(
            '/api/v2/client-goal/', {'water_ml_day': 2500}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(api_as('member1').get('/api/v2/client-goal/').data['water_ml_day'], 2500)


class CycleApiTestCase(WgerTestCase):
    """
    The menstrual cycle: a trainer acting as the client reads it but never changes it
    """

    def test_settings_and_days_for_the_user_only(self):
        api = api_as('member1')
        self.assertFalse(api.get('/api/v2/cycle-settings/').data['enabled'])
        on = api.patch(
            '/api/v2/cycle-settings/', {'enabled': True, 'cycle_length': 30}, format='json'
        )
        self.assertEqual(on.status_code, status.HTTP_200_OK)
        self.assertTrue(on.data['enabled'])
        day = api.post(
            '/api/v2/cycle-day/',
            {'date': '2026-11-28', 'flow': 3, 'symptoms': ['cramps', 'cramps', 'fatigue']},
            format='json',
        )
        self.assertEqual(day.status_code, status.HTTP_201_CREATED)
        self.assertEqual(day.data['symptoms'], ['cramps', 'fatigue'])
        bad = api.post(
            '/api/v2/cycle-day/', {'date': '2026-11-29', 'symptoms': ['other']}, format='json'
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(api_as('test').get('/api/v2/cycle-day/').data['count'], 0)

        trainer = User.objects.get(username='trainer1')
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=trainer, client=client)
        acting = api_as('trainer1', act_as=client)
        self.assertEqual(acting.get('/api/v2/cycle-day/').data['count'], 1)
        self.assertTrue(acting.get('/api/v2/cycle-settings/').data['enabled'])
        refused = [
            acting.post('/api/v2/cycle-day/', {'date': '2026-11-30', 'flow': 2}, format='json'),
            acting.patch(f'/api/v2/cycle-day/{day.data["id"]}/', {'flow': 1}, format='json'),
            acting.delete(f'/api/v2/cycle-day/{day.data["id"]}/'),
            acting.patch('/api/v2/cycle-settings/', {'enabled': False}, format='json'),
        ]
        self.assertEqual([r.status_code for r in refused], [status.HTTP_403_FORBIDDEN] * 4)
