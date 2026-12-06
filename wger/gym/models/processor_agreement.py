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
from django.db import models as m
from django.utils.translation import gettext_lazy as _


def required_agreement_version() -> str | None:
    """
    The version of the data processing agreement every trainer must accept, or None

    WGER_SETTINGS['PROCESSOR_AGREEMENT_VERSION']; when unset nobody is asked.
    """
    return settings.WGER_SETTINGS.get('PROCESSOR_AGREEMENT_VERSION') or None


class ProcessorAgreement(m.Model):
    """
    A trainer's acceptance of the data processing agreement (GDPR art. 28)

    Each trainer is the controller of their clients' data and the server's
    holder processes it on their behalf. One row per acceptance, so the
    versions and dates are kept as proof; rows go with the trainer's account.
    """

    user = m.ForeignKey(
        User,
        verbose_name=_('User'),
        on_delete=m.CASCADE,
        related_name='processor_agreements',
    )

    version = m.CharField(verbose_name=_('Version'), max_length=20)

    accepted = m.DateTimeField(verbose_name=_('Accepted'), auto_now_add=True)

    class Meta:
        ordering = ('-accepted',)

    def __str__(self):
        return f'Processor agreement {self.version} of {self.user}'

    def get_owner_object(self):
        return self

    @staticmethod
    def has_current(user: User) -> bool:
        """Whether the user accepted the required version (always True when none is)"""
        version = required_agreement_version()
        if version is None:
            return True
        return ProcessorAgreement.objects.filter(user=user, version=version).exists()
