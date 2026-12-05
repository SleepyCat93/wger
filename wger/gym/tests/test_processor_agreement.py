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
from django.test import override_settings

# Third Party
from rest_framework import status
from rest_framework.test import APIClient

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.models import (
    ProcessorAgreement,
    TrainerClient,
)
from wger.gym.tests.test_trainer_client import api_as


def with_settings(**values):
    return override_settings(WGER_SETTINGS={**settings.WGER_SETTINGS, **values})


URL = '/api/v2/processor-agreement/'


class ProcessorAgreementTestCase(WgerTestCase):
    """
    Trainers accept the data processing agreement before acting for clients
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)

    def test_nothing_required_by_default(self):
        response = api_as('trainer1').get(URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['required_version'])
        api = api_as('trainer1', act_as=self.client_user)
        self.assertEqual(api.get('/api/v2/client-goal/').status_code, status.HTTP_200_OK)

    def test_trainer_accepts_and_then_acts(self):
        with with_settings(PROCESSOR_AGREEMENT_VERSION='2026-12'):
            acting = api_as('trainer1', act_as=self.client_user)
            refused = acting.get('/api/v2/client-goal/')
            self.assertEqual(refused.status_code, status.HTTP_403_FORBIDDEN)
            self.assertIn('data processing agreement', str(refused.data['detail']))

            api = api_as('trainer1')
            self.assertEqual(api.get(URL).data['required_version'], '2026-12')
            wrong = api.post(URL, {'version': '2025-01'}, format='json')
            self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)

            response = api.post(URL, {'version': '2026-12'}, format='json')
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data['accepted_version'], '2026-12')
            self.assertIsNotNone(response.data['accepted'])

            self.assertEqual(acting.get('/api/v2/client-goal/').status_code, status.HTTP_200_OK)
        self.assertEqual(ProcessorAgreement.objects.filter(user=self.trainer).count(), 1)

    def test_a_new_version_asks_again(self):
        ProcessorAgreement.objects.create(user=self.trainer, version='2026-12')
        with with_settings(PROCESSOR_AGREEMENT_VERSION='2027-06'):
            acting = api_as('trainer1', act_as=self.client_user)
            self.assertEqual(
                acting.get('/api/v2/client-goal/').status_code, status.HTTP_403_FORBIDDEN
            )

    def test_clients_are_not_asked_and_cannot_sign(self):
        with with_settings(PROCESSOR_AGREEMENT_VERSION='2026-12'):
            api = api_as('member1')
            self.assertIsNone(api.get(URL).data['required_version'])
            response = api.post(URL, {'version': '2026-12'}, format='json')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_not_through_act_as(self):
        ProcessorAgreement.objects.create(user=self.trainer, version='2026-12')
        with with_settings(PROCESSOR_AGREEMENT_VERSION='2026-12'):
            api = api_as('trainer1', act_as=self.client_user)
            self.assertEqual(api.get(URL).status_code, status.HTTP_403_FORBIDDEN)

    def test_managers_see_who_accepted(self):
        with with_settings(PROCESSOR_AGREEMENT_VERSION='2026-12'):
            rows = api_as('manager1').get('/api/v2/gym-member/').data
            rows = rows['results'] if isinstance(rows, dict) else rows
            trainer = next(r for r in rows if r['username'] == 'trainer1')
            self.assertEqual(
                trainer['processor_agreement'], {'version': '2026-12', 'accepted': None}
            )
            member = next(r for r in rows if r['username'] == 'member1')
            self.assertIsNone(member['processor_agreement'])

            api_as('trainer1').post(URL, {'version': '2026-12'}, format='json')
            rows = api_as('manager1').get('/api/v2/gym-member/').data
            rows = rows['results'] if isinstance(rows, dict) else rows
            trainer = next(r for r in rows if r['username'] == 'trainer1')
            self.assertIsNotNone(trainer['processor_agreement']['accepted'])

    def test_managers_see_nothing_when_not_asked(self):
        rows = api_as('manager1').get('/api/v2/gym-member/').data
        rows = rows['results'] if isinstance(rows, dict) else rows
        trainer = next(r for r in rows if r['username'] == 'trainer1')
        self.assertIsNone(trainer['processor_agreement'])


class MyTrainersTestCase(WgerTestCase):
    """
    Clients see who their trainers are: the controllers of their data
    """

    def test_lists_own_trainers(self):
        trainer = User.objects.get(username='trainer1')
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=trainer, client=client)
        rows = api_as('member1').get('/api/v2/my-trainers/').data
        self.assertEqual([r['username'] for r in rows], ['trainer1'])
        self.assertIn('email', rows[0])

    def test_nobody_assigned(self):
        rows = api_as('member1').get('/api/v2/my-trainers/').data
        self.assertEqual(rows, [])

    def test_needs_login(self):
        response = APIClient().get('/api/v2/my-trainers/')
        self.assertIn(response.status_code, (401, 403))


class SourceTestCase(WgerTestCase):
    """
    Anyone can find the source code of the running server (AGPL section 13)
    """

    def test_without_commit_points_at_the_repository(self):
        with with_settings(SOURCE_COMMIT=None):
            data = APIClient().get('/api/v2/source/').data
        self.assertEqual(data['code_url'], data['url'])
        self.assertIsNone(data['commit'])

    def test_with_commit_points_at_it(self):
        with with_settings(SOURCE_URL='https://example.org/wger', SOURCE_COMMIT='abc123'):
            response = APIClient().get('/api/v2/source/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['code_url'], 'https://example.org/wger/tree/abc123')
