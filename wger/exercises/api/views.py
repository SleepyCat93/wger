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
from uuid import UUID

# Django
from django.conf import settings
from django.core.cache import cache
from django.db.models import (
    OuterRef,
    Prefetch,
    Subquery,
)
from django.db.models.functions import (
    Coalesce,
    Lower,
)
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page

# Third Party
from actstream import action as actstream_action
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from easy_thumbnails.alias import aliases
from easy_thumbnails.files import get_thumbnailer
from rest_framework import (
    mixins,
    status,
    viewsets,
)
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import CreateAPIView
from rest_framework.parsers import (
    FormParser,
    JSONParser,
    MultiPartParser,
)
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.viewsets import ModelViewSet

# wger
from wger.exercises.api.filtersets import (
    ExerciseFilterSet,
    ExerciseListFilterSet,
    RelevanceOrderingFilter,
)
from wger.exercises.api.permissions import (
    CanContributeExercises,
    CanCreateExercises,
)
from wger.exercises.api.serializers import (
    DeletionLogSerializer,
    EquipmentSerializer,
    ExerciseAliasSerializer,
    ExerciseCategorySerializer,
    ExerciseCommentSerializer,
    ExerciseImageSerializer,
    ExerciseInfoSerializer,
    ExerciseSerializer,
    ExerciseSubmissionSerializer,
    ExerciseTranslationSerializer,
    ExerciseVideoSerializer,
    MuscleSerializer,
    NewOwnExerciseSerializer,
    UserExerciseSerializer,
)
from wger.exercises.api.throttling import CreateScopedRateThrottle
from wger.exercises.models import (
    Alias,
    DeletionLog,
    Equipment,
    Exercise,
    ExerciseCategory,
    ExerciseComment,
    ExerciseImage,
    ExerciseVideo,
    Muscle,
    Translation,
    UserExercise,
)
from wger.exercises.user_exercise_sharing import (
    all_trainers,
    already_have,
    create_own_exercise,
    share_exercise,
    share_with_clients,
    share_with_trainers,
    shared_with,
    shared_with_trainers,
)
from wger.exercises.views.helper import StreamVerbs
from wger.exercises.visibility import (
    public_exercises,
    sees_every_exercise,
    visible_exercises,
)
from wger.gym.helpers import is_any_gym_admin
from wger.utils.api_schema import ImageThumbnailsSerializer
from wger.utils.cache import CacheKeyMapper
from wger.utils.url import make_absolute_url


