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
Saved meals shared along trainer assignments

The web client keeps each user's saved meals in a nutrition plan of their own
named SAVED_MEALS_PLAN. Nothing is copied:

- a trainer sees the saved meals of the clients assigned to them;
- a client sees the saved meals their trainer chose to share with them
  (SavedMealShare), as long as that trainer still looks after them.

Both are read only. Using one (logging it, putting it in a diet) copies its
foods, as with any saved meal.
"""

# Django
from django.contrib.auth.models import User
from django.db.models import Q

# wger
from wger.gym.models import TrainerClient
from wger.nutrition.models import (
    Meal,
    SavedMealShare,
)


SAVED_MEALS_PLAN = 'Comidas guardadas GT'


def visible_meals(user: User):
    """
    The saved meals of other users this user can see
    """
    clients = TrainerClient.objects.filter(trainer=user).values_list('client_id', flat=True)
    trainers = TrainerClient.objects.filter(client=user).values_list('trainer_id', flat=True)
    return (
        Meal.objects.filter(plan__description=SAVED_MEALS_PLAN)
        .filter(Q(plan__user_id__in=clients) | Q(plan__user_id__in=trainers, shares__client=user))
        .exclude(plan__user=user)
        .distinct()
    )


def shared_with(meal: Meal) -> list[int]:
    """
    The assigned clients the meal's owner shares it with
    """
    clients = TrainerClient.objects.filter(trainer=meal.plan.user).values_list(
        'client_id', flat=True
    )
    return sorted(meal.shares.filter(client_id__in=clients).values_list('client_id', flat=True))


def share_with_clients(meal: Meal, client_ids) -> list[int]:
    """
    Make exactly these clients of the meal's owner see it

    Users that are not assigned to the owner are ignored.
    """
    trainer = meal.plan.user
    assigned = set(
        TrainerClient.objects.filter(trainer=trainer).values_list('client_id', flat=True)
    )
    wanted = assigned & {int(c) for c in client_ids}
    meal.shares.exclude(client_id__in=wanted).delete()
    SavedMealShare.objects.bulk_create(
        [SavedMealShare(meal=meal, client_id=c) for c in sorted(wanted)], ignore_conflicts=True
    )
    return shared_with(meal)
