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

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.models import (
    ClientConsent,
    TrainerClient,
)
from wger.gym.tests.test_trainer_client import api_as


def consent_version(version):
    return override_settings(WGER_SETTINGS={**settings.WGER_SETTINGS, 'CONSENT_VERSION': version})


class ConsentTestCase(WgerTestCase):
    """
    Clients accept the privacy terms; trainers only act for clients who did
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)

    def test_nothing_required_by_default(self):
        response = api_as('member1').get('/api/v2/consent/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['required_version'])
        self.assertIsNone(response.data['accepted_version'])
        # Acting works as before
        api = api_as('trainer1', act_as=self.client_user)
        self.assertEqual(api.get('/api/v2/client-goal/').status_code, status.HTTP_200_OK)

    def test_accept_the_required_version(self):
        with consent_version('2026-12'):
            api = api_as('member1')
            self.assertEqual(api.get('/api/v2/consent/').data['required_version'], '2026-12')

            wrong = api.post('/api/v2/consent/', {'version': '2026-01'}, format='json')
            self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)

            response = api.post('/api/v2/consent/', {'version': '2026-12'}, format='json')
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data['accepted_version'], '2026-12')
            self.assertIsNotNone(response.data['accepted'])
        self.assertEqual(ClientConsent.objects.filter(user=self.client_user).count(), 1)

    def test_trainer_waits_for_the_client_consent(self):
        with consent_version('2026-12'):
            trainer = api_as('trainer1', act_as=self.client_user)
            response = trainer.get('/api/v2/client-goal/')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
            self.assertIn('privacy terms', str(response.data['detail']))

            clients = api_as('trainer1').get('/api/v2/trainer-client/').data['results']
            self.assertFalse(clients[0]['client_consented'])

            api_as('member1').post('/api/v2/consent/', {'version': '2026-12'}, format='json')
            self.assertEqual(trainer.get('/api/v2/client-goal/').status_code, status.HTTP_200_OK)
            clients = api_as('trainer1').get('/api/v2/trainer-client/').data['results']
            self.assertTrue(clients[0]['client_consented'])

    def test_a_new_version_asks_again(self):
        ClientConsent.objects.create(user=self.client_user, version='2026-12')
        with consent_version('2027-06'):
            trainer = api_as('trainer1', act_as=self.client_user)
            response = trainer.get('/api/v2/client-goal/')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_trainer_cannot_consent_for_the_client(self):
        with consent_version('2026-12'):
            ClientConsent.objects.create(user=self.client_user, version='2026-12')
            api = api_as('trainer1', act_as=self.client_user)
            self.assertEqual(api.get('/api/v2/consent/').status_code, status.HTTP_403_FORBIDDEN)
            response = api.post('/api/v2/consent/', {'version': '2026-12'}, format='json')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class AccountDeleteTestCase(WgerTestCase):
    """
    Users delete their own account with their password, never a trainer for them
    """

    url = '/api/v2/account-delete/'

    def test_wrong_password_keeps_the_account(self):
        response = api_as('member1').post(self.url, {'password': 'nope'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(User.objects.filter(username='member1').exists())

    def test_delete_own_account(self):
        response = api_as('member1').post(self.url, {'password': 'member1member1'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.filter(username='member1').exists())

    def test_trainer_cannot_delete_a_client(self):
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=User.objects.get(username='trainer1'), client=client)
        api = api_as('trainer1', act_as=client)
        response = api.post(self.url, {'password': 'trainer1trainer1'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(User.objects.filter(username='member1').exists())

    def test_needs_login(self):
        response = self.client.post(self.url, {'password': 'x'})
        self.assertIn(response.status_code, (401, 403))

    def test_password_guesses_are_limited(self):
        """With a stolen token nobody can try password after password"""
        api = api_as('member1')
        codes = [
            api.post(self.url, {'password': 'nope'}, format='json').status_code for _ in range(6)
        ]
        self.assertEqual(codes[:5], [status.HTTP_400_BAD_REQUEST] * 5)
        self.assertEqual(codes[5], status.HTTP_429_TOO_MANY_REQUESTS)