class ExerciseViewSet(ModelViewSet):
    """
    API endpoint for exercise objects.

    Creating an exercise here requires the add_exercise permission, regular
    users submit new exercises via /api/v2/exercise-submission/.

    For a read-only endpoint with all the information of an exercise, see /api/v2/exerciseinfo/
    """

    queryset = Exercise.with_translations.all()
    serializer_class = ExerciseSerializer
    permission_classes = (CanCreateExercises,)
    throttle_classes = (CreateScopedRateThrottle,)
    throttle_scope = 'exercise_create'
    ordering_fields = '__all__'
    ordering = ['id']
    filterset_class = ExerciseListFilterSet

    def get_queryset(self):
        return visible_exercises(super().get_queryset(), self.request.user)

    def perform_create(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_create(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.CREATED.value,
            action_object=serializer.instance,
        )

    def perform_update(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_update(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.UPDATED.value,
            action_object=serializer.instance,
        )

    def perform_destroy(self, instance: Exercise):
        """Manually delete the exercise and set the replacement, if any"""

        uuid = self.request.query_params.get('replaced_by', '')
        try:
            UUID(uuid, version=4)
        except ValueError:
            uuid = None

        # An exercise can't be replaced by itself, treat it as a plain deletion
        if uuid == str(instance.uuid):
            uuid = None

        transfer_media = 'transfer_media' in self.request.query_params
        transfer_translations = 'transfer_translations' in self.request.query_params

        replacement = Exercise.objects.filter(uuid=uuid).first() if uuid else None

        deleted_repr = str(instance)
        deleted_uuid = str(instance.uuid)

        instance.delete(
            replace_by=uuid,
            transfer_media=transfer_media,
            transfer_translations=transfer_translations,
        )

        if replacement:
            actstream_action.send(
                self.request.user,
                verb=StreamVerbs.MERGED.value,
                action_object=replacement,
                deleted_uuid=deleted_uuid,
                deleted_repr=deleted_repr,
                transfer_media=transfer_media,
                transfer_translations=transfer_translations,
            )
        else:
            actstream_action.send(
                self.request.user,
                verb=StreamVerbs.DELETED.value,
                deleted_uuid=deleted_uuid,
                deleted_repr=deleted_repr,
                model_type='exercise',
            )


class ExerciseTranslationViewSet(ModelViewSet):
    """
    API endpoint for editing or adding exercise translation objects.
    """

    queryset = Translation.objects.all()
    permission_classes = (CanContributeExercises,)
    throttle_classes = (CreateScopedRateThrottle,)
    throttle_scope = 'exercise_create'
    serializer_class = ExerciseTranslationSerializer

    def get_queryset(self):
        return visible_exercises(super().get_queryset(), self.request.user, 'exercise')

    ordering_fields = '__all__'
    ordering = ['name', 'id']
    filterset_fields = (
        'uuid',
        'created',
        'exercise',
        'description',
        'name',
        'language',
    )

    def perform_create(self, serializer):
        """
        Save entry to activity stream
        """

        super().perform_create(serializer)

        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.CREATED.value,
            action_object=serializer.instance,
        )

    def perform_update(self, serializer):
        """
        Save entry to activity stream
        """

        # Don't allow to change the base or the language over the API
        if serializer.validated_data.get('exercise'):
            del serializer.validated_data['exercise']

        if serializer.validated_data.get('language'):
            del serializer.validated_data['language']

        super().perform_update(serializer)

        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.UPDATED.value,
            action_object=serializer.instance,
        )


class ExerciseInfoViewset(viewsets.ReadOnlyModelViewSet):
    """
    Read-only info API endpoint for exercise objects, grouped by the exercise
    base. Returns nested data structures for more easy and faster parsing and
    is the recommended way to access the exercise data.
    """

    serializer_class = ExerciseInfoSerializer
    ordering_fields = '__all__'
    ordering = ['id']
    filterset_class = ExerciseFilterSet
    filter_backends = (DjangoFilterBackend, RelevanceOrderingFilter)

    def get_queryset(self):
        """
        Heavy queryset with select_related/prefetch_related to avoid n+1 queries.

        Used by retrieve() and the cache-miss path in list(); warm list() requests
        skip it entirely (see list()).
        """
        return (
            visible_exercises(Exercise.objects, self.request.user)
            .select_related(
                'category',
                'license',
            )
            .prefetch_related(
                'muscles',
                'muscles_secondary',
                'equipment',
                'exerciseimage_set',
                'exercisevideo_set',
                Prefetch(
                    'translations',
                    queryset=Translation.objects.prefetch_related(
                        'alias_set', 'exercisecomment_set'
                    ),
                ),
            )
        )

    def list(self, request, *args, **kwargs):
        """Serve the list from the per-exercise cache, hitting the DB only for misses."""

        # Only id + uuid are needed to build the cache keys: filtering/ordering
        # still apply, but no related rows are pulled.
        queryset = self.filter_queryset(
            visible_exercises(Exercise.objects.only('id', 'uuid'), request.user)
        )
        page = self.paginate_queryset(queryset)
        exercises = page if page is not None else list(queryset)

        keys = {
            exercise.uuid: CacheKeyMapper.get_exercise_api_key(exercise.uuid)
            for exercise in exercises
        }
        representations = cache.get_many(keys.values())

        missing = [uuid for uuid, key in keys.items() if key not in representations]
        if missing:
            # to_representation() repopulates the cache as a side effect
            for exercise in self.get_queryset().filter(uuid__in=missing):
                representations[keys[exercise.uuid]] = self.get_serializer(exercise).data

        data = [
            representations[keys[exercise.uuid]]
            for exercise in exercises
            if keys[exercise.uuid] in representations
        ]
        return self.get_paginated_response(data) if page is not None else Response(data)


