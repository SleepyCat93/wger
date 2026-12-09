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

"""
Settings a GT server must not run without

Several protections of this fork switch themselves off when their setting is
missing (no consent asked, no login challenge, any origin or host accepted),
so an incomplete .env would silently drop them. With GT_SETTINGS_CHECK on
(the default in settings.main, which the Docker image uses) each missing one
is an error: `migrate` refuses to run and the container does not start.

Turn it off only for a development or test server: GT_SETTINGS_CHECK=False.
"""

# Django
from django.conf import settings
from django.core.checks import (
    Error,
    Warning,
    register,
)


REQUIRED_WGER_SETTINGS = {
    'ALTCHA_HMAC_KEY': 'proof-of-work challenge at login (wger.core.login_challenge)',
    'CONSENT_VERSION': 'privacy terms every user accepts before their data is used',
    'PROCESSOR_AGREEMENT_VERSION': 'data processing agreement trainers accept (GDPR art. 28)',
}


@register('gt')
def gt_settings_check(app_configs, **kwargs):
    if not getattr(settings, 'GT_SETTINGS_CHECK', False):
        return []

    errors = []
    hint_off = 'Only for a development or test server: GT_SETTINGS_CHECK=False.'

    if settings.DEBUG:
        errors.append(Error('DEBUG is on', hint='DJANGO_DEBUG=False', id='gt.E001'))

    if '*' in settings.ALLOWED_HOSTS:
        errors.append(
            Error(
                'ALLOWED_HOSTS accepts any host',
                hint=f'List the server names, comma separated. {hint_off}',
                id='gt.E002',
            )
        )

    if getattr(settings, 'CORS_ORIGIN_ALLOW_ALL', False) or getattr(
        settings, 'CORS_ALLOW_ALL_ORIGINS', False
    ):
        errors.append(
            Error(
                'CORS lets any web page call the API',
                hint=f'Set CORS_ALLOWED_ORIGINS (the web and https://localhost). {hint_off}',
                id='gt.E003',
            )
        )

    for name, purpose in REQUIRED_WGER_SETTINGS.items():
        if not settings.WGER_SETTINGS.get(name):
            errors.append(
                Error(
                    f'{name} is not set',
                    hint=f'Without it there is no {purpose}. {hint_off}',
                    id='gt.E004',
                )
            )

    if not settings.WGER_SETTINGS.get('EMAIL_2FA_FOR_TRAINERS'):
        errors.append(
            Warning(
                'EMAIL_2FA_FOR_TRAINERS is off',
                hint='Trainers and managers sign in with the password alone.',
                id='gt.W001',
            )
        )

    return errors
