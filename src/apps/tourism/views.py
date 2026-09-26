from django.core.cache import cache
"""
apps/tourism/views.py

REST API views for the Tourism shared-account feature.

Endpoints overview
------------------
TourismAccount
  GET/POST        /api/tourism/accounts/
  GET/PATCH/DELETE /api/tourism/accounts/<uuid:pk>/

TourismMember
  GET             /api/tourism/accounts/<uuid:account_id>/members/
  DELETE          /api/tourism/accounts/<uuid:account_id>/members/<int:member_id>/
  PATCH           /api/tourism/accounts/<uuid:account_id>/members/<int:member_id>/

TourismInvite  (email-based via Gmail / Resend, no Twilio/SMS)
  POST            /api/tourism/accounts/<uuid:account_id>/invite/
  GET             /api/tourism/accounts/<uuid:account_id>/invites/
  DELETE          /api/tourism/accounts/<uuid:account_id>/invites/<int:invite_id>/revoke/
  POST            /api/tourism/accept-invite/

TourismExpense
  GET/POST        /api/tourism/accounts/<uuid:account_id>/expenses/
  GET/PATCH/DELETE /api/tourism/accounts/<uuid:account_id>/expenses/<int:expense_id>/

My tourism accounts (for user profile sidebar)
  GET             /api/tourism/my-accounts/
"""

