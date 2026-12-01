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
from django.conf import settings
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page

# Third Party
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    extend_schema,
)
from rest_framework import (
    mixins,
    status,
    viewsets,
)
from rest_framework.decorators import action
from rest_framework.exceptions import (
    MethodNotAllowed,
    PermissionDenied,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# wger
from wger.nutrition.api.filtersets import (
    IngredientFilterSet,
    IngredientSearchFilterSet,
    LogItemFilterSet,
)
from wger.nutrition.api.serializers import (
    IngredientCreateSerializer,
    IngredientImageSerializer,
    IngredientInfoSerializer,
    IngredientSerializer,
    IngredientValuesSerializer,
    IngredientWeightUnitSerializer,
    LogItemSerializer,
    MealItemSerializer,
    MealSerializer,
    NutritionalValuesSerializer,
    NutritionPlanInfoSerializer,
    NutritionPlanSerializer,
    SharedMealSerializer,
    UserFoodSerializer,
)
from wger.nutrition.forms import UnitChooserForm
from wger.nutrition.meal_sharing import (
    SAVED_MEALS_PLAN,
    share_with_clients as share_meal_with_clients,
    shared_with as meal_shared_with,
    visible_meals,
)
from wger.nutrition.models import (
    Image,
    Ingredient,
    IngredientWeightUnit,
    LogItem,
    Meal,
    MealItem,
    NutritionPlan,
    UserFood,
)
from wger.nutrition.user_food_sharing import (
    already_have,
    share_food,
    share_with_clients,
    shared_with,
)
from wger.utils.language import load_language
from wger.utils.pagination import (
    IngredientCursorPagination,
    IngredientLimitOffsetPagination,
)
from wger.utils.permissions import CreateOnlyPermission
from wger.utils.viewsets import WgerOwnerObjectModelViewSet


logger = logging.getLogger(__name__)


class IngredientViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for ingredient objects. For a read-only endpoint with all
    the information of an ingredient, see /api/v2/ingredientinfo/

    Signed-in users can add ingredients with POST when the instance enables
    ALLOW_USER_INGREDIENTS. Ingredients are shared by everyone on the
    instance and cannot be edited through the API once created.
    """

    serializer_class = IngredientSerializer
    permission_classes = (CreateOnlyPermission,)
    # Restrict ordering to indexed columns
    ordering_fields = (
        'id',
        'name',
        'code',
        'uuid',
        'remote_id',
        'last_update',
        'last_imported',
        'nutriscore',
    )
    filterset_class = IngredientSearchFilterSet

    # Strip default ordering ('name'), this makes the API/DB more performant
    queryset = Ingredient.objects.prefetch_related('ingredientweightunit_set').order_by()
    pagination_class = IngredientLimitOffsetPagination
    throttle_scope = 'ingredient_list'

    def get_throttles(self):
        """
        Apply distinct throttle scopes to list and detail actions.

        List queries on a 3M-row table are expensive (sort, deep pagination);
        detail queries are cheap PK lookups. Separate buckets keep autocomplete
        and detail loads from competing for the same quota.
        """
        self.throttle_scope = 'ingredient_list' if self.action == 'list' else 'ingredient_detail'
        return super().get_throttles()

    def get_serializer_class(self):
        if self.action == 'create':
            return IngredientCreateSerializer
        return self.serializer_class

    def create(self, request, *args, **kwargs):
        """
        Add a new ingredient, if the instance allows it
        """
        if not settings.WGER_SETTINGS['ALLOW_USER_INGREDIENTS']:
            raise MethodNotAllowed(request.method)

        if request.user.userprofile.is_temporary:
            raise PermissionDenied('Guest users cannot add ingredients')

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        language = serializer.validated_data.get('language') or load_language()
        ingredient = serializer.save(language=language, license_author=request.user.username)

        return Response(
            IngredientSerializer(ingredient, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        parameters=[
            OpenApiParameter(
                'amount',
                OpenApiTypes.DECIMAL,
                OpenApiParameter.QUERY,
                required=True,
                description='The amount to calculate the values for',
            ),
            OpenApiParameter(
                'unit',
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                description='ID of an ingredient weight unit. Defaults to grams.',
            ),
        ],
        responses={200: IngredientValuesSerializer},
    )
    @action(detail=True)
    def get_values(self, request, pk):
        """
        Calculates the nutritional values for current ingredient and
        the given amount and unit.

        This function basically just performs a multiplication (in the model), and
        is a candidate to be moved to pure AJAX calls, however doing it like this
        keeps the logic nicely hidden and respects the DRY principle.
        """

        result = {
            'energy': 0,
            'protein': 0,
            'carbohydrates': 0,
            'carbohydrates_sugar': 0,
            'fat': 0,
            'fat_saturated': 0,
            'fiber': 0,
            'sodium': 0,
            'errors': [],
        }
        ingredient = self.get_object()

        form = UnitChooserForm(request.GET)

        if form.is_valid():
            # Create a temporary MealItem object
            if form.cleaned_data['unit']:
                unit_id = form.cleaned_data['unit'].id
            else:
                unit_id = None

            item = MealItem()
            item.ingredient = ingredient
            item.weight_unit_id = unit_id
            item.amount = form.cleaned_data['amount']

            result = item.get_nutritional_values().to_dict
        else:
            result['errors'] = form.errors

        return Response(result)


class IngredientInfoViewSet(IngredientViewSet):
    """
    Read-only info API endpoint for ingredient objects. Returns nested data
    structures for more easy parsing.
    """

    serializer_class = IngredientInfoSerializer
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        """Optimize the queryset with select_related to avoid n+1 queries"""

        # See IngredientViewSet.queryset for the rationale behind .order_by().
        return (
            Ingredient.objects.select_related('language', 'license', 'image')
            .prefetch_related('ingredientweightunit_set')
            .order_by()
        )


class IngredientSyncAutoSchema(AutoSchema):
    """
    Gives the cursor-paginated response its own component.

    This endpoint shares its serializer with /api/v2/ingredientinfo/, so both
    wrappers would be called PaginatedIngredientInfoList. The cursor one has no
    count, and whichever is generated last wins.
    """

    def get_paginated_name(self, serializer_name: str) -> str:
        return f'Cursor{super().get_paginated_name(serializer_name)}'


class IngredientSyncViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Cursor-paginated read-only endpoint designed for syncing the ingredient
    catalogue.

    Unlike /api/v2/ingredient/, this endpoint uses cursor pagination so deep
    pagination stays fast and is intended for clients such as local wger instances.

    For incremental syncs, combine with the `last_update__gt` filter to only
    fetch ingredients that changed since that time.

    Note: the response does not contain a `count` key.
    """

    schema = IngredientSyncAutoSchema()
    serializer_class = IngredientInfoSerializer
    pagination_class = IngredientCursorPagination
    filterset_class = IngredientFilterSet
    throttle_scope = 'ingredient_sync'

    def get_queryset(self):
        return Ingredient.objects.select_related(
            'language',
            'license',
            'image',
        ).prefetch_related('ingredientweightunit_set')


class ImageViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for ingredient images
    """

    serializer_class = IngredientImageSerializer
    ordering_fields = '__all__'
    filterset_fields = ('uuid', 'ingredient_id', 'ingredient__uuid')

    @method_decorator(cache_page(settings.WGER_SETTINGS['INGREDIENT_CACHE_TTL']))
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        """Optimize the queryset"""

        return Image.objects.select_related('ingredient')


class IngredientWeightUnitViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for ingredient weight unit objects
    """

    queryset = IngredientWeightUnit.objects.all()
    serializer_class = IngredientWeightUnitSerializer
    ordering_fields = '__all__'
    filterset_fields = (
        'gram',
        'ingredient',
        'name',
    )


class NutritionPlanViewSet(viewsets.ModelViewSet):
    """
    API endpoint for nutrition plan objects. For a read-only endpoint with all
    the information of nutritional plan(s), see /api/v2/nutritionplaninfo/
    """

    serializer_class = NutritionPlanSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'creation_date',
        'description',
        'has_goal_calories',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return NutritionPlan.objects.none()

        return NutritionPlan.objects.filter(user=self.request.user)

    GOAL_FIELDS = ('goal_energy', 'goal_protein', 'goal_carbohydrates', 'goal_fat', 'goal_fiber')

    def check_goals(self, serializer, plan=None):
        """
        With GOALS_SET_BY_TRAINER, refuse goal changes from the client

        Goals may still be set by a trainer acting as the client, or by gym
        staff on their own plans. Sending a goal unchanged is allowed, so
        clients can keep saving the rest of the plan.
        """
        if not settings.WGER_SETTINGS['GOALS_SET_BY_TRAINER']:
            return
        # wger
        from wger.gym.acting import is_privileged

        if getattr(self.request, 'acting_trainer', None) is not None:
            return
        if is_privileged(self.request.user):
            return
        for field in self.GOAL_FIELDS:
            if field not in serializer.validated_data:
                continue
            current = getattr(plan, field) if plan is not None else None
            if serializer.validated_data[field] != current:
                raise PermissionDenied('Your trainer sets the goals of your plan')

    def perform_create(self, serializer):
        """
        Set the owner
        """
        self.check_goals(serializer)
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        self.check_goals(serializer, serializer.instance)
        serializer.save()

    @extend_schema(responses={200: NutritionalValuesSerializer})
    @action(detail=True)
    def nutritional_values(self, request, pk):
        """
        Return an overview of the nutritional plan's values
        """
        serializer = NutritionalValuesSerializer(
            self.get_object().get_nutritional_values()['total'],
        )
        return Response(serializer.data)

    @staticmethod
    def get_owner_objects():
        return []


class NutritionPlanInfoViewSet(NutritionPlanViewSet):
    """
    Read-only info API endpoint for nutrition plan objects. Returns nested data
    structures for more easy parsing.
    """

    serializer_class = NutritionPlanInfoSerializer
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        """
        Prefetch the nutritional plan sub-objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return NutritionPlan.objects.none()

        return NutritionPlan.objects.filter(user=self.request.user).prefetch_related(
            Prefetch(
                'meal_set',
                queryset=Meal.objects.prefetch_related(
                    Prefetch(
                        'mealitem_set',
                        queryset=MealItem.objects.select_related(
                            'ingredient',
                            'ingredient__language',
                            'ingredient__license',
                            'ingredient__image',
                            'weight_unit',
                        ).prefetch_related(
                            Prefetch(
                                'ingredient__ingredientweightunit_set',
                                queryset=IngredientWeightUnit.objects.select_related('ingredient'),
                            ),
                        ),
                    ),
                ),
            ),
        )


class MealViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for meal objects
    """

    serializer_class = MealSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'order',
        'plan',
        'time',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return Meal.objects.none()

        return Meal.objects.filter(plan__user=self.request.user)

    def perform_create(self, serializer):
        """
        Set the order
        """
        serializer.save(order=1)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(NutritionPlan, 'plan')]

    @extend_schema(responses={200: NutritionalValuesSerializer})
    @action(detail=True)
    def nutritional_values(self, request, pk):
        """
        Return an overview of the nutritional plan's values
        """
        serializer = NutritionalValuesSerializer(self.get_object().get_nutritional_values())
        return Response(serializer.data)


class MealItemViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for meal item objects
    """

    serializer_class = MealItemSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_fields = (
        'amount',
        'ingredient',
        'meal',
        'order',
        'weight_unit',
    )

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return MealItem.objects.none()

        return MealItem.objects.filter(meal__plan__user=self.request.user)

    def perform_create(self, serializer):
        """
        Set the order
        """
        serializer.save(order=1)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(Meal, 'meal')]

    @extend_schema(responses={200: NutritionalValuesSerializer})
    @action(detail=True)
    def nutritional_values(self, request, pk):
        """
        Return an overview of the nutritional plan's values
        """
        serializer = NutritionalValuesSerializer(self.get_object().get_nutritional_values())
        return Response(serializer.data)


class LogItemViewSet(WgerOwnerObjectModelViewSet):
    """
    API endpoint for a meal log item
    """

    serializer_class = LogItemSerializer
    is_private = True
    ordering_fields = '__all__'
    filterset_class = LogItemFilterSet

    def get_queryset(self):
        """
        Only allow access to appropriate objects
        """
        # REST API generation
        if getattr(self, 'swagger_fake_view', False):
            return LogItem.objects.none()

        return LogItem.objects.select_related('plan').filter(plan__user=self.request.user)

    @staticmethod
    def get_owner_objects():
        """
        Return objects to check for ownership permission
        """
        return [(NutritionPlan, 'plan'), (Meal, 'meal')]

    @extend_schema(responses={200: NutritionalValuesSerializer})
    @action(detail=True)
    def nutritional_values(self, request, pk):
        """
        Return an overview of the nutritional plan's values
        """
        serializer = NutritionalValuesSerializer(self.get_object().get_nutritional_values())
        return Response(serializer.data)


class UserFoodViewSet(
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.ReadOnlyModelViewSet,
):
    """
    The user's own food library: foods they created, scanned or logged

    POST {ingredient, origin} adds a food; adding one that is already there
    returns it (200), upgraded to "created" or "scanned" when that is the new
    origin. DELETE removes it from the library, never the ingredient.
    ?search= filters by name, ?origin= by origin, ?shared=true|false keeps
    only the foods that came from a trainer or client, or only your own.

    GET /share/ lists the clients a trainer gave the food to (clients) and
    those who have it on their own (already); POST /share/ {clients: [user
    ids]} gives it to exactly those clients.
    """

    serializer_class = UserFoodSerializer
    is_private = True
    filterset_fields = ('origin',)

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return UserFood.objects.none()

        qs = (
            UserFood.objects.filter(user=self.request.user)
            .select_related(
                'added_by', 'ingredient__language', 'ingredient__license', 'ingredient__image'
            )
            .prefetch_related('ingredient__ingredientweightunit_set')
            .order_by('ingredient__name')
        )
        term = self.request.query_params.get('search', '').strip()
        if term:
            qs = qs.filter(ingredient__name__icontains=term)
        shared = self.request.query_params.get('shared')
        if shared in ('true', 'false'):
            qs = qs.filter(added_by__isnull=shared == 'false')
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ingredient = serializer.validated_data['ingredient']
        origin = serializer.validated_data.get('origin', UserFood.LOGGED)

        food, created = UserFood.objects.get_or_create(
            user=request.user, ingredient=ingredient, defaults={'origin': origin}
        )
        # Created or scanned by the user now: it becomes their own find, even
        # if it first came from a trainer or client, and is passed on as such
        own_find = origin != UserFood.LOGGED
        if not created and own_find and (food.origin == UserFood.LOGGED or food.added_by_id):
            food.origin = origin
            food.added_by = None
            food.save(update_fields=['origin', 'added_by'])
            share_food(food)

        data = self.get_serializer(food).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=['get', 'post'])
    def share(self, request, pk=None):
        """
        The clients a trainer shares this food with, and choosing them
        """
        if getattr(request, 'acting_trainer', None) is not None:
            raise PermissionDenied('Not available while acting as a client')

        food = self.get_object()
        if request.method == 'POST':
            clients = request.data.get('clients')
            if not isinstance(clients, list) or not all(isinstance(c, int) for c in clients):
                return Response(
                    {'clients': ['A list of user ids']}, status=status.HTTP_400_BAD_REQUEST
                )
            shared = share_with_clients(food, clients)
        else:
            shared = shared_with(food)
        # Clients that have it already on their own, so sharing changes nothing for them
        return Response({'clients': shared, 'already': already_have(food)})


class SharedMealViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Saved meals of other users you can see: a trainer sees their clients',
    a client sees the ones their trainer shares with them. Read only.
    """

    serializer_class = SharedMealSerializer
    is_private = True
    pagination_class = None

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Meal.objects.none()
        return (
            visible_meals(self.request.user)
            .select_related('plan__user')
            .prefetch_related('mealitem_set')
            .order_by('name')
        )


class MealShareView(APIView):
    """
    GET: the clients a trainer shares one of their saved meals with.
    POST {clients: [user ids]}: share it with exactly those clients.
    """

    permission_classes = (IsAuthenticated,)

    def _meal(self, request, pk):
        if getattr(request, 'acting_trainer', None) is not None:
            raise PermissionDenied('Not available while acting as a client')
        return get_object_or_404(
            Meal, pk=pk, plan__user=request.user, plan__description=SAVED_MEALS_PLAN
        )

    def get(self, request, pk):
        return Response({'clients': meal_shared_with(self._meal(request, pk))})

    def post(self, request, pk):
        meal = self._meal(request, pk)
        clients = request.data.get('clients')
        if not isinstance(clients, list) or not all(isinstance(c, int) for c in clients):
            return Response({'clients': ['A list of user ids']}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'clients': share_meal_with_clients(meal, clients)})
