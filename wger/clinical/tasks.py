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

# Standard Library
import logging

# Third Party
from celery.schedules import crontab

# wger
from wger.celery_configuration import app


logger = logging.getLogger(__name__)


@app.task
def send_medication_push_task():
    """Web Push reminders for the doses due this minute (see wger.clinical.push)."""
    # wger
    from wger.clinical.push import send_due_reminders

    sent = send_due_reminders()
    if sent:
        logger.info(f'Sent {sent} medication push reminders')


@app.task
def send_rest_over_push_task(user_id: int, token: str):
    """The end of a rest between sets (see wger.clinical.push.schedule_rest_over)."""
    # wger
    from wger.clinical.push import send_rest_over

    send_rest_over(user_id, token)


@app.on_after_finalize.connect
def setup_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        crontab(minute='*'),
        send_medication_push_task.s(),
        name='Medication Web Push reminders',
    )
