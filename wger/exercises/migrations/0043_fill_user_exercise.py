from django.db import migrations


def fill_libraries(apps, schema_editor):
    """
    Put the exercises everyone already has in routines or logs in their
    library, and give trainers the exercises of their clients (see
    wger.exercises.user_exercise_sharing)
    """
    UserExercise = apps.get_model('exercises', 'UserExercise')
    SlotEntry = apps.get_model('manager', 'SlotEntry')
    WorkoutLog = apps.get_model('manager', 'WorkoutLog')
    TrainerClient = apps.get_model('gym', 'TrainerClient')

    used = set(SlotEntry.objects.values_list('slot__day__routine__user_id', 'exercise_id'))
    used |= set(WorkoutLog.objects.values_list('user_id', 'exercise_id'))
    UserExercise.objects.bulk_create(
        [UserExercise(user_id=u, exercise_id=e, origin='used') for u, e in used if u and e],
        batch_size=1000,
        ignore_conflicts=True,
    )

    for pair in TrainerClient.objects.all():
        copies = [
            UserExercise(
                user_id=pair.trainer_id,
                exercise_id=x.exercise_id,
                origin=x.origin,
                added_by_id=pair.client_id,
            )
            for x in UserExercise.objects.filter(user_id=pair.client_id, added_by=None)
        ]
        UserExercise.objects.bulk_create(copies, batch_size=1000, ignore_conflicts=True)


class Migration(migrations.Migration):
    """
    Separate from 0042: on PostgreSQL, inserting rows in the same transaction
    that creates the table leaves foreign key checks pending.
    """

    dependencies = [
        ('exercises', '0042_user_exercise'),
        ('gym', '0012_client_consent'),
        ('manager', '0031_add_notes_to_workout_log'),
    ]

    operations = [
        migrations.RunPython(fill_libraries, migrations.RunPython.noop),
    ]
