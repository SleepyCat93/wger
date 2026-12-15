# -*- coding: utf-8 -*-

# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Workout Manager.  If not, see <http://www.gnu.org/licenses/>.


"""
Medication reminders by Web Push, for the web version (iPhone Home Screen app,
computers). The Android app keeps its own local notifications.

Every minute, users with a subscription and a dose due at this minute in
their own time zone get one notification with generic text: the medicine's
name and dose never leave the server (they pass through Apple's, Google's or
Mozilla's push services). Doses logged shortly before (taken early, or skipped) are left out.
"""

# Standard Library
import datetime
import json
import logging

# Django
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

# wger
from wger.clinical.models import (
    Medication,
    PushSubscription,
)


logger = logging.getLogger(__name__)

TITLE = 'CatTrainer'
BODY = 'Tienes una toma pendiente. Ábrela para verla.'
URL = '/medicacion'


# The browsers' push services, when the settings name none
DEFAULT_PUSH_HOSTS = (
    'fcm.googleapis.com',
    'android.googleapis.com',
    'updates.push.services.mozilla.com',
    'web.push.apple.com',
    '.notify.windows.com',
)


def allowed_endpoint(endpoint: str) -> bool:
    """
    The subscription points at a browser's push service (HTTPS, default port).

    The server POSTs to every stored endpoint, so any other address would let
    a signed-in user make it send requests to hosts of their choice (SSRF),
    the tailnet's own services included. A host listed with a leading dot
    matches its subdomains.
    """
    # Standard Library
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or '').lower()
    if parts.scheme != 'https' or not host or parts.username or parts.password:
        return False
    if port not in (None, 443):
        return False
    # A settings file without the list keeps the browsers' services, so no
    # subscription is dropped for a missing setting
    hosts = settings.WGER_SETTINGS.get('PUSH_ALLOWED_HOSTS') or DEFAULT_PUSH_HOSTS
    for allowed in hosts:
        allowed = allowed.strip().lower()
        if not allowed:
            continue
        if allowed.startswith('.') and host.endswith(allowed):
            return True
        if host == allowed:
            return True
    return False


def configured() -> bool:
    return bool(settings.WGER_SETTINGS.get('VAPID_PRIVATE_KEY')) and bool(
        settings.WGER_SETTINGS.get('VAPID_PUBLIC_KEY')
    )


def _zone(user):
    try:
        return user.userprofile.zone_info
    except Exception:
        return timezone.get_default_timezone()


def is_due(med: Medication, local: datetime.datetime) -> bool:
    """A dose of this medicine is scheduled at this local minute."""
    day = local.date()
    if not med.active or (med.start and day < med.start) or (med.end and day > med.end):
        return False
    if med.weekdays and day.weekday() not in med.weekdays:
        return False
    return local.strftime('%H:%M') in (med.times or [])


def _already_logged(med: Medication, local: datetime.datetime) -> bool:
    """The dose was logged (taken or skipped) in the 2 hours before its time."""
    return med.logs.filter(
        datetime__gte=local - datetime.timedelta(hours=2), datetime__lte=local
    ).exists()


def users_due(now: datetime.datetime | None = None):
    """Users with a subscription and at least one dose due now (once per minute)."""
    now = now or timezone.now()
    user_ids = PushSubscription.objects.values_list('user_id', flat=True).distinct()
    meds = (
        Medication.objects.filter(user_id__in=user_ids, active=True)
        .exclude(times=[])
        .select_related('user__userprofile')
    )
    due = {}
    for med in meds:
        local = now.astimezone(_zone(med.user)).replace(second=0, microsecond=0)
        if is_due(med, local) and not _already_logged(med, local):
            key = f'push-sent:{med.user_id}:{local:%Y-%m-%dT%H:%M}'
            if cache.add(key, 1, timeout=180):
                due[med.user_id] = med.user
    return list(due.values())


def send_to_user(user, payload: dict | None = None, ttl: int = 3600) -> int:
    """Send the generic reminder (or this payload) to every subscription of the user."""
    # Third Party
    from pywebpush import (
        WebPushException,
        webpush,
    )

    sent = 0
    data = json.dumps(payload or {'title': TITLE, 'body': BODY, 'url': URL})
    claims = {'sub': settings.WGER_SETTINGS.get('VAPID_SUBJECT') or 'mailto:admin@example.com'}
    for sub in PushSubscription.objects.filter(user=user):
        if not allowed_endpoint(sub.endpoint):
            # Stored before the list of push services, or the list changed
            logger.warning('Web Push endpoint not allowed for user %s, removed', user.pk)
            sub.delete()
            continue
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth},
                },
                data=data,
                vapid_private_key=settings.WGER_SETTINGS['VAPID_PRIVATE_KEY'],
                vapid_claims=dict(claims),
                ttl=ttl,
                timeout=10,
            )
            sent += 1
        except WebPushException as e:
            status = getattr(e.response, 'status_code', None)
            if status in (404, 410):
                sub.delete()
            else:
                logger.warning('Web Push failed (%s) for user %s', status, user.pk)
    return sent


def send_due_reminders(now: datetime.datetime | None = None) -> int:
    if not configured():
        return 0
    return sum(send_to_user(u) for u in users_due(now))


# ---- End of the rest between sets ---------------------------------------------
#
# During a guided workout in the browser the page asks for one push when the
# rest is over, so the phone buzzes with the screen locked (a page cannot run
# its own timer then). Only the newest request of each user counts: a new one
# or DELETE replaces the token the pending task carries, and that task then
# sends nothing. The text is generic as well.

REST_TITLE = 'Descanso terminado'
REST_BODY = 'Toca la siguiente serie.'
REST_URL = '/ejercicios/entreno'
REST_MAX_SECONDS = 30 * 60


def rest_key(user_id: int) -> str:
    return f'rest-timer:{user_id}'


def schedule_rest_over(user, seconds: int) -> bool:
    """Queue the push for the end of this rest; False when it cannot be sent."""
    # Standard Library
    import uuid

    if not configured() or not settings.WGER_SETTINGS.get('USE_CELERY'):
        return False
    if not PushSubscription.objects.filter(user=user).exists():
        return False
    # wger
    from wger.clinical.tasks import send_rest_over_push_task

    token = uuid.uuid4().hex
    cache.set(rest_key(user.pk), token, timeout=seconds + 300)
    send_rest_over_push_task.apply_async((user.pk, token), countdown=seconds)
    return True


def cancel_rest_over(user) -> None:
    cache.delete(rest_key(user.pk))


def send_rest_over(user_id: int, token: str) -> int:
    """The queued push, unless a newer request or a cancel replaced it."""
    if cache.get(rest_key(user_id)) != token:
        return 0
    cache.delete(rest_key(user_id))
    # Django
    from django.contrib.auth.models import User

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return 0
    payload = {'title': REST_TITLE, 'body': REST_BODY, 'url': REST_URL, 'kind': 'rest'}
    # Late is useless: drop it if the phone cannot get it within a minute
    return send_to_user(user, payload, ttl=60)
