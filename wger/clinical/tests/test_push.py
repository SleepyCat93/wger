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
import datetime
import json
import zoneinfo
from unittest import mock

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache

# Third Party
from py_vapid import Vapid01

# wger
from wger.clinical import push
from wger.clinical.models import (
    Medication,
    MedicationLog,
    PushSubscription,
)
from wger.core.tests.base_testcase import WgerTestCase
from wger.gym.tests.test_trainer_client import api_as


KEYS = {
    'VAPID_PUBLIC_KEY': 'pub',
    'VAPID_PRIVATE_KEY': 'priv',
    'VAPID_SUBJECT': 'mailto:a@example.com',
}
CARACAS = zoneinfo.ZoneInfo('America/Caracas')


class PushTestCase(WgerTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.override = self.settings(WGER_SETTINGS={**settings.WGER_SETTINGS, **KEYS})
        self.override.enable()
        self.user = User.objects.get(username='test')
        self.user.userprofile.time_zone = 'America/Caracas'
        self.user.userprofile.save()
        self.med = Medication.objects.create(
            user=self.user, name='Secreto', dose='1', unit='mg', times=['09:00']
        )
        PushSubscription.objects.create(
            user=self.user, endpoint='https://push.example/1', p256dh='k', auth='a'
        )

    def tearDown(self):
        self.override.disable()
        super().tearDown()

    def at(self, hhmm, day=datetime.date(2026, 12, 7)):
        h, m = map(int, hhmm.split(':'))
        return datetime.datetime(day.year, day.month, day.day, h, m, 20, tzinfo=CARACAS)

    def test_due_in_the_users_time_zone_once_per_minute(self):
        # 09:00 in Berlin (the server's zone) is not 09:00 in Caracas
        berlin = datetime.datetime(2026, 12, 7, 9, 0, tzinfo=zoneinfo.ZoneInfo('Europe/Berlin'))
        self.assertEqual(push.users_due(berlin), [])
        self.assertEqual(push.users_due(self.at('09:00')), [self.user])
        self.assertEqual(push.users_due(self.at('09:00')), [])
        self.assertEqual(push.users_due(self.at('09:01')), [])

    def test_weekdays_and_dates(self):
        self.med.weekdays = [0]  # 7 Dec 2026 is a Monday
        self.med.end = datetime.date(2026, 12, 6)
        self.med.save()
        self.assertEqual(push.users_due(self.at('09:00')), [])

    def test_logged_dose_is_skipped(self):
        MedicationLog.objects.create(medication=self.med, datetime=self.at('08:30'))
        self.assertEqual(push.users_due(self.at('09:00')), [])

    def test_generic_text_and_gone_subscriptions_removed(self):
        with mock.patch('pywebpush.webpush') as webpush:
            self.assertEqual(push.send_to_user(self.user), 1)
        data = json.loads(webpush.call_args.kwargs['data'])
        self.assertNotIn('Secreto', json.dumps(data))
        self.assertEqual(data['url'], '/medicacion')

        # Third Party
        from pywebpush import WebPushException

        gone = WebPushException('gone', response=mock.Mock(status_code=410))
        with mock.patch('pywebpush.webpush', side_effect=gone):
            push.send_to_user(self.user)
        self.assertFalse(PushSubscription.objects.exists())

    def test_off_without_keys(self):
        with self.settings(WGER_SETTINGS={**settings.WGER_SETTINGS, 'VAPID_PRIVATE_KEY': None}):
            self.assertEqual(push.send_due_reminders(self.at('09:00')), 0)

    def test_generated_keys_are_usable(self):
        # Standard Library
        from io import StringIO

        # Django
        from django.core.management import call_command

        out = StringIO()
        call_command('generate-vapid-keys', stdout=out)
        lines = dict(line.split('=', 1) for line in out.getvalue().split())
        vapid = Vapid01.from_string(lines['VAPID_PRIVATE_KEY'])
        self.assertTrue(vapid.sign({'aud': 'https://push.example', 'sub': 'mailto:a@example.com'}))


class PushApiTestCase(WgerTestCase):
    URL = '/api/v2/push-subscription/'
    SUB = {'endpoint': 'https://push.example/x', 'p256dh': 'k', 'auth': 'a'}

    def setUp(self):
        super().setUp()
        self.override = self.settings(WGER_SETTINGS={**settings.WGER_SETTINGS, **KEYS})
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        super().tearDown()

    def test_public_key_subscribe_and_unsubscribe(self):
        api = api_as('test')
        self.assertEqual(api.get(self.URL).data, {'public_key': 'pub'})
        self.assertEqual(api.post(self.URL, self.SUB, format='json').status_code, 201)
        self.assertEqual(PushSubscription.objects.get().user.username, 'test')
        self.assertEqual(
            api.delete(self.URL, {'endpoint': self.SUB['endpoint']}, format='json').status_code, 204
        )
        self.assertFalse(PushSubscription.objects.exists())

    def test_only_https_endpoints(self):
        bad = {**self.SUB, 'endpoint': 'http://push.example/x'}
        self.assertEqual(api_as('test').post(self.URL, bad, format='json').status_code, 400)

    def test_anonymous_refused(self):
        # Third Party
        from rest_framework.test import APIClient

        self.assertIn(APIClient().get(self.URL).status_code, (401, 403))
