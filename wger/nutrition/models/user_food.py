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
from django.contrib.auth.models import User
from django.db import models as m
from django.utils.translation import gettext_lazy as _

# wger
from wger.nutrition.models.ingredient import Ingredient


class UserFood(m.Model):
    """
    A food in a user's own library

    Ingredients are shared by everyone on the server; this is the user's list
    of the ones they created, scanned or logged, so they find them again.
    Removing a food from the library never deletes the ingredient.

    Foods are also shared along trainer assignments (see
    wger.nutrition.user_food_sharing): a trainer gets the foods of their
    clients, and clients get the foods their trainer created or scanned.
    Those copies name the user they came from in added_by.
    """

    CREATED = 'created'
    SCANNED = 'scanned'
    LOGGED = 'logged'
    ORIGINS = (
        (CREATED, _('Created')),
        (SCANNED, _('Scanned')),
        (LOGGED, _('Logged')),
    )

    user = m.ForeignKey(User, verbose_name=_('User'), on_delete=m.CASCADE, related_name='foods')
    ingredient = m.ForeignKey(
        Ingredient, verbose_name=_('Ingredient'), on_delete=m.CASCADE, related_name='+'
    )
    origin = m.CharField(verbose_name=_('Origin'), max_length=10, choices=ORIGINS, default=LOGGED)
    added = m.DateTimeField(verbose_name=_('Added'), auto_now_add=True)
    added_by = m.ForeignKey(
        User,
        verbose_name=_('Added by'),
        help_text=_('The client or trainer this food came from; empty for your own'),
        on_delete=m.CASCADE,
        null=True,
        blank=True,
        related_name='+',
    )

    class Meta:
        ordering = ('ingredient__name',)
        constraints = [
            m.UniqueConstraint(fields=('user', 'ingredient'), name='unique_user_food'),
        ]

    def __str__(self):
        return f'{self.ingredient} in the library of {self.user}'

    def get_owner_object(self):
        return self
