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
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models as m
from django.utils.translation import gettext_lazy as _


class ClientGoal(m.Model):
    """
    Activity goals a trainer sets for a client

    Calorie and macro goals live on the client's nutrition plan. Steps and
    cardio have no place there, so they are kept here, one row per user.
    use_macros tells whether the trainer works with macro goals; null until
    the trainer decides, so clients can fall back on their plan's goals.
    """

    user = m.OneToOneField(
        User,
        verbose_name=_('User'),
        on_delete=m.CASCADE,
        related_name='client_goal',
    )

    steps_per_day = m.PositiveIntegerField(
        verbose_name=_('Steps per day'),
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100000)],
    )

    cardio_minutes_week = m.PositiveIntegerField(
        verbose_name=_('Cardio minutes per week'),
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(5000)],
    )

    water_ml_day = m.PositiveIntegerField(
        verbose_name=_('Water per day (ml)'),
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(10000)],
    )

    use_macros = m.BooleanField(
        verbose_name=_('Use macro goals'),
        null=True,
        blank=True,
        default=None,
    )

    updated = m.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Goals of {self.user}'

    def get_owner_object(self):
        return self
