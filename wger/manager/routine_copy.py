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
Copying a routine with its days, slots, exercises and progression configs
"""

# Standard Library
import copy
import datetime

# Django
from django.contrib.auth.models import User
from django.db import transaction

# wger
from wger.manager.models import (
    AbstractChangeConfig,
    Routine,
    SlotEntry,
)


def _copy_configs(configs, slot_entry: SlotEntry):
    config: AbstractChangeConfig
    for config in configs:
        config_copy = copy.copy(config)
        config_copy.pk = None
        config_copy.slot_entry = slot_entry
        config_copy.save()


@transaction.atomic
def copy_routine(
    routine: Routine,
    user: User,
    start: datetime.date | None = None,
    end: datetime.date | None = None,
    name: str | None = None,
) -> Routine:
    """
    A copy of the routine for the user, never a template, from start (today
    by default) to end (as long as the original by default)
    """
    routine_copy: Routine = copy.copy(routine)
    routine_copy.pk = None
    routine_copy.created = None
    routine_copy.user = user
    routine_copy.is_template = False
    routine_copy.is_public = False
    if name:
        routine_copy.name = name

    routine_copy.start = start or datetime.date.today()
    routine_copy.end = end or routine_copy.start + routine.duration
    routine_copy.save()

    for day in routine.days.all():
        day_copy = copy.copy(day)
        day_copy.pk = None
        day_copy.routine = routine_copy
        day_copy.save()

        for current_slot in day.slots.all():
            slot_copy = copy.copy(current_slot)
            slot_copy.pk = None
            slot_copy.day = day_copy
            slot_copy.save()

            for current_entry in current_slot.entries.all():
                entry_copy = copy.copy(current_entry)
                entry_copy.pk = None
                entry_copy.slot = slot_copy
                entry_copy.save()

                for related in (
                    'weightconfig_set',
                    'maxweightconfig_set',
                    'repetitionsconfig_set',
                    'maxrepetitionsconfig_set',
                    'rirconfig_set',
                    'maxrirconfig_set',
                    'restconfig_set',
                    'maxrestconfig_set',
                    'setsconfig_set',
                    'maxsetsconfig_set',
                ):
                    _copy_configs(getattr(current_entry, related).all(), entry_copy)

    return routine_copy
