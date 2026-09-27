from django.urls import path
from .views import (
    NearbyServicesListView,
    NearbyServicesSyncView,
    TrekRouteListView,
    SyncScrapedHotelsView,
    TourismPlaceListCreateView,
    TourismPlaceDetailView,
    ProximityRadarView,
    SeedTourismPlacesView,
    TourismAccountListCreateView,
    TourismAccountDetailView,
    TourismMemberListView,
    TourismMemberDetailView,
    CreateTourismInviteView,
    TourismInviteListView,
    RevokeTourismInviteView,
    AcceptTourismInviteView,
    TourismExpenseListCreateView,
    TourismExpenseDetailView,
    MyTourismAccountsView,
)

urlpatterns = [
    # Nearby Services & POIs (Redis-cached, PostgreSQL-persisted, OSM-synced)
    path("nearby-services/", NearbyServicesListView.as_view(), name="nearby-services-list"),
    path("nearby-services/sync/", NearbyServicesSyncView.as_view(), name="nearby-services-sync"),

    # Dynamic Trek Routes
    path("routes/", TrekRouteListView.as_view(), name="tourism-route-list"),
    # Proximity & Places
    path("places/", TourismPlaceListCreateView.as_view(), name="tourism-place-list"),
    path("places/<int:pk>/", TourismPlaceDetailView.as_view(), name="tourism-place-detail"),
    path("places/seed/", SeedTourismPlacesView.as_view(), name="tourism-places-seed"),
    path("places/sync-scraped/", SyncScrapedHotelsView.as_view(), name="tourism-places-sync-scraped"),
    path("proximity/", ProximityRadarView.as_view(), name="tourism-proximity-radar"),

    # My tourism accounts (sidebar / profile widget)
    path("my-accounts/", MyTourismAccountsView.as_view(), name="tourism-my-accounts"),

    # Accept an invitation (token-based)
    path("accept-invite/", AcceptTourismInviteView.as_view(), name="tourism-accept-invite"),

    # Tourism account CRUD
    path("accounts/", TourismAccountListCreateView.as_view(), name="tourism-account-list"),
    path("accounts/<uuid:pk>/", TourismAccountDetailView.as_view(), name="tourism-account-detail"),

    # Members
    path("accounts/<uuid:account_id>/members/", TourismMemberListView.as_view(), name="tourism-member-list"),
    path("accounts/<uuid:account_id>/members/<int:member_id>/", TourismMemberDetailView.as_view(), name="tourism-member-detail"),

    # Invitations (email via Gmail / Resend – no Twilio / SMS)
    path("accounts/<uuid:account_id>/invite/", CreateTourismInviteView.as_view(), name="tourism-create-invite"),
    path("accounts/<uuid:account_id>/invites/", TourismInviteListView.as_view(), name="tourism-invite-list"),
    path("accounts/<uuid:account_id>/invites/<int:invite_id>/revoke/", RevokeTourismInviteView.as_view(), name="tourism-revoke-invite"),

    # Expenses
    path("accounts/<uuid:account_id>/expenses/", TourismExpenseListCreateView.as_view(), name="tourism-expense-list"),
    path("accounts/<uuid:account_id>/expenses/<int:expense_id>/", TourismExpenseDetailView.as_view(), name="tourism-expense-detail"),
]
