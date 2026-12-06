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

"""
Lets a trainer use the API on behalf of one of their clients

The request carries the trainer's own token plus an X-Act-As-User header with
the client's user id. When the trainer may act for that client, DRF sees the
client as request.user, so every endpoint (routines, diary, plans...) works
unchanged and the client's data stays owned by the client. The trainer is kept
in request.acting_trainer.

This is the API counterpart of the web interface's trainer login, restricted
to the clients assigned to the trainer (TrainerClient).
"""

# Django
from django.contrib.auth.models import User

# Third Party
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import (
    SAFE_METHODS,
    BasePermission,
)

# wger
from wger.gym.helpers import (
    holds_permissions_beyond,
    is_same_gym,
)
from wger.gym.models import (
    ClientConsent,
    ProcessorAgreement,
    TrainerClient,
)


ACT_AS_HEADER = 'HTTP_X_ACT_AS_USER'
"""request.META key of the X-Act-As-User header"""

READ_ONLY_PATHS = (
    '/api/v2/userprofile/',
    '/api/v2/weightentry/',
)
"""What a trainer may look at but not change for a client: account and body weight"""

GYM_ROLES = ('gym.gym_trainer', 'gym.manage_gym', 'gym.manage_gyms')


def is_privileged(user: User) -> bool:
    return any(user.has_perm(p) for p in GYM_ROLES)


def can_act_for(trainer: User, client: User) -> bool:
    """
    Whether the trainer may use the API as the client

    Same rules as the web trainer login (a trainer, the same gym, the client
    holds no gym role and no permission the trainer lacks) plus an assignment.
    """
    if trainer.pk == client.pk or not client.is_active:
        return False
    if not trainer.has_perm('gym.gym_trainer'):
        return False
    if not TrainerClient.objects.filter(trainer=trainer, client=client).exists():
        return False
    if not is_same_gym(trainer, client):
        return False
    if is_privileged(client) or holds_permissions_beyond(client, trainer):
        return False
    return True


def apply_act_as(request, result):
    """
    Swap the authenticated user for the client named in X-Act-As-User

    Takes and returns the (user, auth) pair of an authentication class.
    Raises PermissionDenied (403) when the header is present but not allowed,
    so a client is never silently replaced by the trainer or the other way round.
    """
    if result is None:
        return None

    raw = request.META.get(ACT_AS_HEADER)
    if not raw:
        return result

    trainer, auth = result
    try:
        client = User.objects.get(pk=int(raw))
    except (ValueError, User.DoesNotExist):
        raise PermissionDenied('You cannot act for this user')

    if not can_act_for(trainer, client):
        raise PermissionDenied('You cannot act for this user')

    if not ProcessorAgreement.has_current(trainer):
        raise PermissionDenied('Accept the data processing agreement first')

    if not ClientConsent.has_current(client):
        raise PermissionDenied('This client has not accepted the privacy terms yet')

    if request.method not in SAFE_METHODS and request.path.startswith(READ_ONLY_PATHS):
        raise PermissionDenied('Trainers cannot change this for their clients')

    request.acting_trainer = trainer
    return client, auth


def deny_acting(request) -> None:
    """Things only the account holder may do, never a trainer acting for them"""
    if getattr(request, 'acting_trainer', None) is not None:
        raise PermissionDenied('Only the account holder can do this')


def deny_body_weight_change(request, category) -> None:
    """
    Raise PermissionDenied when a trainer acting as a client writes body weight

    Body weight is stored as measurements of the client's body weight
    category, so blocking /api/v2/weightentry/ alone is not enough.
    """
    # Imported here, the gym app loads before the measurements app
    # wger
    from wger.measurements.models.category import MetricType

    if getattr(request, 'acting_trainer', None) is None or category is None:
        return
    if category.metric_type == MetricType.BODY_WEIGHT:
        raise PermissionDenied('Trainers cannot change this for their clients')


class OwnUserWrites(BasePermission):
    """
    The user reads and writes; a trainer acting as them (X-Act-As-User) only reads

    For what the user records about themselves: medication, lab results,
    check-ins, cycle and progress photos.
    """

    message = 'Only the user can change this'

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return getattr(request, 'acting_trainer', None) is None
