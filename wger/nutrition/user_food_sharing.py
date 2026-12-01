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
Sharing of the personal food libraries along trainer assignments

- A trainer gets every food of their clients (created, scanned or logged),
  marked with the client in added_by, so they find and reuse them.
- A client gets the foods their trainer created or scanned, marked with the
  trainer.
- Only the user's own foods are shared (added_by empty), so a client never
  receives what another client added.

Ingredients are shared by the whole server, so a copy is just another row
pointing at the same ingredient. A food already in the target's library is
left as it is.
"""

# Django
from django.contrib.auth.models import User

# wger
from wger.gym.models import TrainerClient
from wger.nutrition.models import UserFood


FROM_TRAINER = (UserFood.CREATED, UserFood.SCANNED)


def _copy(rows, target_user_ids, source_user):
    UserFood.objects.bulk_create(
        [
            UserFood(
                user_id=target, ingredient_id=r.ingredient_id, origin=r.origin, added_by=source_user
            )
            for r in rows
            for target in target_user_ids
        ],
        ignore_conflicts=True,
    )


def share_food(food: UserFood):
    """
    Pass a food the user just added on to their trainers and clients
    """
    if food.added_by_id is not None:
        return

    trainers = TrainerClient.objects.filter(client=food.user).values_list('trainer_id', flat=True)
    _copy([food], list(trainers), food.user)

    if food.origin in FROM_TRAINER:
        clients = TrainerClient.objects.filter(trainer=food.user).values_list(
            'client_id', flat=True
        )
        _copy([food], list(clients), food.user)


def share_between(trainer: User, client: User):
    """
    Exchange the libraries of a trainer and a newly assigned client
    """
    _copy(UserFood.objects.filter(user=client, added_by=None), [trainer.pk], client)
    _copy(
        UserFood.objects.filter(user=trainer, added_by=None, origin__in=FROM_TRAINER),
        [client.pk],
        trainer,
    )


def remember(user_id: int, ingredient_id: int):
    """
    Add an ingredient the user logged or put in a plan to their library
    """
    food, created = UserFood.objects.get_or_create(
        user_id=user_id, ingredient_id=ingredient_id, defaults={'origin': UserFood.LOGGED}
    )
    return food
