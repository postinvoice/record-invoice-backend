from django.urls import path
from apps.friends.views import (
    FriendGroupView,
    FriendMemberView,
    FriendExpenseView,
    FriendSettlementView,
    FriendZoneSummaryView,
    FriendInvitationView,
    FriendInvitationAcceptView,
)

urlpatterns = [
    path("summary/", FriendZoneSummaryView.as_view()),
    path("groups/", FriendGroupView.as_view()),
    path("groups/<int:id>/", FriendGroupView.as_view()),
    path("invitations/", FriendInvitationView.as_view()),
    path("invitations/accept/", FriendInvitationAcceptView.as_view()),
    path("members/", FriendMemberView.as_view()),
    path("members/<int:id>/", FriendMemberView.as_view()),
    path("expenses/", FriendExpenseView.as_view()),
    path("expenses/<int:id>/", FriendExpenseView.as_view()),
    path("settlements/", FriendSettlementView.as_view()),
    path("settlements/<int:id>/", FriendSettlementView.as_view()),
]
