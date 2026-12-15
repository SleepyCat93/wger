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
from django.conf import settings
from django.contrib.auth.models import User

# Third Party
from drf_spectacular.utils import extend_schema
from rest_framework import (
    generics,
    permissions,
)
from rest_framework.response import Response
from rest_framework.views import APIView

# wger
from wger.clinical.api.serializers import (
    CycleDaySerializer,
    CycleSettingsSerializer,
    DailyCheckSerializer,
    LabResultSerializer,
    MedicationLogSerializer,
    MedicationSerializer,
    PushSubscriptionSerializer,
)
from wger.clinical.models import (
    CycleDay,
    CycleSettings,
    DailyCheck,
    LabResult,
    Medication,
    MedicationLog,
    PushSubscription,
)
from wger.gym.acting import OwnUserWrites
from wger.utils.viewsets import WgerOwnerObjectModelViewSet


class MedicationViewSet(WgerOwnerObjectModelViewSet):
    """
    The user's medicines and supplements (GLP-1 included), with dose and schedule
    """

    permission_classes = [OwnUserWrites]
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

    permission_classes = [OwnUserWrites]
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

    permission_classes = [OwnUserWrites]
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

    permission_classes = [OwnUserWrites]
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


@extend_schema(exclude=True)
class RestTimerView(APIView):
    """
    POST {seconds}: send this user's devices one Web Push when the rest between
    sets is over (answers {scheduled: false} when push is off or the user has
    no subscription). A new POST replaces the previous one; DELETE cancels it.
    Refused while a trainer acts as a client: the client's phone must not buzz.
    """

    permission_classes = (permissions.IsAuthenticated,)

    def post(self, request):
        # wger
        from wger.clinical.push import (
            REST_MAX_SECONDS,
            schedule_rest_over,
        )
        from wger.gym.acting import deny_acting

        deny_acting(request)
        try:
            seconds = int(request.data.get('seconds'))
        except (TypeError, ValueError):
            return Response({'seconds': ['A whole number of seconds']}, status=400)
        if not 1 <= seconds <= REST_MAX_SECONDS:
            return Response({'seconds': [f'Between 1 and {REST_MAX_SECONDS}']}, status=400)
        return Response({'scheduled': schedule_rest_over(request.user, seconds)})

    def delete(self, request):
        # wger
        from wger.clinical.push import cancel_rest_over
        from wger.gym.acting import deny_acting

        deny_acting(request)
        cancel_rest_over(request.user)
        return Response(status=204)


@extend_schema(exclude=True)
class PushSubscriptionView(APIView):
    """
    Register (POST) or remove (DELETE) this device for medication reminders
    by Web Push. Always the signed-in user's own: refused while a trainer acts
    as a client. GET returns the server's public VAPID key (404 when push is off).
    """

    permission_classes = (permissions.IsAuthenticated,)

    def _acting(self, request):
        # wger
        from wger.gym.acting import ACT_AS_HEADER

        return bool(request.META.get(ACT_AS_HEADER))

    def get(self, request):
        # wger
        from wger.clinical.push import configured

        if not configured():
            return Response(status=404)
        return Response({'public_key': settings.WGER_SETTINGS['VAPID_PUBLIC_KEY']})

    def post(self, request):
        if self._acting(request):
            return Response(status=403)
        serializer = PushSubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sub, _ = PushSubscription.objects.update_or_create(
            endpoint=data['endpoint'],
            defaults={'user': request.user, 'p256dh': data['p256dh'], 'auth': data['auth']},
        )
        limit = int(settings.WGER_SETTINGS.get('PUSH_MAX_SUBSCRIPTIONS') or 10)
        # A handful of devices per person: the oldest others make room, never
        # the one just registered (an endpoint moved from another account keeps its old id)
        others = PushSubscription.objects.filter(user=request.user).exclude(pk=sub.pk)
        extra = others.order_by('-id')[max(limit - 1, 0) :]
        PushSubscription.objects.filter(pk__in=[s.pk for s in extra]).delete()
        return Response(status=201)

    def delete(self, request):
        if self._acting(request):
            return Response(status=403)
        endpoint = request.data.get('endpoint') if isinstance(request.data, dict) else None
        qs = PushSubscription.objects.filter(user=request.user)
        if endpoint:
            qs = qs.filter(endpoint=endpoint)
        qs.delete()
        return Response(status=204)