class ExerciseSubmissionViewSet(CreateAPIView):
    """
    API endpoint for submitting new exercises
    """

    serializer_class = ExerciseSubmissionSerializer
    queryset = Exercise.objects.all()
    permission_classes = (CanContributeExercises,)
    throttle_classes = (CreateScopedRateThrottle,)
    throttle_scope = 'exercise_create'


class EquipmentViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for equipment objects
    """

    queryset = Equipment.objects.all()
    serializer_class = EquipmentSerializer
    ordering_fields = '__all__'
    ordering = ['name', 'id']
    filterset_fields = ('name',)

    @method_decorator(cache_page(settings.WGER_SETTINGS['EXERCISE_CACHE_TTL']))
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)


class DeletionLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for exercise deletion logs

    This lists objects that where deleted on a wger instance and should be deleted
    as well when performing a sync (e.g. because many exercises where submitted at
    once or an image was uploaded that hasn't a CC license)
    """

    queryset = DeletionLog.objects.all()
    serializer_class = DeletionLogSerializer
    ordering_fields = '__all__'
    ordering = ['id']
    filterset_fields = ('model_type',)


class ExerciseCategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for exercise categories objects
    """

    queryset = ExerciseCategory.objects.all()
    serializer_class = ExerciseCategorySerializer
    ordering_fields = '__all__'
    ordering = ['name', 'id']
    filterset_fields = ('name',)

    @method_decorator(cache_page(settings.WGER_SETTINGS['EXERCISE_CACHE_TTL']))
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)


class ExerciseImageViewSet(ModelViewSet):
    """
    API endpoint for exercise image objects
    """

    queryset = ExerciseImage.objects.all()
    serializer_class = ExerciseImageSerializer
    permission_classes = (CanContributeExercises,)
    throttle_classes = (CreateScopedRateThrottle,)
    throttle_scope = 'exercise_image_upload'
    # the image is uploaded as a file, which JSON cannot carry
    parser_classes = (MultiPartParser,)
    ordering_fields = '__all__'
    filterset_fields = (
        'is_main',
        'exercise',
        'license',
        'license_author',
    )

    def get_queryset(self):
        # The answers are cached for everyone: private exercises stay out
        return public_exercises(super().get_queryset(), 'exercise')

    @method_decorator(cache_page(settings.WGER_SETTINGS['EXERCISE_CACHE_TTL']))
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    @extend_schema(responses={200: ImageThumbnailsSerializer})
    @action(detail=True)
    def thumbnails(self, request, pk):
        """
        Return the image's thumbnails, one per configured alias
        """
        image = self.get_object()

        thumbnails = {}
        for alias in aliases.all():
            t = get_thumbnailer(image.image)
            thumbnails[alias] = {
                'url': make_absolute_url(t.get_thumbnail(aliases.get(alias)).url, request),
                'settings': aliases.get(alias),
            }
        thumbnails['original'] = make_absolute_url(image.image.url, request)
        return Response(thumbnails)

    def perform_create(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_create(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.CREATED.value,
            action_object=serializer.instance,
        )

    def perform_update(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_update(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.UPDATED.value,
            action_object=serializer.instance,
        )


class ExerciseVideoViewSet(ModelViewSet):
    """
    API endpoint for exercise video objects
    """

    queryset = ExerciseVideo.objects.all()
    serializer_class = ExerciseVideoSerializer
    permission_classes = (CanContributeExercises,)
    throttle_classes = (CreateScopedRateThrottle,)
    throttle_scope = 'exercise_video_upload'
    # the video is uploaded as a file, which JSON cannot carry
    parser_classes = (MultiPartParser,)
    ordering_fields = '__all__'
    filterset_fields = (
        'is_main',
        'exercise',
        'license',
        'license_author',
    )

    def get_queryset(self):
        return visible_exercises(super().get_queryset(), self.request.user, 'exercise')

    def check_permissions(self, request):
        super().check_permissions(request)

        if settings.WGER_SETTINGS['ALLOW_UPLOAD_VIDEOS']:
            return
        if request.method in ('POST', 'PUT') or 'video' in request.FILES:
            self.permission_denied(request, message='Video uploads are disabled on this server.')

    def perform_create(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_create(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.CREATED.value,
            action_object=serializer.instance,
        )

    def perform_update(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_update(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.UPDATED.value,
            action_object=serializer.instance,
        )


class ExerciseCommentViewSet(ModelViewSet):
    """
    API endpoint for exercise comment objects
    """

    serializer_class = ExerciseCommentSerializer
    permission_classes = (CanContributeExercises,)
    ordering_fields = '__all__'
    ordering = ['id']
    filterset_fields = ('comment', 'translation')

    def get_queryset(self):
        """Filter by language for exercise comments"""
        qs = ExerciseComment.objects.all()
        language = self.request.query_params.get('language')
        if language:
            translations = Translation.objects.filter(language=language)
            qs = ExerciseComment.objects.filter(translation__in=translations)
        return visible_exercises(qs, self.request.user, 'translation__exercise')

    def perform_create(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_create(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.CREATED.value,
            action_object=serializer.instance,
        )

    def perform_update(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_update(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.UPDATED.value,
            action_object=serializer.instance,
        )


class ExerciseAliasViewSet(ModelViewSet):
    """
    API endpoint for exercise aliases objects
    """

    serializer_class = ExerciseAliasSerializer
    queryset = Alias.objects.all()
    permission_classes = (CanContributeExercises,)
    ordering_fields = '__all__'
    ordering = ['id']
    filterset_fields = ('alias', 'translation')

    def get_queryset(self):
        return visible_exercises(super().get_queryset(), self.request.user, 'translation__exercise')

    def perform_create(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_create(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.CREATED.value,
            action_object=serializer.instance,
        )

    def perform_update(self, serializer):
        """
        Save entry to activity stream
        """
        super().perform_update(serializer)
        actstream_action.send(
            self.request.user,
            verb=StreamVerbs.UPDATED.value,
            action_object=serializer.instance,
        )


class MuscleViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for muscle objects
    """

    queryset = Muscle.objects.all()
    serializer_class = MuscleSerializer
    ordering_fields = '__all__'
    ordering = ['name', 'id']
    filterset_fields = ('name', 'is_front', 'name_en')

    @method_decorator(cache_page(settings.WGER_SETTINGS['EXERCISE_CACHE_TTL']))
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)


