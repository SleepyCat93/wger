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
from django.db import models as m
from django.utils.translation import gettext_lazy as _


class TrainerClient(m.Model):
    """
    A client a trainer looks after

    Trainers see every member of their gym in the web interface. This narrows
    it down for the API: a trainer can only act on behalf of the clients
    assigned here (see wger.gym.acting). Gym managers assign them.
    """

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=['trainer', 'client'], name='gym_trainerclient_unique'),
        ]
        ordering = ['client__username']

    trainer = m.ForeignKey(
        User,
        verbose_name=_('Trainer'),
        on_delete=m.CASCADE,
        related_name='trainer_clients',
    )

    client = m.ForeignKey(
        User,
        verbose_name=_('Client'),
        on_delete=m.CASCADE,
        related_name='client_trainers',
    )

    created = m.DateTimeField(auto_now_add=True)

    added_by_trainer = m.BooleanField(
        verbose_name=_('Account created by the trainer'),
        default=False,
        help_text=_('Counts towards the clients a trainer may create (TRAINER_CLIENT_LIMIT).'),
    )

    def __str__(self):
        return f'{self.trainer} → {self.client}'

    def get_owner_object(self):
        """
        Managed by gym managers, not owned by a user
        """
        return None
