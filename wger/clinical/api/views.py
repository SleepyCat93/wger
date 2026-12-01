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

# Third Party
from rest_framework import (
    generics,
    permissions,
)
from rest_framework.permissions import IsAuthenticated

# wger
from wger.clinical.api.serializers import (
    CycleDaySerializer,
    CycleSettingsSerializer,
    DailyCheckSerializer,
    LabResultSerializer,
    MedicationLogSerializer,
    MedicationSerializer,
)
from wger.clinical.models import (
    CycleDay,
    CycleSettings,
    DailyCheck,
    LabResult,
    Medication,
    MedicationLog,
)
from wger.utils.viewsets import WgerOwnerObjectModelViewSet


class MedicationViewSet(WgerOwnerObjectModelViewSet):
    """
    The user's medicines and supplements (GLP-1 included), with dose and schedule
    """

    permission_classes = [IsAuthenticated]
    serializer_class = MedicationSerializer
    is_private = True
    filterset_fields = ('kind', 'active')
    ordering_fields = ('name', 'created')

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Medication.objects.none()
        return Medication.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @staticmethod
    def get_owner_objects():
        return [(User, 'user')]


class MedicationLogViewSet(WgerOwnerObjectModelViewSet):
    """
    Doses taken or skipped. ?medication= and ?datetime__date__gte= / __lte= filter
    """

    permission_classes = [IsAuthenticated]
    serializer_class = MedicationLogSerializer
    is_private = True
    filterset_fields = {
        'medication': ['exact'],
        'taken': ['exact'],
        'datetime': ['date', 'date__gte', 'date__lte'],
    }
    ordering_fields = ('datetime',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return MedicationLog.objects.none()
        return MedicationLog.objects.filter(medication__user=self.request.user).select_related(
            'medication'
        )

    @staticmethod
    def get_owner_objects():
        return [(Medication, 'medication')]


class LabResultViewSet(WgerOwnerObjectModelViewSet):
    """
    Lab test values. ?test=, ?name= and ?date__gte= / __lte= filter
    """

    permission_classes = [IsAuthenticated]
    serializer_class = LabResultSerializer
    is_private = True
    filterset_fields = {
        'test': ['exact'],
        'name': ['exact'],
        'date': ['exact', 'gte', 'lte'],
    }
    ordering_fields = ('date', 'name')

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return LabResult.objects.none()
        return LabResult.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @staticmethod
    def get_owner_objects():
        return [(User, 'user')]


class DailyCheckViewSet(WgerOwnerObjectModelViewSet):
    """
    Daily sleep, mood, stress and water. ?date= and ?date__gte= / __lte= filter
    """

    permission_classes = [IsAuthenticated]
    serializer_class = DailyCheckSerializer
    is_private = True
    filterset_fields = {'date': ['exact', 'gte', 'lte']}
    ordering_fields = ('date',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return DailyCheck.objects.none()
        return DailyCheck.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @staticmethod
    def get_owner_objects():
        return [(User, 'user')]


class OwnUserWrites(permissions.BasePermission):
    """
    The user reads and writes; a trainer acting as them (X-Act-As-User) only reads
    """

    message = 'Only the user can change this'

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        return getattr(request, 'acting_trainer', None) is None


class CycleSettingsView(generics.RetrieveUpdateAPIView):
    """
    Whether the user tracks their cycle, and its usual lengths

    One row per user at this address (no id); reading returns the defaults
    without saving. A trainer acting as the user can read it, never change it.
    """

    serializer_class = CycleSettingsSerializer
    permission_classes = (OwnUserWrites,)

    def get_object(self):
        user = self.request.user
        if self.request.method in permissions.SAFE_METHODS:
            return CycleSettings.objects.filter(user=user).first() or CycleSettings(user=user)
        settings, _ = CycleSettings.objects.get_or_create(user=user)
        return settings


class CycleDayViewSet(WgerOwnerObjectModelViewSet):
    """
    Days of the menstrual cycle. ?date__gte= / __lte= filter. Read-only for an acting trainer.
    """

    permission_classes = [OwnUserWrites]
    serializer_class = CycleDaySerializer
    is_private = True
    filterset_fields = {'date': ['exact', 'gte', 'lte']}
    ordering_fields = ('date',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return CycleDay.objects.none()
        return CycleDay.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @staticmethod
    def get_owner_objects():
        return [(User, 'user')]
