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
Sharing of the personal exercise libraries along trainer assignments

Same rules as the food libraries (wger.nutrition.user_food_sharing):

- A trainer gets every exercise of their clients, marked with the client in
  added_by.
- A client only gets the exercises their trainer chooses to share with them,
  marked with the trainer. Exercises in a routine a trainer assigns reach the
  client because the copied routine uses them.
- Only the user's own exercises are passed on automatically (added_by empty),
  so a client never receives what another client added.
"""

# Django
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q

# wger
from wger.exercises.models import (
    Exercise,
    ExerciseImage,
    ExerciseVideo,
    Translation,
    UserExercise,
)
from wger.gym.models import TrainerClient


def _copy(rows, target_user_ids, source_user):
    UserExercise.objects.bulk_create(
        [
            UserExercise(
                user_id=target, exercise_id=r.exercise_id, origin=r.origin, added_by=source_user
            )
            for r in rows
            for target in target_user_ids
        ],
        ignore_conflicts=True,
    )


def share_exercise(item: UserExercise):
    """
    Pass an exercise the user just added on to their trainers
    """
    if item.added_by_id is not None:
        return
    trainers = TrainerClient.objects.filter(client=item.user).values_list('trainer_id', flat=True)
    _copy([item], list(trainers), item.user)


def share_between(trainer: User, client: User):
    """
    Give a trainer the exercises of a newly assigned client
    """
    _copy(UserExercise.objects.filter(user=client, added_by=None), [trainer.pk], client)


def shared_with(item: UserExercise) -> list[int]:
    """
    The clients that have this exercise from its owner
    """
    clients = TrainerClient.objects.filter(trainer=item.user).values_list('client_id', flat=True)
    return sorted(
        UserExercise.objects.filter(
            user_id__in=clients, exercise_id=item.exercise_id, added_by=item.user
        ).values_list('user_id', flat=True)
    )


def already_have(item: UserExercise) -> list[int]:
    """
    The owner's clients that have this exercise on their own, not from the owner
    """
    clients = TrainerClient.objects.filter(trainer=item.user).values_list('client_id', flat=True)
    return sorted(
        UserExercise.objects.filter(user_id__in=clients, exercise_id=item.exercise_id)
        .exclude(added_by=item.user)
        .values_list('user_id', flat=True)
    )


def share_with_clients(item: UserExercise, client_ids) -> list[int]:
    """
    Make exactly these clients of the owner have the exercise from them

    Clients not assigned to the owner are ignored. Clients left out lose the
    copy the owner gave them, never an exercise they had on their own.
    """
    trainer = item.user
    assigned = set(
        TrainerClient.objects.filter(trainer=trainer).values_list('client_id', flat=True)
    )
    wanted = assigned & {int(c) for c in client_ids}
    UserExercise.objects.filter(
        user_id__in=assigned - wanted, exercise_id=item.exercise_id, added_by=trainer
    ).delete()
    _copy([item], sorted(wanted), trainer)
    return shared_with(item)


def give_routine_exercises(exercise_ids, client: User, trainer: User):
    """
    A trainer handing a routine to a client: its exercises reach the client's
    library as coming from the trainer. Exercises the client already has stay
    as they are.
    """
    UserExercise.objects.bulk_create(
        [
            UserExercise(user=client, exercise_id=pk, origin=UserExercise.USED, added_by=trainer)
            for pk in set(exercise_ids)
        ],
        ignore_conflicts=True,
    )


def remember(user_id: int, exercise_id: int, origin: str = UserExercise.USED) -> UserExercise:
    """
    Add an exercise the user put in a routine or logged to their library
    """
    item, _ = UserExercise.objects.get_or_create(
        user_id=user_id, exercise_id=exercise_id, defaults={'origin': origin}
    )
    return item


def all_trainers(exclude: User | None = None):
    """
    The active trainer accounts, by name
    """
    perm = Q(groups__permissions__codename='gym_trainer') | Q(
        user_permissions__codename='gym_trainer'
    )
    qs = User.objects.filter(perm, is_active=True).distinct()
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return list(qs.order_by('first_name', 'last_name', 'username'))


def shared_with_trainers(item: UserExercise) -> list[int]:
    """
    The trainers that have this exercise from the administrator
    """
    trainers = [t.pk for t in all_trainers(exclude=item.user)]
    return sorted(
        UserExercise.objects.filter(
            user_id__in=trainers, exercise_id=item.exercise_id, added_by=item.user
        ).values_list('user_id', flat=True)
    )


def share_with_trainers(item: UserExercise, trainer_ids) -> list[int]:
    """
    The server administrator giving an exercise to exactly these trainers

    Trainers who have it on their own keep it; copies from the administrator
    to trainers no longer chosen are taken back.
    """
    trainers = {t.pk for t in all_trainers(exclude=item.user)}
    wanted = trainers & {int(t) for t in trainer_ids}
    UserExercise.objects.filter(
        user_id__in=trainers - wanted, exercise_id=item.exercise_id, added_by=item.user
    ).delete()
    _copy([item], sorted(wanted), item.user)
    return shared_with_trainers(item)


@transaction.atomic
def create_own_exercise(user: User, data: dict) -> UserExercise:
    """
    A trainer's own exercise: private, in their library as created
    """
    author = user.get_full_name() or user.username
    exercise = Exercise.objects.create(
        category=data['category'],
        is_private=True,
        owner=user,
        license_author=author,
    )
    exercise.muscles.set(data.get('muscles') or [])
    exercise.muscles_secondary.set(data.get('muscles_secondary') or [])
    exercise.equipment.set(data.get('equipment') or [])
    Translation.objects.create(
        exercise=exercise,
        language=data['language'],
        name=data['name'],
        description=data.get('description') or '',
        license_author=author,
    )
    if data.get('image'):
        ExerciseImage.objects.create(
            exercise=exercise, image=data['image'], is_main=True, license_author=author
        )
    if data.get('video'):
        ExerciseVideo.objects.create(
            exercise=exercise, video=data['video'], is_main=True, license_author=author
        )
    item, _ = UserExercise.objects.update_or_create(
        user=user,
        exercise=exercise,
        defaults={'origin': UserExercise.CREATED, 'added_by': None},
    )
    return item
