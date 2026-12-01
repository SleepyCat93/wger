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
from wger.exercises.models.base import Exercise


class UserExercise(m.Model):
    """
    An exercise in a user's own library

    The exercise catalogue is shared by everyone on the server; this is the
    user's list of the ones they created, imported or used in a routine or a
    log, so they find them again. Removing an exercise from the library never
    deletes the exercise.

    Libraries are shared along trainer assignments the same way as the food
    libraries (see wger.exercises.user_exercise_sharing): a trainer gets the
    exercises of their clients, and clients get the ones their trainer chooses
    to share. Those copies name the user they came from in added_by.
    """

    CREATED = 'created'
    IMPORTED = 'imported'
    USED = 'used'
    ORIGINS = (
        (CREATED, _('Created')),
        (IMPORTED, _('Imported')),
        (USED, _('Used')),
    )

    user = m.ForeignKey(
        User, verbose_name=_('User'), on_delete=m.CASCADE, related_name='library_exercises'
    )
    exercise = m.ForeignKey(
        Exercise, verbose_name=_('Exercise'), on_delete=m.CASCADE, related_name='+'
    )
    origin = m.CharField(verbose_name=_('Origin'), max_length=10, choices=ORIGINS, default=USED)
    added = m.DateTimeField(verbose_name=_('Added'), auto_now_add=True)
    added_by = m.ForeignKey(
        User,
        verbose_name=_('Added by'),
        help_text=_('The client or trainer this exercise came from; empty for your own'),
        on_delete=m.CASCADE,
        null=True,
        blank=True,
        related_name='+',
    )

    class Meta:
        ordering = ('-added',)
        constraints = [
            m.UniqueConstraint(fields=('user', 'exercise'), name='unique_user_exercise'),
        ]

    def __str__(self):
        return f'{self.exercise_id} in the library of {self.user}'

    def get_owner_object(self):
        return self
