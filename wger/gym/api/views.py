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
from django.contrib.auth.models import (
    Group,
    User,
)
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _

# Third Party
from drf_spectacular.utils import extend_schema
from rest_framework import (
    generics,
    mixins,
    permissions,
    status,
    viewsets,
)
from rest_framework.decorators import action
from rest_framework.exceptions import (
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

# wger
from wger.gym.acting import (
    deny_acting,
    is_privileged,
)
from wger.gym.api.serializers import (
    AccountDeleteSerializer,
    ClientGoalSerializer,
    ConsentSerializer,
    GymMemberCreateSerializer,
    GymMemberSerializer,
    MyTrainerSerializer,
    ProcessorAgreementSerializer,
    TrainerClientCreateSerializer,
    TrainerClientQuotaSerializer,
    TrainerClientSerializer,
)
from wger.gym.helpers import (
    may_change_activation,
    outranks,
)
from wger.gym.models import (
    ClientConsent,
    ClientGoal,
    Gym,
    GymAdminConfig,
    GymUserConfig,
    ProcessorAgreement,
    TrainerClient,
)
from wger.gym.models.client_consent import required_consent_version
from wger.gym.models.processor_agreement import required_agreement_version
from wger.utils.helpers import password_generator


def create_account(
    *, gym, username, email, first_name, last_name, role='member', trainer=None, by_trainer=False
):
    """
    A new account in the gym with a random password; returns (user, password)

    A member can be assigned to a trainer at once. by_trainer marks the
    assignment as the trainer's own (it counts towards TRAINER_CLIENT_LIMIT).
    """
    password = password_generator()
    with transaction.atomic():
        user = User.objects.create_user(username, email, password)
        user.first_name = first_name
        user.last_name = last_name
        user.save()
        user.userprofile.gym = gym
        user.userprofile.save()
        if role == 'trainer':
            user.groups.add(Group.objects.get(name='gym_trainer'))
            config = GymAdminConfig(user=user, gym=gym)
        else:
            user.groups.add(Group.objects.get(name='gym_member'))
            config = GymUserConfig(user=user, gym=gym)
        config.save()
        if trainer is not None:
            TrainerClient.objects.create(trainer=trainer, client=user, added_by_trainer=by_trainer)
    return user, password


def trainer_client_limit() -> int:
    return int(settings.WGER_SETTINGS.get('TRAINER_CLIENT_LIMIT') or 0)


def trainer_clients_created(trainer) -> int:
    """Client accounts the trainer created that are still assigned to them"""
    return TrainerClient.objects.filter(trainer=trainer, added_by_trainer=True).count()


def is_manager(user) -> bool:
    return user.has_perm('gym.manage_gym') or user.has_perm('gym.manage_gyms')


class TrainerClientPermission(permissions.BasePermission):
    """
    Trainers read their own clients; gym managers assign and remove them
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        # Never through X-Act-As-User: a trainer acting as a client is the client
        if getattr(request, 'acting_trainer', None) is not None:
            return False
        if request.method in permissions.SAFE_METHODS:
            return is_manager(user) or user.has_perm('gym.gym_trainer')
        return is_manager(user)


class TrainerClientViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Clients assigned to trainers

    Trainers get their own clients. Gym managers get, assign and remove the
    clients of the trainers in their gym (general managers: in every gym).
    A trainer can act on behalf of these clients with the X-Act-As-User header.
    """

    serializer_class = TrainerClientSerializer
    permission_classes = (TrainerClientPermission,)
    filterset_fields = ('trainer', 'client')
    ordering_fields = ('client__username', 'created')

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return TrainerClient.objects.none()

        user = self.request.user
        qs = TrainerClient.objects.select_related('trainer', 'client')
        if user.has_perm('gym.manage_gyms'):
            return qs
        if user.has_perm('gym.manage_gym'):
            return qs.filter(
                Q(trainer__userprofile__gym=user.userprofile.gym) | Q(trainer=user)
            ).distinct()
        return qs.filter(trainer=user)


class ClientGoalPermission(permissions.BasePermission):
    """
    Everybody reads their own goals. Goals are the trainer's call: they are
    changed by a trainer acting as the client, or by trainers and gym staff
    for themselves, never by a plain client.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        if getattr(request, 'acting_trainer', None) is not None:
            return True
        return is_privileged(user)


@extend_schema(summary='Activity goals (steps, cardio) of the logged-in user')
class ClientGoalView(generics.RetrieveUpdateAPIView):
    """
    Steps and cardio goals, and whether the trainer uses macro goals

    One row per user at this address (no id). Reading a user without goals
    returns empty ones without saving; the row is created on the first change.
    With X-Act-As-User it is the client's row.
    """

    serializer_class = ClientGoalSerializer
    permission_classes = (ClientGoalPermission,)

    def get_object(self) -> ClientGoal:
        user = self.request.user
        if self.request.method in permissions.SAFE_METHODS:
            return ClientGoal.objects.filter(user=user).first() or ClientGoal(user=user)
        goal, _ = ClientGoal.objects.get_or_create(user=user)
        return goal


class GymMemberPermission(permissions.BasePermission):
    """
    Only gym managers, never through X-Act-As-User
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if getattr(request, 'acting_trainer', None) is not None:
            return False
        return is_manager(user)


class GymMemberViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Users a gym manager can assign: trainers and clients of their gym

    General managers (manage_gyms) get every gym. Used to assign clients to
    trainers (see trainer-client).

    POST {username, first_name, last_name, email, role: member|trainer,
    gym (general managers only), trainer (optional)} creates an account in
    the gym with a random password, returned once as "password".
    POST /{id}/reset-password/ gives it a new random password, and
    POST /{id}/active/ {is_active} switches it off or on. Never one's own
    account, and only accounts the manager outranks.
    """

    serializer_class = GymMemberSerializer
    permission_classes = (GymMemberPermission,)
    filterset_fields = ('is_active',)
    ordering_fields = ('username', 'first_name', 'last_name')

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return User.objects.none()

        user = self.request.user
        qs = User.objects.select_related('userprofile').order_by('username')
        if user.has_perm('gym.manage_gyms'):
            return qs.filter(userprofile__gym__isnull=False)
        return qs.filter(userprofile__gym=user.userprofile.gym)

    @extend_schema(request=GymMemberCreateSerializer)
    def create(self, request):
        data = GymMemberCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        manager = request.user

        if manager.has_perm('gym.manage_gyms') and v['gym']:
            gym = Gym.objects.filter(pk=v['gym']).first()
        else:
            gym = manager.userprofile.gym
        if gym is None:
            raise ValidationError({'gym': ['No gym to add the account to.']})

        trainer = None
        if v['trainer'] is not None:
            trainer = User.objects.filter(pk=v['trainer'], userprofile__gym=gym).first()
            if trainer is None or not trainer.has_perm('gym.gym_trainer') or v['role'] != 'member':
                raise ValidationError({'trainer': ['Not a trainer of this gym.']})

        user, password = create_account(
            gym=gym,
            username=v['username'],
            email=v['email'],
            first_name=v['first_name'],
            last_name=v['last_name'],
            role=v['role'],
            trainer=trainer,
        )

        body = dict(GymMemberSerializer(user).data, password=password)
        return Response(body, status=status.HTTP_201_CREATED)

    def _target(self, request):
        target = self.get_object()
        if target == request.user or not outranks(request.user, target):
            raise PermissionDenied('You cannot change this account.')
        return target

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        target = self._target(request)
        password = password_generator()
        target.set_password(password)
        target.save(update_fields=['password'])
        return Response({'id': target.pk, 'password': password})

    @action(detail=True, methods=['post'])
    def active(self, request, pk=None):
        target = self.get_object()
        if target == request.user or not may_change_activation(request.user, target):
            raise PermissionDenied('You cannot change this account.')
        value = request.data.get('is_active')
        if not isinstance(value, bool):
            raise ValidationError({'is_active': ['true or false']})
        target.is_active = value
        target.save(update_fields=['is_active'])
        return Response(GymMemberSerializer(target).data)


class TrainerNewClientPermission(permissions.BasePermission):
    """
    Trainers with a gym, never through X-Act-As-User
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if getattr(request, 'acting_trainer', None) is not None:
            return False
        return user.has_perm('gym.gym_trainer')


@extend_schema(summary='Client accounts created by the trainer')
class TrainerNewClientView(APIView):
    """
    A trainer creates client accounts in their own gym, assigned to them

    GET gives {limit, created, left}: the trainer may create up to
    TRAINER_CLIENT_LIMIT clients (10 by default). Only accounts the trainer
    created count, while they stay assigned to them; clients a manager assigns
    do not. POST {username, first_name, last_name, email} creates the account
    with a random password, returned once as "password". The trainer must have
    accepted the data processing agreement, as for acting on a client.
    """

    permission_classes = (TrainerNewClientPermission,)
    serializer_class = TrainerClientCreateSerializer

    def quota(self, trainer) -> dict:
        limit = trainer_client_limit()
        created = trainer_clients_created(trainer)
        return {'limit': limit, 'created': created, 'left': max(0, limit - created)}

    @extend_schema(responses=TrainerClientQuotaSerializer)
    def get(self, request):
        return Response(TrainerClientQuotaSerializer(self.quota(request.user)).data)

    def post(self, request):
        trainer = request.user
        if not ProcessorAgreement.has_current(trainer):
            raise PermissionDenied('Accept the data processing agreement first')
        gym = trainer.userprofile.gym
        if gym is None:
            raise ValidationError({'gym': ['You are not in a gym.']})

        data = TrainerClientCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data

        # Lock the trainer's rows so two quick taps cannot both pass the limit
        with transaction.atomic():
            list(TrainerClient.objects.select_for_update().filter(trainer=trainer))
            if trainer_clients_created(trainer) >= trainer_client_limit():
                raise ValidationError(
                    {'limit': [f'You can create up to {trainer_client_limit()} clients.']}
                )
            user, password = create_account(
                gym=gym,
                username=v['username'],
                email=v['email'],
                first_name=v['first_name'],
                last_name=v['last_name'],
                trainer=trainer,
                by_trainer=True,
            )
        body = dict(GymMemberSerializer(user).data, password=password)
        body['quota'] = self.quota(trainer)
        return Response(body, status=status.HTTP_201_CREATED)


@extend_schema(summary='Consent to the processing of health data')
class ConsentView(APIView):
    """
    GET: the privacy terms version the server requires (null: none) and the
    last one the user accepted. POST {version}: accept the required version.

    Only the account holder, never through X-Act-As-User.
    """

    permission_classes = (permissions.IsAuthenticated,)
    serializer_class = ConsentSerializer

    def state(self, user):
        last = ClientConsent.objects.filter(user=user).first()
        return {
            'required_version': required_consent_version(),
            'accepted_version': last.version if last else None,
            'accepted': last.accepted if last else None,
        }

    def get(self, request):
        deny_acting(request)
        return Response(ConsentSerializer(self.state(request.user)).data)

    def post(self, request):
        deny_acting(request)
        data = ConsentSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = data.validated_data['version']
        required = required_consent_version()
        if required is not None and version != required:
            raise ValidationError({'version': 'This is not the current version of the terms.'})
        ClientConsent.objects.create(user=request.user, version=version)
        body = ConsentSerializer(self.state(request.user)).data
        return Response(body, status=status.HTTP_201_CREATED)


@extend_schema(summary='Data processing agreement between a trainer and the holder')
class ProcessorAgreementView(APIView):
    """
    GET: the agreement version the server asks of this user (null: none, or not
    a trainer) and the last one they accepted. POST {version}: a trainer
    accepts the required version.

    Only the account holder, never through X-Act-As-User.
    """

    permission_classes = (permissions.IsAuthenticated,)
    serializer_class = ProcessorAgreementSerializer

    def state(self, user):
        last = ProcessorAgreement.objects.filter(user=user).first()
        is_trainer = user.has_perm('gym.gym_trainer')
        return {
            'required_version': required_agreement_version() if is_trainer else None,
            'accepted_version': last.version if last else None,
            'accepted': last.accepted if last else None,
        }

    def get(self, request):
        deny_acting(request)
        return Response(ProcessorAgreementSerializer(self.state(request.user)).data)

    def post(self, request):
        deny_acting(request)
        if not request.user.has_perm('gym.gym_trainer'):
            raise PermissionDenied('Only trainers sign this agreement')
        data = ProcessorAgreementSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = data.validated_data['version']
        if version != required_agreement_version():
            raise ValidationError({'version': 'This is not the current version of the agreement.'})
        ProcessorAgreement.objects.create(user=request.user, version=version)
        body = ProcessorAgreementSerializer(self.state(request.user)).data
        return Response(body, status=status.HTTP_201_CREATED)


@extend_schema(summary="The logged-in user's trainers, who control their data")
class MyTrainersView(generics.ListAPIView):
    """
    The trainers assigned to the logged-in user, with their contact details

    Each trainer is the controller of the client's data, so the client must
    know who they are and how to reach them (GDPR art. 13).
    """

    permission_classes = (permissions.IsAuthenticated,)
    serializer_class = MyTrainerSerializer
    pagination_class = None

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return User.objects.none()
        ids = TrainerClient.objects.filter(client=self.request.user).values('trainer')
        return User.objects.filter(pk__in=ids, is_active=True).order_by('username')


@extend_schema(summary='Where to get the source code of this server')
class SourceView(APIView):
    """
    The repository of this server and the commit it runs (AGPL section 13)

    Public: anyone who talks to the server may ask for its source code.
    """

    permission_classes = (permissions.AllowAny,)
    authentication_classes = ()

    def get(self, request):
        url = settings.WGER_SETTINGS.get('SOURCE_URL') or 'https://github.com/SleepyCat93/wger'
        commit = settings.WGER_SETTINGS.get('SOURCE_COMMIT') or None
        return Response(
            {
                'url': url,
                'commit': commit,
                'code_url': f'{url}/tree/{commit}' if commit else url,
                'license': 'AGPL-3.0-or-later',
            }
        )


@extend_schema(summary='Delete the own account and all its data')
class AccountDeleteView(APIView):
    """
    POST {password}: delete the logged-in user and everything they own

    The API counterpart of the web's account deletion, for the right to
    erasure. Only the account holder, never through X-Act-As-User.
    """

    permission_classes = (permissions.IsAuthenticated,)
    serializer_class = AccountDeleteSerializer
    # The password is checked here: no guessing it with a stolen token
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'account_delete'

    def post(self, request):
        deny_acting(request)
        data = AccountDeleteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if not request.user.check_password(data.validated_data['password']):
            raise ValidationError({'password': _('Wrong password')})
        request.user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
