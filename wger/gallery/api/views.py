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

# Django
from django.http import FileResponse

# Third Party
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser

# wger
from wger.gallery.api.serializers import ImageSerializer
from wger.gallery.models import Image
from wger.gym.acting import OwnUserWrites


logger = logging.getLogger(__name__)


class GalleryImageViewSet(viewsets.ModelViewSet):
    """
    API endpoint for gallery image
    """

    parser_classes = [MultiPartParser]
    # A trainer acting as the user sees the photos but never changes them
    permission_classes = [OwnUserWrites]
    serializer_class = ImageSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'id',
        'date',
        'pose',
        'description',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return Image.objects.none()

        return Image.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        """
        Set the owner
        """
        serializer.save(user=self.request.user)

    @action(detail=True, methods=['get'])
    def file(self, request, pk=None):
        """
        The picture itself, for its owner only (or a trainer acting as them)

        Progress photos are private: the app shows them from here, with the
        user's token, rather than from the public media address.
        """
        image = self.get_object()
        return FileResponse(image.image.open('rb'))
