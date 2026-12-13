# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""
The app saves sets, sessions and diary entries made without a connection with
an id it chose itself, and sends them again until the server answers. These
tests pin what that relies on: the id is kept, and sending the same id again
creates nothing and is refused with a 400 that names the id.
"""

# Standard Library
import datetime
import uuid

# Django
from django.urls import reverse

# Third Party
from rest_framework import status

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.manager.models import (
    WorkoutLog,
    WorkoutSession,
)
from wger.nutrition.models import (
    LogItem,
    NutritionPlan,
)


class ClientChosenIdTestCase(WgerTestCase):
    def setUp(self):
        super().setUp()
        self.user_login('admin')

    def post_twice(self, name, data):
        first = self.client.post(
            reverse(f'{name}-list'), data=data, content_type='application/json'
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.content)
        self.assertEqual(first.json()['id'], data['id'])
        again = self.client.post(
            reverse(f'{name}-list'), data=data, content_type='application/json'
        )
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST, again.content)
        self.assertIn('id', again.json())

    def test_session_then_log(self):
        session = str(uuid.uuid4())
        self.post_twice(
            'workoutsession',
            {'id': session, 'routine': 1, 'datetime_start': '2030-06-15T17:00:00Z'},
        )
        log = str(uuid.uuid4())
        self.post_twice(
            'workoutlog',
            {
                'id': log,
                'exercise': 1,
                'routine': 1,
                'session': session,
                'date': datetime.datetime(2030, 6, 15, 17, 5).isoformat(),
                'weight': 30,
                'repetitions': 8,
            },
        )
        self.assertEqual(WorkoutSession.objects.filter(pk=session).count(), 1)
        self.assertEqual(WorkoutLog.objects.filter(pk=log).count(), 1)
        self.assertEqual(str(WorkoutLog.objects.get(pk=log).session_id), session)

    def test_diary_entry(self):
        entry = str(uuid.uuid4())
        plan = NutritionPlan.objects.filter(user__username='admin').first()
        self.post_twice(
            'nutritiondiary',
            {
                'id': entry,
                'plan': plan.pk,
                'ingredient': 1,
                'amount': 100,
                'datetime': '2030-06-15T09:00:00Z',
            },
        )
        self.assertEqual(LogItem.objects.filter(pk=entry).count(), 1)