class OwnExerciseCreateThrottle(UserRateThrottle):
    """Trainer's own exercises per day (each may carry a 100 MB video)"""

    scope = 'exercise_own_create'


class UserExerciseViewSet(
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.ReadOnlyModelViewSet,
):
    """
    The user's own exercise library: exercises they created, imported or used

    POST {exercise, origin} adds an exercise; adding one that is already there
    returns it (200), as the user's own when the new origin is "created" or
    "imported". DELETE removes it from the library, never the exercise.
    ?search= filters by name in any language, ?category= by category id,
    ?origin= by origin, ?shared=true|false keeps only the exercises that came
    from a trainer or client, or only your own.

    GET /share/ lists the clients a trainer gave the exercise to (clients) and
    those who have it on their own (already); POST /share/ {clients: [user
    ids]} gives it to exactly those clients.
    """

    serializer_class = UserExerciseSerializer
    is_private = True
    filterset_fields = ('origin',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return UserExercise.objects.none()

        named = Translation.objects.filter(exercise=OuterRef('exercise')).order_by('id')
        qs = (
            UserExercise.objects.filter(user=self.request.user)
            .select_related('added_by', 'exercise__category')
            .prefetch_related(
                'exercise__muscles',
                'exercise__muscles_secondary',
                'exercise__equipment',
                'exercise__translations',
                'exercise__exerciseimage_set',
            )
            # Alphabetical by the name the apps show: Spanish, else English, else any
            .annotate(
                sort_name=Lower(
                    Coalesce(
                        Subquery(named.filter(language__short_name='es').values('name')[:1]),
                        Subquery(named.filter(language__short_name='en').values('name')[:1]),
                        Subquery(named.values('name')[:1]),
                    )
                )
            )
            .order_by('sort_name', 'id')
        )
        term = self.request.query_params.get('search', '').strip()
        if term:
            names = Translation.objects.filter(name__icontains=term).values('exercise_id')
            qs = qs.filter(exercise_id__in=names)
        category = self.request.query_params.get('category')
        if category and category.isdigit():
            qs = qs.filter(exercise__category_id=int(category))
        shared = self.request.query_params.get('shared')
        if shared in ('true', 'false'):
            qs = qs.filter(added_by__isnull=shared == 'false')
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        exercise = serializer.validated_data['exercise']
        origin = serializer.validated_data.get('origin', UserExercise.USED)

        item, created = UserExercise.objects.get_or_create(
            user=request.user, exercise=exercise, defaults={'origin': origin}
        )
        # Created or imported by the user now: it becomes their own and is
        # passed on as such, even if it first came from a trainer or client
        if (
            not created
            and origin != UserExercise.USED
            and (item.origin == UserExercise.USED or item.added_by_id)
        ):
            item.origin = origin
            item.added_by = None
            item.save(update_fields=['origin', 'added_by'])
            share_exercise(item)

        data = self.get_serializer(item).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=['get', 'post'])
    def share(self, request, pk=None):
        """
        The clients a trainer shares this exercise with, and choosing them
        """
        if getattr(request, 'acting_trainer', None) is not None:
            raise PermissionDenied('Not available while acting as a client')

        item = self.get_object()
        if request.method == 'POST':
            clients = request.data.get('clients')
            if not isinstance(clients, list) or not all(isinstance(c, int) for c in clients):
                return Response(
                    {'clients': ['A list of user ids']}, status=status.HTTP_400_BAD_REQUEST
                )
            shared = share_with_clients(item, clients)
        else:
            shared = shared_with(item)
        return Response({'clients': shared, 'already': already_have(item)})

    @action(
        detail=False,
        methods=['post'],
        url_path='new',
        parser_classes=(MultiPartParser, FormParser, JSONParser),
        # Each request may carry a 100 MB video: cap what one trainer uploads a day
        throttle_classes=(OwnExerciseCreateThrottle,),
    )
    def new(self, request):
        """
        A trainer creating their own exercise: private, in their library as
        created. Multipart with name, description, category, muscles,
        muscles_secondary, equipment and optionally image and video.
        """
        if getattr(request, 'acting_trainer', None) is not None:
            raise PermissionDenied('Not available while acting as a client')
        if not (request.user.is_superuser or is_any_gym_admin(request.user)):
            raise PermissionDenied('Only trainers create exercises')

        # Lists come as repeated form fields
        data = request.data
        if hasattr(data, 'getlist'):
            data = {
                key: data.getlist(key)
                if key in ('muscles', 'muscles_secondary', 'equipment')
                else data.get(key)
                for key in data.keys()
            }
        serializer = NewOwnExerciseSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        item = create_own_exercise(request.user, serializer.validated_data)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get', 'post'], url_path='share-trainers')
    def share_trainers(self, request, pk=None):
        """
        The server administrator giving an exercise to other trainers

        GET lists the trainers ({id, name}) and those who have it from the
        administrator (shared); POST {trainers: [user ids]} gives it to exactly
        those trainers.
        """
        if getattr(request, 'acting_trainer', None) is not None:
            raise PermissionDenied('Not available while acting as a client')
        if not sees_every_exercise(request.user):
            raise PermissionDenied('Only the server administrator shares with trainers')

        item = self.get_object()
        if request.method == 'POST':
            ids = request.data.get('trainers')
            if not isinstance(ids, list) or not all(isinstance(t, int) for t in ids):
                return Response(
                    {'trainers': ['A list of user ids']}, status=status.HTTP_400_BAD_REQUEST
                )
            share_with_trainers(item, ids)
        trainers = all_trainers(exclude=request.user)
        return Response(
            {
                'trainers': [
                    {'id': t.pk, 'name': t.get_full_name() or t.username} for t in trainers
                ],
                'shared': shared_with_trainers(item),
            }
        )
