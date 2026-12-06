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
from rest_framework import serializers

# wger
from wger.gym.acting import is_privileged
from wger.gym.helpers import is_same_gym
from wger.gym.models import (
    ClientConsent,
    ClientGoal,
    ProcessorAgreement,
    TrainerClient,
)
from wger.gym.models.processor_agreement import required_agreement_version


class TrainerClientSerializer(serializers.ModelSerializer):
    """
    A trainer's client, with the client's names for display
    """

    client_username = serializers.CharField(source='client.username', read_only=True)
    client_first_name = serializers.CharField(source='client.first_name', read_only=True)
    client_last_name = serializers.CharField(source='client.last_name', read_only=True)
    trainer_username = serializers.CharField(source='trainer.username', read_only=True)
    client_consented = serializers.SerializerMethodField()

    class Meta:
        model = TrainerClient
        fields = (
            'id',
            'trainer',
            'trainer_username',
            'client',
            'client_username',
            'client_first_name',
            'client_last_name',
            'client_consented',
            'created',
            'added_by_trainer',
        )
        read_only_fields = ('created', 'added_by_trainer')

    def get_client_consented(self, obj: TrainerClient) -> bool:
        """Whether the client accepted the current privacy terms (a trainer can act for them)"""
        return ClientConsent.has_current(obj.client)

    def validate(self, data):
        trainer: User = data['trainer']
        client: User = data['client']
        manager: User = self.context['request'].user

        if not trainer.has_perm('gym.gym_trainer'):
            raise serializers.ValidationError({'trainer': 'This user is not a trainer.'})
        if trainer.pk == client.pk or is_privileged(client):
            raise serializers.ValidationError({'client': 'Trainers and managers cannot be clients'})
        if not is_same_gym(trainer, client):
            raise serializers.ValidationError({'client': "The client is not in the trainer's gym."})
        if not manager.has_perm('gym.manage_gyms') and not is_same_gym(manager, trainer):
            raise serializers.ValidationError({'trainer': 'You can only manage your own gym.'})
        if TrainerClient.objects.filter(trainer=trainer, client=client).exists():
            raise serializers.ValidationError({'client': 'This client is already assigned.'})
        return data


class ClientGoalSerializer(serializers.ModelSerializer):
    """
    Activity goals of the logged-in user (or of the client a trainer acts as)
    """

    class Meta:
        model = ClientGoal
        fields = ('steps_per_day', 'cardio_minutes_week', 'water_ml_day', 'use_macros', 'updated')
        read_only_fields = ('updated',)


class GymMemberSerializer(serializers.ModelSerializer):
    """
    A user of the manager's gym, with what the assignment screen needs
    """

    is_trainer = serializers.SerializerMethodField()
    can_be_client = serializers.SerializerMethodField()
    processor_agreement = serializers.SerializerMethodField()
    gym = serializers.IntegerField(source='userprofile.gym_id', read_only=True)

    class Meta:
        model = User
        fields = (
            'id',
            'username',
            'first_name',
            'last_name',
            'gym',
            'is_active',
            'is_trainer',
            'can_be_client',
            'processor_agreement',
        )

    def get_is_trainer(self, user: User) -> bool:
        return user.has_perm('gym.gym_trainer')

    def get_processor_agreement(self, user: User) -> dict | None:
        """
        For a trainer, the agreement version the server asks for and when they
        accepted it (None: not yet); None when no agreement is asked of them
        """
        version = required_agreement_version()
        if version is None or not user.has_perm('gym.gym_trainer'):
            return None
        row = ProcessorAgreement.objects.filter(user=user, version=version).first()
        return {'version': version, 'accepted': row.accepted.isoformat() if row else None}

    def get_can_be_client(self, user: User) -> bool:
        return user.is_active and not is_privileged(user)


class GymMemberCreateSerializer(serializers.Serializer):
    """
    A new account in the manager's gym; the server makes the password
    """

    username = serializers.RegexField(r'^[\w.@+-]+$', max_length=150)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    email = serializers.EmailField(required=False, allow_blank=True, default='')
    role = serializers.ChoiceField(choices=('member', 'trainer'), default='member')
    gym = serializers.IntegerField(required=False, allow_null=True, default=None)
    trainer = serializers.IntegerField(required=False, allow_null=True, default=None)

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('This username is already taken.')
        return value

    def validate_email(self, value):
        if value and User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('This email is already in use.')
        return value


class TrainerClientCreateSerializer(GymMemberCreateSerializer):
    """
    A new client account a trainer creates: always a member of the trainer's
    gym, assigned to that trainer
    """

    role = None
    gym = None
    trainer = None


class TrainerClientQuotaSerializer(serializers.Serializer):
    """
    How many client accounts the trainer may still create
    """

    limit = serializers.IntegerField(read_only=True)
    created = serializers.IntegerField(read_only=True)
    left = serializers.IntegerField(read_only=True)


class ConsentSerializer(serializers.Serializer):
    """
    The privacy terms version the server asks for and the one the user accepted
    """

    required_version = serializers.CharField(read_only=True, allow_null=True)
    accepted_version = serializers.CharField(read_only=True, allow_null=True)
    accepted = serializers.DateTimeField(read_only=True, allow_null=True)
    version = serializers.CharField(write_only=True, max_length=20)


class ProcessorAgreementSerializer(serializers.Serializer):
    """
    The data processing agreement version the server asks a trainer for and
    the one they accepted
    """

    required_version = serializers.CharField(read_only=True, allow_null=True)
    accepted_version = serializers.CharField(read_only=True, allow_null=True)
    accepted = serializers.DateTimeField(read_only=True, allow_null=True)
    version = serializers.CharField(write_only=True, max_length=20)


class MyTrainerSerializer(serializers.ModelSerializer):
    """
    A trainer of the logged-in client: the controller of their data (GDPR art. 13)
    """

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email')


class AccountDeleteSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)
