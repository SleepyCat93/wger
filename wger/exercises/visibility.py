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

"""
Who finds a trainer's own (private) exercises

The catalogue is shared by everyone on the server. A private exercise, one a
trainer created, is only found by the people who have it in their library:
the trainer, the clients they shared it with or gave a routine with it, the
trainers the server administrator shared it with. Server administrators
(manage_gyms) find them all.
"""

# Django
from django.db.models import (
    Q,
    QuerySet,
)

# wger
from wger.exercises.models import UserExercise


def sees_every_exercise(user) -> bool:
    return bool(
        user is not None
        and user.is_authenticated
        and (user.is_superuser or user.has_perm('gym.manage_gyms'))
    )


def visible_exercises(qs: QuerySet, user, path: str = '') -> QuerySet:
    """
    Narrow a queryset to the exercises the user may find

    path leads from the queryset's model to the exercise, e.g. 'exercise'
    for translations or images; empty for exercises themselves.
    """
    if sees_every_exercise(user):
        return qs
    prefix = f'{path}__' if path else ''
    public = Q(**{f'{prefix}is_private': False})
    if user is None or not user.is_authenticated:
        return qs.filter(public)
    mine = UserExercise.objects.filter(user=user).values('exercise_id')
    return qs.filter(public | Q(**{f'{path or "pk"}__in': mine}))


def public_exercises(qs: QuerySet, path: str = '') -> QuerySet:
    """
    Only the public catalogue, for responses cached for everyone
    """
    prefix = f'{path}__' if path else ''
    return qs.filter(**{f'{prefix}is_private': False})
