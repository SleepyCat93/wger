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
            user=self.user, endpoint='https://fcm.googleapis.com/fcm/send/1', p256dh='k', auth='a'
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
    SUB = {'endpoint': 'https://fcm.googleapis.com/fcm/send/x', 'p256dh': 'k', 'auth': 'a'}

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

    def test_only_browser_push_services(self):
        """The server POSTs to the endpoint: no other host (SSRF)"""
        api = api_as('test')
        for endpoint in (
            'https://luigi.tailddf2b1.ts.net:16443/api/v2/',
            'https://fcm.googleapis.com:8443/x',
            'https://user:pw@fcm.googleapis.com/x',
            'https://fcm.googleapis.com.evil.example/x',
            'https://evilnotify.windows.com/x',
            'https://127.0.0.1/x',
        ):
            bad = {**self.SUB, 'endpoint': endpoint}
            self.assertEqual(api.post(self.URL, bad, format='json').status_code, 400, endpoint)
        self.assertFalse(PushSubscription.objects.exists())
        for endpoint in (
            'https://updates.push.services.mozilla.com/wpush/v2/x',
            'https://wns2-db5p.notify.windows.com/w/?token=x',
        ):
            good = {**self.SUB, 'endpoint': endpoint}
            self.assertEqual(api.post(self.URL, good, format='json').status_code, 201, endpoint)

    def test_stored_endpoint_not_allowed_is_not_used(self):
        user = User.objects.get(username='test')
        PushSubscription.objects.create(
            user=user, endpoint='https://internal.example/x', p256dh='k', auth='a'
        )
        with mock.patch('pywebpush.webpush') as send:
            self.assertEqual(push.send_to_user(user), 0)
        send.assert_not_called()
        self.assertFalse(PushSubscription.objects.exists())

    def test_few_devices_per_user(self):
        api = api_as('test')
        for i in range(12):
            sub = {**self.SUB, 'endpoint': f'https://fcm.googleapis.com/fcm/send/{i}'}
            self.assertEqual(api.post(self.URL, sub, format='json').status_code, 201)
        kept = PushSubscription.objects.filter(user__username='test')
        self.assertEqual(kept.count(), 10)
        self.assertFalse(kept.filter(endpoint__endswith='/send/0').exists())
        self.assertTrue(kept.filter(endpoint__endswith='/send/11').exists())

    def test_missing_setting_keeps_browser_services(self):
        with self.settings(WGER_SETTINGS={**settings.WGER_SETTINGS, 'PUSH_ALLOWED_HOSTS': None}):
            self.assertTrue(push.allowed_endpoint('https://fcm.googleapis.com/fcm/send/x'))
            self.assertFalse(push.allowed_endpoint('https://internal.example/x'))

    def test_device_moved_from_another_account_is_kept(self):
        other = User.objects.get(username='admin')
        moved = 'https://fcm.googleapis.com/fcm/send/moved'
        PushSubscription.objects.create(user=other, endpoint=moved, p256dh='k', auth='a')
        api = api_as('test')
        for i in range(10):
            sub = {**self.SUB, 'endpoint': f'https://fcm.googleapis.com/fcm/send/{i}'}
            api.post(self.URL, sub, format='json')
        self.assertEqual(
            api.post(self.URL, {**self.SUB, 'endpoint': moved}, format='json').status_code, 201
        )
        kept = PushSubscription.objects.filter(user__username='test')
        self.assertEqual(kept.count(), 10)
        self.assertTrue(kept.filter(endpoint=moved).exists())

    def test_anonymous_refused(self):
        # Third Party
        from rest_framework.test import APIClient

        self.assertIn(APIClient().get(self.URL).status_code, (401, 403))


class RestTimerTestCase(WgerTestCase):
    """
    One push at the end of the rest between sets, only the newest counts
    """

    url = '/api/v2/rest-timer/'

    def setUp(self):
        super().setUp()
        cache.clear()
        self.override = self.settings(
            WGER_SETTINGS={**settings.WGER_SETTINGS, **KEYS, 'USE_CELERY': True}
        )
        self.override.enable()
        self.user = User.objects.get(username='test')
        PushSubscription.objects.create(
            user=self.user, endpoint='https://web.push.apple.com/1', p256dh='k', auth='a'
        )

    def tearDown(self):
        self.override.disable()
        super().tearDown()

    @mock.patch('wger.clinical.tasks.send_rest_over_push_task.apply_async')
    def test_schedules_and_only_newest_is_sent(self, queue):
        api = api_as('test')
        response = api.post(self.url, {'seconds': 90}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['scheduled'])
        ((user_id, first),) = [c.args[0] for c in queue.call_args_list]
        self.assertEqual(queue.call_args.kwargs['countdown'], 90)

        api.post(self.url, {'seconds': 60}, format='json')
        second = queue.call_args.args[0][1]

        with mock.patch('pywebpush.webpush') as send:
            self.assertEqual(push.send_rest_over(user_id, first), 0)
            self.assertEqual(push.send_rest_over(user_id, second), 1)
            # Once only
            self.assertEqual(push.send_rest_over(user_id, second), 0)
        body = json.loads(send.call_args.kwargs['data'])
        self.assertEqual(body['kind'], 'rest')
        self.assertEqual(send.call_args.kwargs['ttl'], 60)

    @mock.patch('wger.clinical.tasks.send_rest_over_push_task.apply_async')
    def test_cancel(self, queue):
        api = api_as('test')
        api.post(self.url, {'seconds': 30}, format='json')
        user_id, token = queue.call_args.args[0]
        self.assertEqual(api.delete(self.url).status_code, 204)
        with mock.patch('pywebpush.webpush') as send:
            self.assertEqual(push.send_rest_over(user_id, token), 0)
        send.assert_not_called()

    @mock.patch('wger.clinical.tasks.send_rest_over_push_task.apply_async')
    def test_not_scheduled_without_subscription_or_celery(self, queue):
        PushSubscription.objects.all().delete()
        response = api_as('test').post(self.url, {'seconds': 30}, format='json')
        self.assertFalse(response.data['scheduled'])
        queue.assert_not_called()

    def test_bad_seconds(self):
        api = api_as('test')
        for value in (0, 'x', 99999):
            self.assertEqual(api.post(self.url, {'seconds': value}, format='json').status_code, 400)

    def test_not_while_acting(self):
        # wger
        from wger.gym.models import TrainerClient

        trainer = User.objects.get(username='trainer1')
        client = User.objects.get(username='member1')
        TrainerClient.objects.create(trainer=trainer, client=client)
        api = api_as('trainer1', act_as=client)
        self.assertEqual(api.post(self.url, {'seconds': 30}, format='json').status_code, 403)
