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

    def test_client_records_read_only(self):
        """Medication, lab results, check-ins and photos: the trainer only looks"""
        api = api_as('trainer1', act_as=self.client_user)
        for path in (
            '/api/v2/medication/',
            '/api/v2/medication-log/',
            '/api/v2/lab-result/',
            '/api/v2/daily-check/',
            '/api/v2/gallery/',
        ):
            self.assertEqual(api.get(path).status_code, status.HTTP_200_OK, path)
            response = api.post(path, {}, format='json')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN, path)

    def test_no_powersync_while_acting(self):
        """A PowerSync token or upload would bypass the read-only limits above"""
        api = api_as('trainer1', act_as=self.client_user)
        self.assertEqual(api.get('/api/v2/powersync-token').status_code, status.HTTP_403_FORBIDDEN)
        response = api.put(
            '/api/v2/upload-powersync-data',
            {'table': 'weight_weightentry', 'data': {'id': 1, 'weight': '70'}},
            format='json',
        )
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


class GymMemberAccountsTestCase(WgerTestCase):
    """
    Managers create accounts, reset passwords and switch accounts off
    """

    url = '/api/v2/gym-member/'

    def test_manager_creates_a_client_with_a_trainer(self):
        manager = User.objects.get(username='manager1')
        trainer = User.objects.get(username='trainer1')
        response = api_as('manager1').post(
            self.url,
            {'username': 'nueva', 'first_name': 'Ana', 'role': 'member', 'trainer': trainer.pk},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data['password'])
        user = User.objects.get(username='nueva')
        self.assertEqual(user.userprofile.gym_id, manager.userprofile.gym_id)
        self.assertTrue(user.check_password(response.data['password']))
        self.assertTrue(user.groups.filter(name='gym_member').exists())
        self.assertTrue(TrainerClient.objects.filter(trainer=trainer, client=user).exists())
        self.assertTrue(response.data['can_be_client'])

    def test_manager_creates_a_trainer(self):
        response = api_as('manager1').post(
            self.url, {'username': 'coach2', 'role': 'trainer'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data['is_trainer'])

    def test_refuses_taken_names_and_foreign_trainers(self):
        api = api_as('manager1')
        taken = api.post(self.url, {'username': 'MEMBER1'}, format='json')
        self.assertEqual(taken.status_code, status.HTTP_400_BAD_REQUEST)
        member = User.objects.get(username='member1')
        not_trainer = api.post(self.url, {'username': 'x1', 'trainer': member.pk}, format='json')
        self.assertEqual(not_trainer.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(username='x1').exists())

    def test_trainers_and_members_cannot_create(self):
        for name in ('trainer1', 'member1'):
            response = api_as(name).post(self.url, {'username': f'by-{name}'}, format='json')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reset_password_of_a_member(self):
        member = User.objects.get(username='member1')
        response = api_as('manager1').post(f'{self.url}{member.pk}/reset-password/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        member.refresh_from_db()
        self.assertTrue(member.check_password(response.data['password']))

    def test_no_reset_of_a_trainer_or_oneself(self):
        api = api_as('manager1')
        for name in ('trainer1', 'manager1'):
            target = User.objects.get(username=name)
            response = api.post(f'{self.url}{target.pk}/reset-password/')
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_no_reset_in_another_gym(self):
        other = User.objects.get(username='member6')
        response = api_as('manager1').post(f'{self.url}{other.pk}/reset-password/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_switch_an_account_off_and_on(self):
        member = User.objects.get(username='member1')
        api = api_as('manager1')
        off = api.post(f'{self.url}{member.pk}/active/', {'is_active': False}, format='json')
        self.assertEqual(off.status_code, status.HTTP_200_OK)
        self.assertFalse(User.objects.get(pk=member.pk).is_active)
        api.post(f'{self.url}{member.pk}/active/', {'is_active': True}, format='json')
        self.assertTrue(User.objects.get(pk=member.pk).is_active)
        own = api.post(
            f'{self.url}{User.objects.get(username="manager1").pk}/active/',
            {'is_active': False},
            format='json',
        )
        self.assertEqual(own.status_code, status.HTTP_403_FORBIDDEN)


class TrainerNewClientTestCase(WgerTestCase):
    """
    Trainers create up to TRAINER_CLIENT_LIMIT client accounts, assigned to them
    """

    url = '/api/v2/trainer-new-client/'

    def test_trainer_creates_a_client_assigned_to_them(self):
        trainer = User.objects.get(username='trainer1')
        api = api_as('trainer1')
        self.assertEqual(api.get(self.url).data, {'limit': 10, 'created': 0, 'left': 10})

        response = api.post(
            self.url, {'username': 'nueva', 'first_name': 'Ana', 'role': 'trainer'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(username='nueva')
        self.assertTrue(user.check_password(response.data['password']))
        self.assertEqual(user.userprofile.gym_id, trainer.userprofile.gym_id)
        # Always a client, whatever the request says
        self.assertTrue(user.groups.filter(name='gym_member').exists())
        self.assertFalse(user.has_perm('gym.gym_trainer'))
        link = TrainerClient.objects.get(client=user)
        self.assertEqual(link.trainer, trainer)
        self.assertTrue(link.added_by_trainer)
        self.assertEqual(response.data['quota'], {'limit': 10, 'created': 1, 'left': 9})

        # The new client shows in the trainer's list
        clients = api.get('/api/v2/trainer-client/').data['results']
        self.assertIn('nueva', [c['client_username'] for c in clients])

    def test_limit(self):
        trainer = User.objects.get(username='trainer1')
        api = api_as('trainer1')
        with self.settings(WGER_SETTINGS={**self.settings_wger(), 'TRAINER_CLIENT_LIMIT': 2}):
            for name in ('c1', 'c2'):
                self.assertEqual(
                    api.post(self.url, {'username': name}, format='json').status_code,
                    status.HTTP_201_CREATED,
                )
            response = api.post(self.url, {'username': 'c3'}, format='json')
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('limit', response.data)
            self.assertFalse(User.objects.filter(username='c3').exists())

            # Clients a manager assigns do not count
            TrainerClient.objects.create(
                trainer=trainer, client=User.objects.get(username='member1')
            )
            self.assertEqual(api.get(self.url).data['created'], 2)

            # A client moved to another trainer frees the place
            TrainerClient.objects.filter(client__username='c1').delete()
            self.assertEqual(
                api.post(self.url, {'username': 'c3'}, format='json').status_code,
                status.HTTP_201_CREATED,
            )

    def settings_wger(self):
        # Django
        from django.conf import settings

        return dict(settings.WGER_SETTINGS)

    def test_members_and_acting_cannot(self):
        self.assertEqual(
            api_as('member1').post(self.url, {'username': 'x1'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=User.objects.get(username='trainer1'), client=client)
        api = api_as('trainer1', act_as=client)
        self.assertEqual(
            api.post(self.url, {'username': 'x2'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertFalse(User.objects.filter(username__in=('x1', 'x2')).exists())

    def test_taken_username(self):
        response = api_as('trainer1').post(self.url, {'username': 'member1'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', response.data)

    def test_needs_processor_agreement(self):
        api = api_as('trainer1')
        with self.settings(
            WGER_SETTINGS={**self.settings_wger(), 'PROCESSOR_AGREEMENT_VERSION': '2026-12'}
        ):
            response = api.post(self.url, {'username': 'sinacuerdo'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(User.objects.filter(username='sinacuerdo').exists())
