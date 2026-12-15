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

# Standard Library
import re

# Third Party
from rest_framework import serializers

# wger
from wger.clinical.models import (
    CycleDay,
    CycleSettings,
    DailyCheck,
    LabResult,
    Medication,
    MedicationLog,
)


TIME = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')


class MedicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Medication
        fields = (
            'id',
            'name',
            'kind',
            'dose',
            'unit',
            'times',
            'weekdays',
            'start',
            'end',
            'notes',
            'active',
            'created',
        )
        read_only_fields = ('created',)

    def validate_times(self, value):
        if not isinstance(value, list) or len(value) > 12:
            raise serializers.ValidationError('A list of up to 12 times')
        if not all(isinstance(t, str) and TIME.match(t) for t in value):
            raise serializers.ValidationError('Times are written as HH:MM')
        return sorted(set(value))

    def validate_weekdays(self, value):
        if not isinstance(value, list) or not all(
            isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in value
        ):
            raise serializers.ValidationError('Days of the week, 0 (Monday) to 6')
        return sorted(set(value))

    def validate(self, data):
        start = data.get('start', getattr(self.instance, 'start', None))
        end = data.get('end', getattr(self.instance, 'end', None))
        if start and end and end < start:
            raise serializers.ValidationError({'end': ['Before the start']})
        return data


class MedicationLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = MedicationLog
        fields = ('id', 'medication', 'datetime', 'dose', 'unit', 'taken', 'site', 'notes')

    def validate_medication(self, value):
        if value.user_id != self.context['request'].user.pk:
            raise serializers.ValidationError('Not your medication')
        return value


class LabResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = LabResult
        fields = (
            'id',
            'date',
            'test',
            'name',
            'value',
            'unit',
            'reference_low',
            'reference_high',
            'laboratory',
            'notes',
            'created',
        )
        read_only_fields = ('created',)

    def validate(self, data):
        low = data.get('reference_low', getattr(self.instance, 'reference_low', None))
        high = data.get('reference_high', getattr(self.instance, 'reference_high', None))
        if low is not None and high is not None and high < low:
            raise serializers.ValidationError({'reference_high': ['Below the low end']})
        return data


class DailyCheckSerializer(serializers.ModelSerializer):
    """
    One day's sleep, mood, stress and water; one per user and day
    """

    class Meta:
        model = DailyCheck
        fields = (
            'id',
            'date',
            'sleep_hours',
            'sleep_quality',
            'mood',
            'stress',
            'water_ml',
            'notes',
            'updated',
        )
        read_only_fields = ('updated',)

    def validate_date(self, value):
        user = self.context['request'].user
        same = DailyCheck.objects.filter(user=user, date=value)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError('There is already a check for this day.')
        return value


SYMPTOMS = {
    'cramps',
    'headache',
    'bloating',
    'tender_breasts',
    'acne',
    'fatigue',
    'cravings',
    'mood_swings',
    'back_pain',
    'nausea',
}


class CycleSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CycleSettings
        fields = ('enabled', 'cycle_length', 'period_length', 'updated')
        read_only_fields = ('updated',)


class CycleDaySerializer(serializers.ModelSerializer):
    """
    One day of the cycle; one per user and day
    """

    class Meta:
        model = CycleDay
        fields = ('id', 'date', 'flow', 'symptoms', 'notes')

    def validate_symptoms(self, value):
        if not isinstance(value, list) or any(s not in SYMPTOMS for s in value):
            raise serializers.ValidationError(f'Use only: {", ".join(sorted(SYMPTOMS))}.')
        return sorted(set(value))

    def validate_date(self, value):
        user = self.context['request'].user
        same = CycleDay.objects.filter(user=user, date=value)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError('There is already an entry for this day.')
        return value


class PushSubscriptionSerializer(serializers.Serializer):
    """The parts of a browser's PushSubscription the server needs."""

    endpoint = serializers.URLField(max_length=1000)
    p256dh = serializers.CharField(max_length=200)
    auth = serializers.CharField(max_length=100)

    def validate_endpoint(self, value):
        # wger
        from wger.clinical.push import allowed_endpoint

        if not value.startswith('https://'):
            raise serializers.ValidationError('Must be https')
        if not allowed_endpoint(value):
            raise serializers.ValidationError('Not a known push service')
        return value
