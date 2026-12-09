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

# Django
from django.conf import settings
from django.test import (
    SimpleTestCase,
    override_settings,
)

# wger
from wger.core.gt_checks import gt_settings_check


COMPLETE = {
    'ALTCHA_HMAC_KEY': 'k',
    'CONSENT_VERSION': '2026-12-06',
    'PROCESSOR_AGREEMENT_VERSION': '2026-12',
    'EMAIL_2FA_FOR_TRAINERS': True,
}


def server(**wger):
    return override_settings(
        GT_SETTINGS_CHECK=True,
        DEBUG=False,
        ALLOWED_HOSTS=['luigi.example.ts.net', 'nginx'],
        CORS_ORIGIN_ALLOW_ALL=False,
        WGER_SETTINGS={**settings.WGER_SETTINGS, **COMPLETE, **wger},
    )


def ids():
    return [e.id for e in gt_settings_check(None)]


class GtSettingsCheckTestCase(SimpleTestCase):
    """A server missing a security setting refuses to start instead of dropping it"""

    def test_off_by_default_outside_the_docker_settings(self):
        with override_settings(GT_SETTINGS_CHECK=False, ALLOWED_HOSTS=['*']):
            self.assertEqual(gt_settings_check(None), [])

    def test_a_complete_server_passes(self):
        with server():
            self.assertEqual(gt_settings_check(None), [])

    def test_any_host_is_an_error(self):
        with server(), override_settings(ALLOWED_HOSTS=['*']):
            self.assertEqual(ids(), ['gt.E002'])

    def test_open_cors_is_an_error(self):
        with server(), override_settings(CORS_ORIGIN_ALLOW_ALL=True):
            self.assertEqual(ids(), ['gt.E003'])

    def test_debug_is_an_error(self):
        with server(), override_settings(DEBUG=True):
            self.assertEqual(ids(), ['gt.E001'])

    def test_each_missing_protection_is_an_error(self):
        for name in ('ALTCHA_HMAC_KEY', 'CONSENT_VERSION', 'PROCESSOR_AGREEMENT_VERSION'):
            with self.subTest(name), server(**{name: None}):
                errors = gt_settings_check(None)
                self.assertEqual([e.id for e in errors], ['gt.E004'])
                self.assertIn(name, errors[0].msg)
                self.assertTrue(errors[0].is_serious())

    def test_no_email_code_for_trainers_is_a_warning(self):
        with server(EMAIL_2FA_FOR_TRAINERS=False):
            errors = gt_settings_check(None)
            self.assertEqual([e.id for e in errors], ['gt.W001'])
            self.assertFalse(errors[0].is_serious())
