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
from wger.core.models import Language
from wger.core.tests.base_testcase import WgerTestCase
from wger.exercises.models import (
    Exercise,
    UserExercise,
)
from wger.gym.models import TrainerClient
from wger.gym.tests.test_trainer_client import api_as
from wger.manager.models import (
    Routine,
    SlotEntry,
    WorkoutLog,
)
from wger.manager.routine_copy import copy_routine


URL = '/api/v2/my-exercise/'


class UserExerciseTestCase(WgerTestCase):
    """
    Each user's own exercise library
    """

    def test_add_list_and_remove(self):
        api = api_as('test')
        exercise = Exercise.objects.order_by('pk').first()
        response = api.post(URL, {'exercise': exercise.pk, 'origin': 'imported'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        info = response.data['exercise_info']
        self.assertEqual(info['id'], exercise.pk)
        for key in ('category', 'muscles', 'equipment', 'translations', 'images'):
            self.assertIn(key, info)

        listed = api.get(URL).data
        self.assertEqual(listed['count'], 1)
        response = api.delete(f'{URL}{listed["results"][0]["id"]}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(api.get(URL).data['count'], 0)
        # The exercise itself stays
        self.assertTrue(Exercise.objects.filter(pk=exercise.pk).exists())

    def test_adding_twice_keeps_one_and_upgrades_the_origin(self):
        api = api_as('test')
        exercise = Exercise.objects.order_by('pk').first()
        api.post(URL, {'exercise': exercise.pk}, format='json')
        again = api.post(URL, {'exercise': exercise.pk, 'origin': 'created'}, format='json')
        self.assertEqual(again.status_code, status.HTTP_200_OK)
        self.assertEqual(again.data['origin'], 'created')
        api.post(URL, {'exercise': exercise.pk, 'origin': 'used'}, format='json')
        self.assertEqual(UserExercise.objects.get(user__username='test').origin, 'created')

    def test_search_and_category_filter(self):
        user = User.objects.get(username='test')
        first, second = Exercise.objects.order_by('pk')[:2]
        UserExercise.objects.create(user=user, exercise=first)
        UserExercise.objects.create(user=user, exercise=second)
        api = api_as('test')
        name = first.translations.first().name
        found = api.get(URL, {'search': name[:5]}).data['results']
        self.assertIn(first.pk, [r['exercise'] for r in found])
        by_category = api.get(URL, {'category': first.category_id}).data['results']
        self.assertTrue(
            all(r['exercise_info']['category']['id'] == first.category_id for r in by_category)
        )

    def test_listed_alphabetically_and_search_does_not_repeat(self):
        user = User.objects.get(username='test')
        exercises = list(Exercise.objects.order_by('-pk')[:4])
        for exercise in exercises:
            UserExercise.objects.create(user=user, exercise=exercise)
        # A Spanish name wins over the others, even one that sorts after them
        spanish = Language.objects.create(short_name='es', full_name='Español')
        exercises[0].translations.create(name='Zancadas', language=spanish, license_id=2)
        rows = api_as('test').get(URL).data['results']

        def shown(r):
            ts = sorted(r['exercise_info']['translations'], key=lambda t: t['id'])
            by_lang = {t['language']: t['name'] for t in reversed(ts)}
            return (by_lang.get(spanish.pk) or by_lang.get(2) or ts[0]['name']).lower()

        names = [shown(r) for r in rows]
        self.assertEqual(names, sorted(names))
        self.assertEqual(rows[-1]['exercise'], exercises[0].pk)
        found = api_as('test').get(URL, {'search': 'a'}).data['results']
        self.assertEqual(len(found), len({r['id'] for r in found}))

    def test_each_user_sees_only_their_library(self):
        UserExercise.objects.create(
            user=User.objects.get(username='test'), exercise=Exercise.objects.first()
        )
        self.assertEqual(api_as('admin').get(URL).data['count'], 0)

    def test_routines_and_logs_fill_the_library(self):
        user = User.objects.get(username='test')
        routine = copy_routine(Routine.objects.get(pk=1), user)
        in_routine = set(
            SlotEntry.objects.filter(slot__day__routine=routine).values_list(
                'exercise_id', flat=True
            )
        )
        self.assertTrue(in_routine)
        self.assertTrue(
            in_routine
            <= set(UserExercise.objects.filter(user=user).values_list('exercise_id', flat=True))
        )
        other = Exercise.objects.exclude(pk__in=in_routine).first()
        WorkoutLog.objects.create(user=user, exercise=other, repetitions=5, routine=routine)
        self.assertTrue(UserExercise.objects.filter(user=user, exercise=other).exists())


class UserExerciseSharingTestCase(WgerTestCase):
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
        self.first, self.second = Exercise.objects.order_by('pk')[:2]

    def test_trainer_gets_the_client_exercises_with_their_name(self):
        api_as('member1').post(URL, {'exercise': self.first.pk, 'origin': 'created'}, format='json')
        rows = api_as('trainer1').get(URL).data['results']
        self.assertEqual([r['exercise'] for r in rows], [self.first.pk])
        self.assertEqual(rows[0]['added_by_name'], 'Ana López')
        self.assertEqual(api_as('test').get(URL).data['count'], 0)

    def test_the_trainer_chooses_the_clients_to_share_with(self):
        api_as('trainer1').post(
            URL, {'exercise': self.first.pk, 'origin': 'imported'}, format='json'
        )
        self.assertEqual(api_as('member1').get(URL).data['count'], 0)
        item = UserExercise.objects.get(user=self.trainer, exercise=self.first)
        response = api_as('trainer1').post(
            f'{URL}{item.pk}/share/', {'clients': [self.client_user.pk]}, format='json'
        )
        self.assertEqual(response.data['clients'], [self.client_user.pk])
        rows = api_as('member1').get(URL).data['results']
        self.assertEqual(rows[0]['added_by'], self.trainer.pk)
        self.assertEqual(api_as('test').get(URL).data['count'], 0)
        # Unsharing takes the copy back
        api_as('trainer1').post(f'{URL}{item.pk}/share/', {'clients': []}, format='json')
        self.assertEqual(api_as('member1').get(URL).data['count'], 0)

    def test_sharing_is_refused_while_acting_as_a_client(self):
        item = UserExercise.objects.create(user=self.client_user, exercise=self.first)
        response = api_as('trainer1', act_as=self.client_user).post(
            f'{URL}{item.pk}/share/', {'clients': []}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_a_new_assignment_gives_the_trainer_the_client_exercises(self):
        newcomer = User.objects.get(username='member2')
        UserExercise.objects.create(user=newcomer, exercise=self.second)
        TrainerClient.objects.create(trainer=self.trainer, client=newcomer)
        self.assertEqual(
            UserExercise.objects.get(user=self.trainer, exercise=self.second).added_by, newcomer
        )

    def test_the_migration_fills_libraries_from_the_history(self):
        routine = copy_routine(Routine.objects.get(pk=1), self.client_user)
        UserExercise.objects.all().delete()
        fill = importlib.import_module(
            'wger.exercises.migrations.0043_fill_user_exercise'
        ).fill_libraries
        fill(django_apps, None)
        fill(django_apps, None)  # Running it again changes nothing
        used = set(
            SlotEntry.objects.filter(slot__day__routine=routine).values_list(
                'exercise_id', flat=True
            )
        )
        self.assertEqual(
            set(
                UserExercise.objects.filter(user=self.client_user, added_by=None).values_list(
                    'exercise_id', flat=True
                )
            ),
            used,
        )
        self.assertEqual(
            UserExercise.objects.filter(user=self.trainer, added_by=self.client_user).count(),
            len(used),
        )
        # Nothing of one client reaches another
        self.assertFalse(
            UserExercise.objects.filter(user=self.other, added_by=self.client_user).exists()
        )


class AssignRoutineTestCase(WgerTestCase):
    """
    A trainer gives copies of their routines to their clients
    """

    def setUp(self):
        super().setUp()
        self.trainer = User.objects.get(username='trainer1')
        self.client_user = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=self.trainer, client=self.client_user)
        self.routine = copy_routine(Routine.objects.get(pk=1), self.trainer, name='Fuerza A')
        self.url = f'/api/v2/routine/{self.routine.pk}/assign/'

    def test_each_client_gets_a_copy_with_the_dates(self):
        response = api_as('trainer1').post(
            self.url,
            {'clients': [self.client_user.pk], 'start': '2027-01-04', 'end': '2027-02-28'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        copy = Routine.objects.get(pk=response.data['created'][0]['routine'])
        self.assertEqual(copy.user, self.client_user)
        self.assertEqual((str(copy.start), str(copy.end)), ('2027-01-04', '2027-02-28'))
        self.assertEqual(copy.name, 'Fuerza A')
        self.assertEqual(
            SlotEntry.objects.filter(slot__day__routine=copy).count(),
            SlotEntry.objects.filter(slot__day__routine=self.routine).count(),
        )
        self.assertEqual(response.data['refused'], [])
        # The routine's exercises reach the client's library as given by the trainer
        given = UserExercise.objects.filter(user=self.client_user, added_by=self.trainer)
        ids = set(
            SlotEntry.objects.filter(slot__day__routine=copy).values_list('exercise_id', flat=True)
        )
        self.assertEqual(set(given.values_list('exercise_id', flat=True)), ids)

    def test_clients_of_others_are_refused(self):
        stranger = User.objects.get(username='test')
        response = api_as('trainer1').post(
            self.url,
            {'clients': [stranger.pk, 99999], 'start': '2027-01-04', 'end': '2027-02-28'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['refused'], sorted([stranger.pk, 99999]))
        self.assertFalse(Routine.objects.filter(user=stranger, name='Fuerza A').exists())

    def test_only_own_routines_and_not_while_acting(self):
        foreign = Routine.objects.get(pk=5)  # a public template of someone else
        response = api_as('trainer1').post(
            f'/api/v2/routine/{foreign.pk}/assign/',
            {'clients': [self.client_user.pk], 'start': '2027-01-04', 'end': '2027-02-28'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        response = api_as('trainer1', act_as=self.client_user).post(
            self.url,
            {'clients': [self.client_user.pk], 'start': '2027-01-04', 'end': '2027-02-28'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_bad_input(self):
        api = api_as('trainer1')
        for body in (
            {'clients': 'all', 'start': '2027-01-04', 'end': '2027-02-28'},
            {'clients': [self.client_user.pk], 'start': 'mañana', 'end': '2027-02-28'},
            {'clients': [self.client_user.pk], 'start': '2027-03-01', 'end': '2027-02-28'},
        ):
            self.assertEqual(api.post(self.url, body, format='json').status_code, 400)
