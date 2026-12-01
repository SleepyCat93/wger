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

# Django
from django.contrib.auth.models import User
from django.db import models as m
from django.utils.translation import gettext_lazy as _

# wger
from wger.nutrition.models.meal import Meal


class SavedMealShare(m.Model):
    """
    A saved meal a trainer shares with one of their clients

    The client sees the meal, read only, while the trainer still looks after
    them; it is not copied. Trainers see their clients' saved meals without
    this (see wger.nutrition.meal_sharing).
    """

    meal = m.ForeignKey(Meal, verbose_name=_('Meal'), on_delete=m.CASCADE, related_name='shares')
    client = m.ForeignKey(
        User, verbose_name=_('Client'), on_delete=m.CASCADE, related_name='shared_meals'
    )
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=('meal', 'client'), name='unique_saved_meal_share'),
        ]

    def __str__(self):
        return f'{self.meal} shared with {self.client}'

    def get_owner_object(self):
        return None
