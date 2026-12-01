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
from django.core.validators import MinValueValidator
from django.db import models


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
