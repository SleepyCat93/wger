# Generated for GT on 2026-11-30

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('gym', '0010_client_goal'),
    ]

    operations = [
        migrations.AlterField(
            model_name='clientgoal',
            name='use_macros',
            field=models.BooleanField(
                blank=True,
                default=None,
                null=True,
                verbose_name='Use macro goals',
            ),
        ),
    ]
