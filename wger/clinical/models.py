#  This file is part of wger Workout Manager <https://github.com/wger-project>.
#  Copyright (C) 2013 - 2021 wger Team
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
#  along with this program.  If not, see <http://www.gnu.org/licenses/>.

# Django
from django.contrib.auth.models import User
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models


# 1 = very bad / very low, 5 = very good / very high.
SCALE = [MinValueValidator(1), MaxValueValidator(5)]


class MedicationKind(models.TextChoices):
    MEDICATION = 'medication'
    SUPPLEMENT = 'supplement'
    GLP1 = 'glp1', 'GLP-1'


class Medication(models.Model):
    """
    A medicine or supplement the user takes, with its usual dose and schedule
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='medications')
    name = models.CharField(max_length=100)
    kind = models.CharField(
        max_length=20, choices=MedicationKind.choices, default=MedicationKind.MEDICATION
    )
    dose = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    unit = models.CharField(max_length=20, blank=True, default='')
    times = models.JSONField(
        default=list, blank=True, help_text='Times of day it is taken, as "HH:MM" strings'
    )
    weekdays = models.JSONField(
        default=list,
        blank=True,
        help_text='Days of the week it is taken, 0 = Monday; empty means every day',
    )
    start = models.DateField(null=True, blank=True)
    end = models.DateField(null=True, blank=True)
    notes = models.TextField(max_length=1000, blank=True, default='')
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-active', 'name', 'id')

    def __str__(self):
        return self.name

    def get_owner_object(self):
        return self


class MedicationLog(models.Model):
    """
    One dose taken (or skipped), e.g. a weekly GLP-1 injection
    """

    medication = models.ForeignKey(Medication, on_delete=models.CASCADE, related_name='logs')
    datetime = models.DateTimeField()
    dose = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    unit = models.CharField(max_length=20, blank=True, default='')
    taken = models.BooleanField(default=True, help_text='False when the dose was skipped')
    site = models.CharField(
        max_length=40, blank=True, default='', help_text='Injection site, for injectables'
    )
    notes = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ('-datetime', '-id')

    def __str__(self):
        return f'{self.medication} {self.datetime:%Y-%m-%d %H:%M}'

    def get_owner_object(self):
        return self.medication


class LabResult(models.Model):
    """
    One value of a lab test (glucose, cholesterol...), with its reference range
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lab_results')
    date = models.DateField()
    test = models.CharField(
        max_length=40, help_text='Key of a known test (e.g. glucose) or "custom"'
    )
    name = models.CharField(max_length=100)
    value = models.DecimalField(max_digits=12, decimal_places=4)
    unit = models.CharField(max_length=20, blank=True, default='')
    reference_low = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    reference_high = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    laboratory = models.CharField(max_length=100, blank=True, default='')
    notes = models.CharField(max_length=500, blank=True, default='')
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-date', 'name', 'id')

    def __str__(self):
        return f'{self.name} {self.date}'

    def get_owner_object(self):
        return self


class DailyCheck(models.Model):
    """
    How the user is doing on one day: sleep, mood, stress (1 to 5) and water drunk
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='daily_checks')
    date = models.DateField()
    sleep_hours = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(24)],
    )
    sleep_quality = models.PositiveSmallIntegerField(null=True, blank=True, validators=SCALE)
    mood = models.PositiveSmallIntegerField(null=True, blank=True, validators=SCALE)
    stress = models.PositiveSmallIntegerField(null=True, blank=True, validators=SCALE)
    water_ml = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(20000)])
    notes = models.CharField(max_length=500, blank=True, default='')
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-date',)
        constraints = [
            models.UniqueConstraint(fields=('user', 'date'), name='clinical_dailycheck_user_date')
        ]

    def __str__(self):
        return f'{self.user} {self.date}'

    def get_owner_object(self):
        return self


class CycleSettings(models.Model):
    """
    Whether the user tracks their menstrual cycle, and its usual lengths

    Only the user changes it; a trainer acting as the client can read it.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='cycle_settings')
    enabled = models.BooleanField(default=False)
    cycle_length = models.PositiveSmallIntegerField(
        default=28, validators=[MinValueValidator(15), MaxValueValidator(60)]
    )
    period_length = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(15)]
    )
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Cycle settings of {self.user}'

    def get_owner_object(self):
        return self


class Flow(models.IntegerChoices):
    NONE = 0
    SPOTTING = 1
    LIGHT = 2
    MEDIUM = 3
    HEAVY = 4


class CycleDay(models.Model):
    """
    One day of the menstrual cycle: bleeding and symptoms. Only the user changes it.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='cycle_days')
    date = models.DateField()
    flow = models.PositiveSmallIntegerField(choices=Flow.choices, default=Flow.NONE)
    symptoms = models.JSONField(default=list, blank=True, help_text='Symptom keys, e.g. "cramps"')
    notes = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ('-date',)
        constraints = [
            models.UniqueConstraint(fields=('user', 'date'), name='clinical_cycleday_user_date')
        ]

    def __str__(self):
        return f'{self.user} {self.date}'

    def get_owner_object(self):
        return self


class PushSubscription(models.Model):
    """
    A browser or installed web app (PWA) that receives the user's medication
    reminders by Web Push. Only generic text is ever sent through it.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='push_subscriptions')
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('id',)

    def __str__(self):
        return f'{self.user_id}: {self.endpoint[:40]}'

    def get_owner_object(self):
        return self
