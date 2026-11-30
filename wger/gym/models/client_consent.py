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

# Django
from django.conf import settings
from django.contrib.auth.models import User
from django.db import models as m
from django.utils.translation import gettext_lazy as _


def required_consent_version() -> str | None:
    """
    The version of the privacy terms every client must accept, or None

    WGER_SETTINGS['CONSENT_VERSION']; when unset nobody is asked.
    """
    return settings.WGER_SETTINGS.get('CONSENT_VERSION') or None


class ClientConsent(m.Model):
    """
    A user's explicit consent to the processing of their health data

    One row per acceptance, so the history of versions and dates is kept as
    proof. Withdrawing consent is done by deleting the account.
    """

    user = m.ForeignKey(
        User,
        verbose_name=_('User'),
        on_delete=m.CASCADE,
        related_name='consents',
    )

    version = m.CharField(verbose_name=_('Version'), max_length=20)

    accepted = m.DateTimeField(verbose_name=_('Accepted'), auto_now_add=True)

    class Meta:
        ordering = ('-accepted',)

    def __str__(self):
        return f'Consent {self.version} of {self.user}'

    def get_owner_object(self):
        return self

    @staticmethod
    def has_current(user: User) -> bool:
        """Whether the user accepted the required version (always True when none is)"""
        version = required_consent_version()
        if version is None:
            return True
        return ClientConsent.objects.filter(user=user, version=version).exists()
