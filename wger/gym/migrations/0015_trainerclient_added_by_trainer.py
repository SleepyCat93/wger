# Generated for GT on 2026-12-06

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('gym', '0014_processor_agreement'),
    ]

    operations = [
        migrations.AddField(
            model_name='trainerclient',
            name='added_by_trainer',
            field=models.BooleanField(
                default=False,
                help_text='Counts towards the clients a trainer may create (TRAINER_CLIENT_LIMIT).',
                verbose_name='Account created by the trainer',
            ),
        ),
    ]