import secrets
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import TourismAccount, TourismExpense, TourismInvite, TourismMember
from .serializers import (
    CreateTourismInviteSerializer,
    TourismAccountMiniSerializer,
    TourismAccountSerializer,
    TourismExpenseSerializer,
    TourismInviteSerializer,
    TourismMemberSerializer,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_account_or_404(pk, user):
    """Return TourismAccount the user is a member of, or raise 404-style."""
    try:
        account = TourismAccount.objects.get(pk=pk, archive=False)
    except TourismAccount.DoesNotExist:
        return None, Response(
            {"error": "Tourism account not found."},
            status=status.HTTP_404_NOT_FOUND,
        )
    if not account.members.filter(user=user).exists():
        return None, Response(
            {"error": "You are not a member of this tourism account."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return account, None


def _require_role(account, user, allowed_roles=("OWNER", "ADMIN")):
    member = account.members.filter(user=user).first()
    if not member or member.role not in allowed_roles:
        return False
    return True


# ---------------------------------------------------------------------------
# TourismAccountListCreateView
# ---------------------------------------------------------------------------

class TourismAccountListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """List all non-archived tourism accounts the user belongs to."""
        memberships = TourismMember.objects.filter(
            user=request.user,
            tourism_account__archive=False,
        ).select_related("tourism_account")
        accounts = [m.tourism_account for m in memberships]
        serializer = TourismAccountSerializer(
            accounts, many=True, context={"request": request}
        )
        return Response(serializer.data)

    def post(self, request):
        """Create a new tourism account; the creator auto-joins as OWNER."""
        serializer = TourismAccountSerializer(
            data=request.data, context={"request": request}
        )
        if serializer.is_valid():
            account = serializer.save()
            return Response(
                TourismAccountSerializer(account, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ---------------------------------------------------------------------------
# TourismAccountDetailView
# ---------------------------------------------------------------------------

class TourismAccountDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        account, err = _get_account_or_404(pk, request.user)
        if err:
            return err
        return Response(
            TourismAccountSerializer(account, context={"request": request}).data
        )

    def patch(self, request, pk):
        account, err = _get_account_or_404(pk, request.user)
        if err:
            return err
        if not _require_role(account, request.user):
            return Response(
                {"error": "Only owners or admins can update this account."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = TourismAccountSerializer(
            account, data=request.data, partial=True, context={"request": request}
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        account, err = _get_account_or_404(pk, request.user)
        if err:
            return err
        if not _require_role(account, request.user, allowed_roles=("OWNER",)):
            return Response(
                {"error": "Only the account owner can archive this account."},
                status=status.HTTP_403_FORBIDDEN,
            )
        account.archive = True
        account.save(update_fields=["archive"])
        return Response(
            {"message": "Tourism account archived."}, status=status.HTTP_200_OK
        )


# ---------------------------------------------------------------------------
# TourismMemberView
# ---------------------------------------------------------------------------

class TourismMemberListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, account_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        members = account.members.select_related("user").all()
        serializer = TourismMemberSerializer(members, many=True)
        return Response(serializer.data)


class TourismMemberDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, account_id, member_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        if not _require_role(account, request.user):
            return Response(
                {"error": "Only owners or admins can update members."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            member = account.members.get(pk=member_id)
        except TourismMember.DoesNotExist:
            return Response(
                {"error": "Member not found."}, status=status.HTTP_404_NOT_FOUND
            )
        serializer = TourismMemberSerializer(member, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, account_id, member_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        if not _require_role(account, request.user):
            return Response(
                {"error": "Only owners or admins can remove members."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            member = account.members.get(pk=member_id)
        except TourismMember.DoesNotExist:
            return Response(
                {"error": "Member not found."}, status=status.HTTP_404_NOT_FOUND
            )
        member.delete()
        return Response(
            {"message": "Member removed from tourism account."},
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# TourismInvite views  (email via Gmail / Resend – no Twilio / SMS)
# ---------------------------------------------------------------------------

class CreateTourismInviteView(APIView):
    """POST – send an email invitation to join a tourism account."""

    permission_classes = [IsAuthenticated]

    def post(self, request, account_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        if not _require_role(account, request.user):
            return Response(
                {"error": "Only owners or admins can invite members."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CreateTourismInviteSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        email = data["email"]

        # Prevent duplicate pending invites
        existing = TourismInvite.objects.filter(
            tourism_account=account,
            email__iexact=email,
            status="PENDING",
        ).first()
        if existing and existing.is_pending():
            return Response(
                {"error": "A pending invitation for this email already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invite = TourismInvite.objects.create(
            tourism_account=account,
            email=email,
            role=data.get("role", "MEMBER"),
            token=secrets.token_hex(32),
            invited_by=request.user,
            message=data.get("message", ""),
            expires_at=timezone.now() + timedelta(days=7),
        )

        # Send email via Django send_mail (Gmail / Resend backend)
        from apps.account.email import send_tourism_invitation_email
        sent, error = send_tourism_invitation_email(invite)
        if not sent:
            invite.delete()
            return Response(
                {"error": f"Failed to send invitation email: {error}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            TourismInviteSerializer(invite).data, status=status.HTTP_201_CREATED
        )


class TourismInviteListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, account_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        invites = account.invites.select_related("invited_by").all()
        return Response(TourismInviteSerializer(invites, many=True).data)


class RevokeTourismInviteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, account_id, invite_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        if not _require_role(account, request.user):
            return Response(
                {"error": "Only owners or admins can revoke invites."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            invite = account.invites.get(pk=invite_id)
        except TourismInvite.DoesNotExist:
            return Response(
                {"error": "Invite not found."}, status=status.HTTP_404_NOT_FOUND
            )
        invite.status = "REVOKED"
        invite.save(update_fields=["status"])
        return Response(
            {"message": "Invite revoked."}, status=status.HTTP_200_OK
        )


class AcceptTourismInviteView(APIView):
    """
    POST – accept an email invite using a token.
    Can be called by an authenticated user or an unauthenticated visitor
    (they must log in / register first; the frontend redirects accordingly).
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        token = request.data.get("token") or request.query_params.get("token")
        if not token:
            return Response(
                {"error": "Invitation token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            invite = TourismInvite.objects.select_related("tourism_account").get(
                token=token
            )
        except TourismInvite.DoesNotExist:
            return Response(
                {"error": "Invalid or expired invitation token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if invite.status != "PENDING" or invite.is_expired():
            return Response(
                {"error": "This invitation has already been used, expired, or revoked."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verify email matches (case-insensitive)
        if (
            request.user.email
            and request.user.email.strip().lower() != invite.email.strip().lower()
        ):
            return Response(
                {
                    "error": (
                        "This invitation was sent to a different email address. "
                        "Please log in with the invited email account."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        account = invite.tourism_account
        if account.archive:
            return Response(
                {"error": "This tourism account no longer exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        member, _created = TourismMember.objects.get_or_create(
            tourism_account=account,
            user=request.user,
            defaults={
                "role": invite.role,
                "source_type": "DIRECT",
                "display_name": request.user.name or request.user.username,
            },
        )

        invite.status = "ACCEPTED"
        invite.accepted_at = timezone.now()
        invite.save(update_fields=["status", "accepted_at"])

        return Response(
            {
                "message": f"You have joined '{account.name}' as {invite.get_role_display()}.",
                "member": TourismMemberSerializer(member).data,
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# TourismExpense views
# ---------------------------------------------------------------------------

class TourismExpenseListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, account_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        expenses = account.expenses.select_related(
            "recorded_by", "paid_by_member"
        ).all()
        # Non-members can only see shared expenses; but since we already
        # validate membership above, all members see shared expenses.
        # Private expenses are only visible to the recorder.
        result = [
            e for e in expenses
            if e.is_shared or e.recorded_by_id == request.user.id
        ]
        return Response(TourismExpenseSerializer(result, many=True).data)

    def post(self, request, account_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        data = request.data.copy()
        data["tourism_account"] = str(account.id)
        serializer = TourismExpenseSerializer(
            data=data, context={"request": request}
        )
        if serializer.is_valid():
            expense = serializer.save()
            return Response(
                TourismExpenseSerializer(expense, context={"request": request}).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TourismExpenseDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_expense(self, account, expense_id, user):
        try:
            expense = account.expenses.get(pk=expense_id)
        except TourismExpense.DoesNotExist:
            return None, Response(
                {"error": "Expense not found."}, status=status.HTTP_404_NOT_FOUND
            )
        return expense, None

    def get(self, request, account_id, expense_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        expense, err = self._get_expense(account, expense_id, request.user)
        if err:
            return err
        return Response(TourismExpenseSerializer(expense).data)

    def patch(self, request, account_id, expense_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        expense, err = self._get_expense(account, expense_id, request.user)
        if err:
            return err
        if expense.recorded_by_id != request.user.id and not _require_role(
            account, request.user
        ):
            return Response(
                {"error": "You can only edit your own expenses."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = TourismExpenseSerializer(
            expense, data=request.data, partial=True, context={"request": request}
        )
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, account_id, expense_id):
        account, err = _get_account_or_404(account_id, request.user)
        if err:
            return err
        expense, err = self._get_expense(account, expense_id, request.user)
        if err:
            return err
        if expense.recorded_by_id != request.user.id and not _require_role(
            account, request.user
        ):
            return Response(
                {"error": "You can only delete your own expenses."},
                status=status.HTTP_403_FORBIDDEN,
            )
        expense.delete()
        return Response(
            {"message": "Expense deleted."}, status=status.HTTP_200_OK
        )


# ---------------------------------------------------------------------------
# My Tourism Accounts (lightweight, for sidebar / profile)
# ---------------------------------------------------------------------------

class MyTourismAccountsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        memberships = TourismMember.objects.filter(
            user=request.user,
            tourism_account__archive=False,
            tourism_account__is_active=True,
        ).select_related("tourism_account")
        accounts = [m.tourism_account for m in memberships]
        return Response(
            TourismAccountMiniSerializer(
                accounts, many=True, context={"request": request}
            ).data
        )


# ---------------------------------------------------------------------------
# TourismPlace & Proximity Radar Views
# ---------------------------------------------------------------------------

import math
from django.db.models import Q
from .models import TourismPlace, TourismPlaceType, UserLocationTrack, TrekRoute
from .serializers import TourismPlaceSerializer, UserLocationTrackSerializer, TrekRouteSerializer


def _haversine(lat1, lon1, lat2, lon2):
    R = 6371.0 # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2.0) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c


def _format_distance(dist_km):
    if dist_km < 1.0:
        return f"{int(round(dist_km * 1000))} meters"
    return f"{dist_km:.1f} km"


class TourismPlaceListCreateView(APIView):
    """List & create places (hotels, tea houses, destinations, viewpoints)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        place_type = request.query_params.get("place_type", "")
        region = request.query_params.get("region", "")
        search = request.query_params.get("search", "")

        cache_key = f"tourism_places:{place_type}:{region}:{search}"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached)

        queryset = TourismPlace.objects.filter(is_active=True)
        place_type = request.query_params.get("place_type")
        region = request.query_params.get("region")
        search = request.query_params.get("search")

        if place_type:
            queryset = queryset.filter(place_type=place_type)
        if region:
            queryset = queryset.filter(region__icontains=region)
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) |
                Q(settlement__icontains=search) |
                Q(region__icontains=search)
            )

        serializer = TourismPlaceSerializer(queryset, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = TourismPlaceSerializer(data=request.data)
        if serializer.is_valid():
            place = serializer.save()
            cache.clear()
            return Response(
                TourismPlaceSerializer(place).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TourismPlaceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            place = TourismPlace.objects.get(pk=pk, is_active=True)
        except TourismPlace.DoesNotExist:
            return Response({"error": "Place not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(TourismPlaceSerializer(place).data)

    def patch(self, request, pk):
        try:
            place = TourismPlace.objects.get(pk=pk)
        except TourismPlace.DoesNotExist:
            return Response({"error": "Place not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = TourismPlaceSerializer(place, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        try:
            place = TourismPlace.objects.get(pk=pk)
        except TourismPlace.DoesNotExist:
            return Response({"error": "Place not found"}, status=status.HTTP_404_NOT_FOUND)
        place.is_active = False
        place.save()
        return Response(status=status.HTTP_24_NO_CONTENT)


class ProximityRadarView(APIView):
    """
    Calculates proximity to upcoming hotels, teahouses, destinations as user walks by.
    Accepts lat, lon, radius_km via GET or POST.
    """
    permission_classes = [IsAuthenticated]

    def _process_proximity(self, user, lat, lon, radius_km, region=None):
        places = TourismPlace.objects.filter(is_active=True)
        if region:
            places = places.filter(region__icontains=region)

        # Log location track if user is available
        if user and user.is_authenticated:
            UserLocationTrack.objects.create(
                user=user,
                latitude=lat,
                longitude=lon,
            )

        annotated = []
        notifications = []

        for p in places:
            dist = _haversine(lat, lon, p.latitude, p.longitude)
            walk_mins = int(round(dist * 15.0)) # approx 15 mins per km on trail

            p_data = TourismPlaceSerializer(p).data
            p_data["distance_km"] = round(dist, 2)
            p_data["distance_formatted"] = _format_distance(dist)
            p_data["estimated_walk_minutes"] = walk_mins

            annotated.append(p_data)

            if dist <= radius_km:
                notifications.append({
                    "id": f"place_{p.id}",
                    "type": "PROXIMITY_ALERT",
                    "place_id": p.id,
                    "title": f"📍 {p.get_place_type_display()} Nearby: {p.name}",
                    "distance_km": round(dist, 2),
                    "distance_formatted": _format_distance(dist),
                    "estimated_walk_minutes": walk_mins,
                    "place": p_data,
                })

        annotated.sort(key=lambda x: x["distance_km"])

        hotels = [p for p in annotated if p["place_type"] == "HOTEL"]
        tea_houses = [p for p in annotated if p["place_type"] == "TEA_HOUSE"]
        destinations = [p for p in annotated if p["place_type"] in ["DESTINATION", "CHECKPOINT"]]
        viewpoints = [p for p in annotated if p["place_type"] == "VIEWPOINT"]
        medical_posts = [p for p in annotated if p["place_type"] in ["MEDICAL_POST", "WATER_POINT"]]

        return {
            "user_location": {"latitude": lat, "longitude": lon},
            "radius_km": radius_km,
            "total_upcoming": len(annotated),
            "notifications": notifications,
            "all_places": annotated,
            "hotels": hotels,
            "tea_houses": tea_houses,
            "upcoming_destinations": destinations,
            "viewpoints": viewpoints,
            "medical_posts": medical_posts,
        }

    def get(self, request):
        try:
            lat = float(request.query_params.get("lat", 28.4356))
            lon = float(request.query_params.get("lon", 83.8197))
            radius_km = float(request.query_params.get("radius", 2.0))
        except (ValueError, TypeError):
            return Response({"error": "Invalid lat, lon or radius"}, status=status.HTTP_400_BAD_REQUEST)

        region = request.query_params.get("region")
        result = self._process_proximity(request.user, lat, lon, radius_km, region)
        return Response(result)

    def post(self, request):
        try:
            lat = float(request.data.get("latitude", request.data.get("lat", 28.4356)))
            lon = float(request.data.get("longitude", request.data.get("lon", 83.8197)))
            radius_km = float(request.data.get("radius_km", request.data.get("radius", 2.0)))
        except (ValueError, TypeError):
            return Response({"error": "Invalid latitude, longitude or radius"}, status=status.HTTP_400_BAD_REQUEST)

        region = request.data.get("region")
        result = self._process_proximity(request.user, lat, lon, radius_km, region)
        return Response(result)


class SeedTourismPlacesView(APIView):
    """Seed Nepal trekking route hotels, teahouses, and destinations."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        SEED_DATA = [
            # Annapurna Sanctuary / ABC Trail
            {
                "name": "Chhomrong Cottage & Bakery",
                "place_type": "TEA_HOUSE",
                "region": "Annapurna Base Camp",
                "settlement": "Chhomrong",
                "elevation": "2,170 m",
                "latitude": 28.4356,
                "longitude": 83.8197,
                "phone": "+977 984-6011223",
                "price_range": "Rs 1,200 - 2,500 / night",
                "rating": 4.8,
                "has_wifi": True,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": True,
                "description": "Famous for fresh hot German bakery goods, cozy dining room & stunning Annapurna South view.",
            },
            {
                "name": "Kalpana Guest House",
                "place_type": "TEA_HOUSE",
                "region": "Annapurna Base Camp",
                "settlement": "Chhomrong",
                "elevation": "2,170 m",
                "latitude": 28.4372,
                "longitude": 83.8210,
                "phone": "+977 985-6033441",
                "price_range": "Rs 1,000 - 2,200 / night",
                "rating": 4.7,
                "has_wifi": True,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": False,
                "description": "Family run lodge with warm organic dal bhat and panoramic valley views.",
            },
            {
                "name": "Fishtail Inn & Restaurant",
                "place_type": "TEA_HOUSE",
                "region": "Annapurna Base Camp",
                "settlement": "Sinuwa",
                "elevation": "2,360 m",
                "latitude": 28.4511,
                "longitude": 83.8322,
                "phone": "+977 980-5811900",
                "price_range": "Rs 1,500 - 2,800 / night",
                "rating": 4.6,
                "has_wifi": True,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": True,
                "description": "Right along the bamboo forest ridge, offering solar warm showers and dining.",
            },
            {
                "name": "Deurali Panorama Lodge",
                "place_type": "TEA_HOUSE",
                "region": "Annapurna Base Camp",
                "settlement": "Deurali",
                "elevation": "3,200 m",
                "latitude": 28.4890,
                "longitude": 83.8670,
                "phone": "+977 981-6199882",
                "price_range": "Rs 1,800 - 3,500 / night",
                "rating": 4.5,
                "has_wifi": False,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": True,
                "description": "High altitude sanctuary base before Machhapuchhre Base Camp.",
            },
            {
                "name": "Annapurna Sanctuary Hotel",
                "place_type": "HOTEL",
                "region": "Annapurna Base Camp",
                "settlement": "ABC High Camp",
                "elevation": "4,130 m",
                "latitude": 28.5300,
                "longitude": 83.8780,
                "phone": "+977 984-6100998",
                "price_range": "Rs 2,500 - 4,500 / night",
                "rating": 4.9,
                "has_wifi": True,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": True,
                "description": "Iconic lodge situated right in the center of Annapurna Base Camp amphitheatre.",
            },
            {
                "name": "Machhapuchhre Summit Viewpoint",
                "place_type": "VIEWPOINT",
                "region": "Annapurna Base Camp",
                "settlement": "MBC Ridge",
                "elevation": "3,700 m",
                "latitude": 28.5120,
                "longitude": 83.8710,
                "description": "360-degree panoramic vantage point facing Fishtail peak.",
            },
            {
                "name": "Himalayan Rescue Association Post",
                "place_type": "MEDICAL_POST",
                "region": "Annapurna Base Camp",
                "settlement": "Deurali / MBC",
                "elevation": "3,500 m",
                "latitude": 28.4950,
                "longitude": 83.8690,
                "phone": "+977 985-1022334",
                "description": "High altitude illness emergency clinic, oxygen cylinder station & rescue support.",
            },
            # Everest Region / EBC Trail
            {
                "name": "Hotel Everest View",
                "place_type": "HOTEL",
                "region": "Everest Base Camp",
                "settlement": "Syangboche",
                "elevation": "3,880 m",
                "latitude": 27.8105,
                "longitude": 86.7154,
                "phone": "+977 1-4212345",
                "price_range": "Rs 12,000 - 35,000 / night",
                "rating": 4.9,
                "has_wifi": True,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": True,
                "description": "Guinness Record highest luxury hotel in the world with direct views of Mt Everest.",
            },
            {
                "name": "Namche Sherpa Lodge & Bakery",
                "place_type": "TEA_HOUSE",
                "region": "Everest Base Camp",
                "settlement": "Namche Bazaar",
                "elevation": "3,440 m",
                "latitude": 27.8069,
                "longitude": 86.7140,
                "phone": "+977 38-540012",
                "price_range": "Rs 2,000 - 4,500 / night",
                "rating": 4.8,
                "has_wifi": True,
                "has_hot_shower": True,
                "has_charging": True,
                "has_heating": True,
                "description": "Heart of Khumbu, fully equipped with espresso bar, hot shower and heated dining.",
            },
            {
                "name": "Tengboche Monastery Rest Point",
                "place_type": "DESTINATION",
                "region": "Everest Base Camp",
                "settlement": "Tengboche",
                "elevation": "3,867 m",
                "latitude": 27.8358,
                "longitude": 86.7642,
                "description": "Spiritual capital of the Khumbu valley, famous for daily monk chant ceremonies.",
            }
        ]

        created_count = 0
        for item in SEED_DATA:
            obj, created = TourismPlace.objects.get_or_create(
                name=item["name"],
                settlement=item["settlement"],
                defaults=item
            )
            if created:
                created_count += 1

        return Response({
            "message": f"Seeding completed. {created_count} new places created.",
            "total_places": TourismPlace.objects.count()
        })


class SyncScrapedHotelsView(APIView):
    """Manual / Cron trigger endpoint to scrape & sync hotel data."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .scraper import sync_scraped_hotels_to_db
        res = sync_scraped_hotels_to_db()
        return Response({
            "message": "Hotel scraping & database sync completed.",
            "data": res
        })


class TrekRouteListView(APIView):
    """List dynamic trek routes loaded from DB (populated by weekly scraper)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cache_key = "tourism_trek_routes_list"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached)

        # Auto seed routes if empty
        if TrekRoute.objects.count() == 0:
            from .scraper import sync_scraped_routes_to_db
            sync_scraped_routes_to_db()

        routes = TrekRoute.objects.filter(is_active=True)
        serializer = TrekRouteSerializer(routes, many=True)
        cache.set(cache_key, serializer.data, 86400) # 24hr cache
        return Response(serializer.data)
