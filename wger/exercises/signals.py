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
    pre_delete,
    pre_save,
)
from django.dispatch import receiver

# Third Party
from easy_thumbnails.files import get_thumbnailer
from easy_thumbnails.signal_handlers import generate_aliases
from easy_thumbnails.signals import saved_file

# wger
from wger.exercises.models import (
    DeletionLog,
    ExerciseImage,
    ExerciseVideo,
    Translation,
)


@receiver(post_delete, sender=ExerciseImage)
def delete_exercise_image_on_delete(sender, instance: ExerciseImage, **kwargs):
    """
    Delete the image along with its thumbnails
    """
    thumbnailer = get_thumbnailer(instance.image)
    thumbnailer.delete_thumbnails()
    instance.image.delete(save=False)


@receiver(pre_save, sender=ExerciseImage)
def delete_exercise_image_on_update(sender, instance: ExerciseImage, **kwargs):
    """
    Delete the corresponding image from the filesystem when the ExerciseImage
    object was edited
    """
    if not instance.pk:
        return False

    try:
        old_file = ExerciseImage.objects.get(pk=instance.pk).image
    except ExerciseImage.DoesNotExist:
        return False

    new_file = instance.image
    if not old_file == new_file and old_file:
        # Deletes the old image as well as its thumbnails
        thumbnailer = get_thumbnailer(old_file)
        thumbnailer.delete_thumbnails()
        old_file.delete(save=False)
    return None


# Generate thumbnails when uploading a new image
saved_file.connect(generate_aliases)


@receiver(post_delete, sender=ExerciseVideo)
def auto_delete_video_on_delete(sender, instance: ExerciseVideo, **kwargs):
    """
    Deletes file when corresponding ExerciseVideo object is deleted
    """
    if instance.video:
        instance.video.delete(save=False)


@receiver(pre_save, sender=ExerciseVideo)
def delete_exercise_video_on_update(sender, instance: ExerciseVideo, **kwargs):
    """
    Deletes file when corresponding ExerciseVideo object was edited
    """
    if not instance.pk:
        return False

    try:
        old_file = ExerciseVideo.objects.get(pk=instance.pk).video
    except ExerciseVideo.DoesNotExist:
        return False

    new_file = instance.video
    if not old_file == new_file and old_file:
        old_file.delete(save=False)
    return None


@receiver(pre_delete, sender=Translation)
def add_deletion_log_translation(sender, instance: Translation, **kwargs):
    DeletionLog.objects.update_or_create(
        uuid=instance.uuid,
        defaults={
            'model_type': DeletionLog.MODEL_TRANSLATION,
            'comment': instance.name,
        },
    )


@receiver(pre_delete, sender=ExerciseImage)
def add_deletion_log_image(sender, instance: ExerciseImage, **kwargs):
    DeletionLog.objects.update_or_create(
        uuid=instance.uuid,
        defaults={'model_type': DeletionLog.MODEL_IMAGE},
    )


@receiver(pre_delete, sender=ExerciseVideo)
def add_deletion_log_video(sender, instance: ExerciseVideo, **kwargs):
    DeletionLog.objects.update_or_create(
        uuid=instance.uuid,
        defaults={'model_type': DeletionLog.MODEL_VIDEO},
    )


def remember_used_exercise(sender, instance, raw: bool = False, **kwargs):
    """
    Exercises put in a routine or logged go to the owner's exercise library
    """
    if raw or not kwargs.get('created') or not instance.exercise_id:
        return

    # Imported here: the sharing module needs the gym app, loaded after this one
    # wger
    from wger.exercises.user_exercise_sharing import remember

    user_id = instance.get_owner_object().user_id
    remember(user_id, instance.exercise_id)


# Lazy references: the manager app is loaded after this one
post_save.connect(remember_used_exercise, sender='manager.SlotEntry')
post_save.connect(remember_used_exercise, sender='manager.WorkoutLog')


def share_new_exercise(sender, instance, created: bool, raw: bool = False, **kwargs):
    """
    New exercises in a library go on to the user's trainers
    """
    if raw or not created:
        return

    # wger
    from wger.exercises.user_exercise_sharing import share_exercise

    share_exercise(instance)


post_save.connect(share_new_exercise, sender='exercises.UserExercise')
