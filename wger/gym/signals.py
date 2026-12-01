# -*- coding: utf-8 -*-

# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License

# Django
from django.db.models.signals import (
    post_delete,
    post_save,
)
from django.dispatch import receiver

# wger
from wger.gym.models import (
    Gym,
    GymConfig,
    TrainerClient,
    UserDocument,
)


@receiver(post_save, sender=Gym)
def gym_config(sender, instance, created, **kwargs):
    """
    Creates a configuration entry for newly added gyms
    """
    if not created or kwargs['raw']:
        return

    config = GymConfig()
    config.gym = instance
    config.save()


@receiver(post_delete, sender=UserDocument)
def delete_user_document_on_delete(sender, instance, **kwargs):
    """
    Deletes the document from the disk as well
    """

    instance.document.delete(save=False)


@receiver(post_save, sender=TrainerClient)
def share_food_libraries(sender, instance, created, **kwargs):
    """
    A newly assigned trainer and client get each other's foods and exercises
    """
    if not created or kwargs['raw']:
        return

    # Imported here: the nutrition app is loaded after this one
    # wger
    from wger.exercises.user_exercise_sharing import share_between as share_exercises
    from wger.nutrition.user_food_sharing import share_between

    share_between(instance.trainer, instance.client)
    share_exercises(instance.trainer, instance.client)
