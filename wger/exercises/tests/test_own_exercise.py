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
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.

# Standard Library
import io
import shutil
import tempfile
from unittest.mock import patch

# Django
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

# Third Party
from PIL import Image
from rest_framework import status
from rest_framework.throttling import SimpleRateThrottle

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.exercises.models import (
    Equipment,
    Exercise,
    ExerciseCategory,
    ExerciseImage,
    Muscle,
    UserExercise,
)
from wger.gym.models import TrainerClient
from wger.gym.tests.test_trainer_client import api_as


URL = '/api/v2/my-exercise/'
NEW = f'{URL}new/'


def png() -> SimpleUploadedFile:
    buffer = io.BytesIO()
    Image.new('RGB', (40, 30), 'teal').save(buffer, format='PNG')
    return SimpleUploadedFile('foto.png', buffer.getvalue(), content_type='image/png')


def found_in_catalogue(username: str, name: str) -> bool:
    page = api_as(username).get(f'/api/v2/exerciseinfo/?name__search={name}&language__code=es,en')
    return any(t['name'] == name for result in page.data['results'] for t in result['translations'])


class OwnExerciseTestCase(WgerTestCase):
    """
    Trainers creating their own exercises, private to them and their clients
    """

    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.media_settings = override_settings(MEDIA_ROOT=self.media)
        self.media_settings.enable()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)
        self.category = ExerciseCategory.objects.order_by('pk').first().pk
        self.muscles = list(Muscle.objects.order_by('pk').values_list('pk', flat=True)[:2])
        self.equipment = Equipment.objects.order_by('pk').first().pk

    def tearDown(self):
        self.media_settings.disable()
        shutil.rmtree(self.media, ignore_errors=True)
        super().tearDown()

    def create(self, username='trainer1', name='Remo Pendlay casero', **extra):
        data = {
            'name': name,
            'description': 'Espalda recta.',
            'category': self.category,
            'language': 'en',
            **extra,
        }
        return api_as(username).post(NEW, data, format='multipart')

    def test_a_trainer_creates_one_with_a_photo(self):
        response = self.create(muscles=self.muscles, equipment=[self.equipment], image=png())
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['origin'], 'created')
        info = response.data['exercise_info']
        self.assertEqual(info['translations'][0]['name'], 'Remo Pendlay casero')
        self.assertEqual(sorted(m['id'] for m in info['muscles']), self.muscles)
        self.assertEqual(len(info['images']), 1)

        exercise = Exercise.objects.get(pk=response.data['exercise'])
        self.assertTrue(exercise.is_private)
        self.assertEqual(exercise.owner, self.trainer)
        self.assertTrue(ExerciseImage.objects.get(exercise=exercise).is_main)

    def test_only_trainers_and_not_while_acting(self):
        self.assertEqual(self.create('member1').status_code, status.HTTP_403_FORBIDDEN)
        response = api_as('trainer1', act_as=self.client_user).post(
            NEW, {'name': 'X y', 'category': self.category}, format='multipart'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Exercise.objects.filter(is_private=True).exists())

    def test_bad_input(self):
        self.assertEqual(self.create(name=' ').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.create(category=999).status_code, status.HTTP_400_BAD_REQUEST)
        bad = SimpleUploadedFile('x.png', b'not an image', content_type='image/png')
        self.assertEqual(self.create(image=bad).status_code, status.HTTP_400_BAD_REQUEST)
        # Video uploads are off in the CI settings
        video = SimpleUploadedFile('v.mp4', b'\x00\x00\x00\x18ftypmp42', content_type='video/mp4')
        self.assertEqual(self.create(video=video).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Exercise.objects.filter(is_private=True).exists())

    def test_only_its_people_find_it(self):
        response = self.create()
        pk = response.data['exercise']
        self.assertTrue(found_in_catalogue('trainer1', 'Remo Pendlay casero'))
        self.assertFalse(found_in_catalogue('trainer2', 'Remo Pendlay casero'))
        self.assertFalse(found_in_catalogue('member1', 'Remo Pendlay casero'))
        self.assertEqual(
            api_as('trainer2').get(f'/api/v2/exerciseinfo/{pk}/').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            api_as('trainer2').get(f'/api/v2/exercise/{pk}/').status_code,
            status.HTTP_404_NOT_FOUND,
        )
        # The server administrator finds every exercise
        self.assertTrue(found_in_catalogue('admin', 'Remo Pendlay casero'))

        # Shared with a client, the client finds it
        item = UserExercise.objects.get(user=self.trainer, exercise_id=pk)
        api_as('trainer1').post(
            f'{URL}{item.pk}/share/', {'clients': [self.client_user.pk]}, format='json'
        )
        self.assertTrue(found_in_catalogue('member1', 'Remo Pendlay casero'))

    def test_the_administrator_shares_it_with_other_trainers(self):
        pk = self.create().data['exercise']
        admin = User.objects.get(username='admin')
        item = UserExercise.objects.create(user=admin, exercise_id=pk, origin='imported')
        trainer2 = User.objects.get(username='trainer2')

        listed = api_as('admin').get(f'{URL}{item.pk}/share-trainers/').data
        self.assertIn(trainer2.pk, [t['id'] for t in listed['trainers']])
        self.assertNotIn(admin.pk, [t['id'] for t in listed['trainers']])
        self.assertEqual(listed['shared'], [])

        response = api_as('admin').post(
            f'{URL}{item.pk}/share-trainers/', {'trainers': [trainer2.pk]}, format='json'
        )
        self.assertEqual(response.data['shared'], [trainer2.pk])
        self.assertTrue(found_in_catalogue('trainer2', 'Remo Pendlay casero'))
        rows = api_as('trainer2').get(URL).data['results']
        self.assertEqual([r['exercise'] for r in rows], [pk])
        self.assertEqual(rows[0]['added_by'], admin.pk)

        # Taken back
        api_as('admin').post(f'{URL}{item.pk}/share-trainers/', {'trainers': []}, format='json')
        self.assertFalse(found_in_catalogue('trainer2', 'Remo Pendlay casero'))

    def test_only_the_administrator_shares_with_trainers(self):
        pk = self.create().data['exercise']
        item = UserExercise.objects.get(user=self.trainer, exercise_id=pk)
        response = api_as('trainer1').post(
            f'{URL}{item.pk}/share-trainers/', {'trainers': [5]}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        response = api_as('admin').post(
            f'{URL}{item.pk}/share-trainers/', {'trainers': 'all'}, format='json'
        )
        # Not in the administrator's library
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_exercises_are_unchanged(self):
        self.assertTrue(Exercise.objects.filter(is_private=False).exists())
        page = api_as('member1').get('/api/v2/exerciseinfo/').data
        self.assertEqual(page['count'], Exercise.objects.count())
        self.create()
        page = api_as('member1').get('/api/v2/exerciseinfo/').data
        self.assertEqual(page['count'], Exercise.objects.count() - 1)

    def test_creations_per_day_are_limited(self):
        """Each request may carry a large video: one trainer cannot fill the disk"""
        rates = {'exercise_own_create': '2/day'}
        with patch.dict(SimpleRateThrottle.THROTTLE_RATES, rates):
            codes = [self.create(name=f'Ejercicio casero {i}').status_code for i in range(3)]
        self.assertEqual(codes[:2], [status.HTTP_201_CREATED] * 2)
        self.assertEqual(codes[2], status.HTTP_429_TOO_MANY_REQUESTS)
