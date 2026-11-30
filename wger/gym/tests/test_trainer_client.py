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
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.acting import can_act_for
from wger.gym.models import TrainerClient
from wger.manager.models import Routine
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType


def api_as(username: str, act_as: User | None = None) -> APIClient:
    """API client with a real JWT, so the authentication classes run"""
    client = APIClient()
    token = RefreshToken.for_user(User.objects.get(username=username)).access_token
    headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'}
    if act_as is not None:
        headers['HTTP_X_ACT_AS_USER'] = str(act_as.pk)
    client.credentials(**headers)
    return client


class ActAsTestCase(WgerTestCase):
    """
    A trainer using the API as an assigned client
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)

    def test_sees_and_creates_client_data(self):
        Routine.objects.create(
            user=self.client_user, name='Del cliente', start='2026-11-23', end='2026-12-20'
        )
        api = api_as('trainer1', act_as=self.client_user)

        response = api.get('/api/v2/routine/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('Del cliente', [r['name'] for r in response.data['results']])

        response = api.post(
            '/api/v2/routine/',
            {'name': 'Hecha por el entrenador', 'start': '2026-11-30', 'end': '2027-01-24'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Routine.objects.get(pk=response.data['id']).user, self.client_user)

    def test_without_header_trainer_is_trainer(self):
        Routine.objects.create(
            user=self.client_user, name='Del cliente', start='2026-11-23', end='2026-12-20'
        )
        response = api_as('trainer1').get('/api/v2/routine/')
        self.assertNotIn('Del cliente', [r['name'] for r in response.data['results']])

    def test_not_assigned(self):
        other = User.objects.get(username='member2')
        response = api_as('trainer1', act_as=other).get('/api/v2/routine/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_not_a_trainer(self):
        TrainerClient.objects.create(
            trainer=User.objects.get(username='test'), client=self.client_user
        )
        response = api_as('test', act_as=self.client_user).get('/api/v2/routine/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_other_gym(self):
        far = User.objects.get(username='member6')
        TrainerClient.objects.create(trainer=self.trainer, client=far)
        self.assertFalse(can_act_for(self.trainer, far))
        response = api_as('trainer1', act_as=far).get('/api/v2/routine/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_privileged_client(self):
        manager = User.objects.get(username='manager1')
        TrainerClient.objects.create(trainer=self.trainer, client=manager)
        response = api_as('trainer1', act_as=manager).get('/api/v2/routine/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_bad_header(self):
        api = APIClient()
        token = RefreshToken.for_user(self.trainer).access_token
        api.credentials(HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_ACT_AS_USER='abc')
        self.assertEqual(api.get('/api/v2/routine/').status_code, status.HTTP_403_FORBIDDEN)

    def test_inactive_client(self):
        self.client_user.is_active = False
        self.client_user.save()
        response = api_as('trainer1', act_as=self.client_user).get('/api/v2/routine/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_weight_and_profile_read_only(self):
        api = api_as('trainer1', act_as=self.client_user)
        self.assertEqual(api.get('/api/v2/weightentry/').status_code, status.HTTP_200_OK)
        response = api.post(
            '/api/v2/weightentry/',
            {'date': '2026-11-29T08:00:00+01:00', 'weight': '70'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(api.get('/api/v2/userprofile/').status_code, status.HTTP_200_OK)
        response = api.patch('/api/v2/userprofile/', {'height': 150}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_body_weight_measurements_read_only(self):
        weight = Category.objects.create(
            user=self.client_user, name='Peso', unit='kg', metric_type=MetricType.BODY_WEIGHT
        )
        waist = Category.objects.create(user=self.client_user, name='Cintura', unit='cm')
        entry = Measurement.objects.create(category=weight, date='2026-11-28T08:00:00Z', value=70)
        api = api_as('trainer1', act_as=self.client_user)

        data = {'category': weight.pk, 'date': '2026-11-29T08:00:00Z', 'value': '69'}
        self.assertEqual(api.post('/api/v2/measurement/', data, format='json').status_code, 403)
        url = f'/api/v2/measurement/{entry.pk}/'
        self.assertEqual(api.patch(url, {'value': '60'}, format='json').status_code, 403)
        self.assertEqual(api.delete(url).status_code, 403)
        response = api.patch(
            f'/api/v2/measurement-category/{weight.pk}/', {'unit': 'lb'}, format='json'
        )
        self.assertEqual(response.status_code, 403)

        # Moving another entry into the weight category is blocked too
        other = Measurement.objects.create(category=waist, date='2026-11-28T08:00:00Z', value=80)
        response = api.patch(
            f'/api/v2/measurement/{other.pk}/', {'category': weight.pk}, format='json'
        )
        self.assertEqual(response.status_code, 403)

        # Other measurements are the trainer's to record
        data = {'category': waist.pk, 'date': '2026-11-29T08:00:00Z', 'value': '79'}
        self.assertEqual(api.post('/api/v2/measurement/', data, format='json').status_code, 201)

        # The client keeps full control of their own weight
        own = api_as('member1').post(
            '/api/v2/measurement/',
            {'category': weight.pk, 'date': '2026-11-29T08:00:00Z', 'value': '69'},
            format='json',
        )
        self.assertEqual(own.status_code, 201)

    def test_cannot_manage_assignments_while_acting(self):
        api = api_as('trainer1', act_as=self.client_user)
        self.assertEqual(api.get('/api/v2/trainer-client/').status_code, status.HTTP_403_FORBIDDEN)


class TrainerClientApiTestCase(WgerTestCase):
    """
    Assigning clients to trainers
    """

    url = '/api/v2/trainer-client/'

    def setUp(self):
        super().setUp()
        self.trainer1 = User.objects.get(username='trainer1')
        self.trainer2 = User.objects.get(username='trainer2')
        self.member1 = User.objects.get(username='member1')
        self.member2 = User.objects.get(username='member2')
        TrainerClient.objects.create(trainer=self.trainer1, client=self.member1)
        TrainerClient.objects.create(trainer=self.trainer2, client=self.member2)

    def test_trainer_lists_own_clients(self):
        response = api_as('trainer1').get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([c['client_username'] for c in response.data['results']], ['member1'])

    def test_trainer_cannot_assign(self):
        response = api_as('trainer1').post(
            self.url, {'trainer': self.trainer1.pk, 'client': self.member2.pk}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_cannot_list(self):
        self.assertEqual(api_as('member1').get(self.url).status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous(self):
        self.assertIn(
            APIClient().get(self.url).status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_manager_assigns_and_removes(self):
        api = api_as('manager1')
        self.assertEqual(len(api.get(self.url).data['results']), 2)

        response = api.post(
            self.url, {'trainer': self.trainer1.pk, 'client': self.member2.pk}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(can_act_for(self.trainer1, self.member2))

        response = api.delete(f'{self.url}{response.data["id"]}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(can_act_for(self.trainer1, self.member2))

    def test_manager_rules(self):
        api = api_as('manager1')
        far = User.objects.get(username='member6')
        cases = [
            {'trainer': self.member1.pk, 'client': self.member2.pk},  # not a trainer
            {'trainer': self.trainer1.pk, 'client': far.pk},  # other gym
            {'trainer': self.trainer1.pk, 'client': self.trainer2.pk},  # a trainer
            {'trainer': self.trainer1.pk, 'client': self.member1.pk},  # already assigned
        ]
        for data in cases:
            response = api.post(self.url, data, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, data)

    def test_manager_of_other_gym(self):
        api = api_as('manager3')
        self.assertEqual(api.get(self.url).data['results'], [])
        response = api.post(
            self.url, {'trainer': self.trainer1.pk, 'client': self.member2.pk}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class GymMemberApiTestCase(WgerTestCase):
    """
    The list of gym users a manager assigns clients from
    """

    url = '/api/v2/gym-member/'

    def usernames(self, api):
        response = api.get(f'{self.url}?limit=200')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return {u['username']: u for u in response.data['results']}

    def test_manager_sees_own_gym(self):
        users = self.usernames(api_as('manager1'))
        self.assertIn('member1', users)
        self.assertIn('trainer1', users)
        self.assertNotIn('member6', users)
        self.assertTrue(users['trainer1']['is_trainer'])
        self.assertFalse(users['trainer1']['can_be_client'])
        self.assertTrue(users['member1']['can_be_client'])
        self.assertFalse(users['member1']['is_trainer'])

    def test_general_manager_sees_every_gym(self):
        users = self.usernames(api_as('general_manager1'))
        self.assertIn('member1', users)
        self.assertIn('member6', users)

    def test_trainer_and_member_cannot_list(self):
        self.assertEqual(api_as('trainer1').get(self.url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(api_as('member1').get(self.url).status_code, status.HTTP_403_FORBIDDEN)

    def test_not_while_acting(self):
        trainer = User.objects.get(username='trainer1')
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=trainer, client=client)
        api = api_as('trainer1', act_as=client)
        self.assertEqual(api.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
