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
- A client only gets the foods their trainer chooses to share with them
  (share_with_clients), marked with the trainer. Nothing goes from a trainer
  to a client on its own.
- Only the user's own foods are passed on automatically (added_by empty), so
  a client never receives what another client added.

Ingredients are shared by the whole server, so a copy is just another row
pointing at the same ingredient. A food already in the target's library is
left as it is.
"""

# Django
from django.contrib.auth.models import User

# wger
from wger.gym.models import TrainerClient
from wger.nutrition.models import UserFood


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
    Pass a food the user just added on to their trainers
    """
    if food.added_by_id is not None:
        return

    trainers = TrainerClient.objects.filter(client=food.user).values_list('trainer_id', flat=True)
    _copy([food], list(trainers), food.user)


def share_between(trainer: User, client: User):
    """
    Give a trainer the foods of a newly assigned client
    """
    _copy(UserFood.objects.filter(user=client, added_by=None), [trainer.pk], client)


def shared_with(food: UserFood) -> list[int]:
    """
    The clients that have this food from its owner
    """
    clients = TrainerClient.objects.filter(trainer=food.user).values_list('client_id', flat=True)
    return sorted(
        UserFood.objects.filter(
            user_id__in=clients, ingredient_id=food.ingredient_id, added_by=food.user
        ).values_list('user_id', flat=True)
    )


def share_with_clients(food: UserFood, client_ids) -> list[int]:
    """
    Make exactly these clients of the food's owner have the food from them

    Clients that are not assigned to the owner are ignored. Clients left out
    lose the copy the owner gave them, but never a food they had on their own.
    """
    trainer = food.user
    assigned = set(
        TrainerClient.objects.filter(trainer=trainer).values_list('client_id', flat=True)
    )
    wanted = assigned & {int(c) for c in client_ids}
    UserFood.objects.filter(
        user_id__in=assigned - wanted, ingredient_id=food.ingredient_id, added_by=trainer
    ).delete()
    _copy([food], sorted(wanted), trainer)
    return shared_with(food)


def remember(user_id: int, ingredient_id: int):
    """
    Add an ingredient the user logged or put in a plan to their library
    """
    food, created = UserFood.objects.get_or_create(
        user_id=user_id, ingredient_id=ingredient_id, defaults={'origin': UserFood.LOGGED}
    )
    return food


def already_have(food: UserFood) -> list[int]:
    """
    The owner's clients that have this food on their own, not from the owner
    """
    clients = TrainerClient.objects.filter(trainer=food.user).values_list('client_id', flat=True)
    return sorted(
        UserFood.objects.filter(user_id__in=clients, ingredient_id=food.ingredient_id)
        .exclude(added_by=food.user)
        .values_list('user_id', flat=True)
    )
