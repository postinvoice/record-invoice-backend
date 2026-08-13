from django.urls import path
from apps.account.views import (
    UserRegistrationView,
    UserLoginView,
    UserProfileView,
    UserChangePasswordView,
    SendResetPasswordEmailView,
    UserPasswordResetView,
    VerifyOtpView,
    NewPasswordView,
    SendOtpView,
    SendResetPasswordOtpView,
    UserLogoutView,
    CustomRefreshTokenView,
    reset_profile,
    CheckPasswordView,
    DraftView,
    GrowthMetricsAPIView,
    NetSummaryAPIView,
)
# from .views import UserProfileView


urlpatterns = [
    path("register/", UserRegistrationView.as_view()),
    path("login/", UserLoginView.as_view()),
    path("refresh/", CustomRefreshTokenView.as_view()),
    path("logout/", UserLogoutView.as_view()),
    path("send-otp/", SendOtpView.as_view()),
    path("check-password/", CheckPasswordView.as_view()),
    path("send-reset-password-otp/", SendResetPasswordOtpView.as_view()),
    path("new-password/", NewPasswordView.as_view()),
    path("verify-otp/", VerifyOtpView.as_view(), name="verify-otp"),
    path("whoami/", UserProfileView.as_view()),
    path("profile/", UserProfileView.as_view(), name="user-profile"),
    path("change-password/", UserChangePasswordView.as_view()),
    path("sendresetpasswordemail/", SendResetPasswordEmailView.as_view()),
    path("resetpassword/<uid>/<token>/", UserPasswordResetView.as_view()),
    path("reset-profile/", reset_profile),
    path("drafts/", DraftView.as_view(), name="drafts"),
    path("growth-metrics/", GrowthMetricsAPIView.as_view(), name="growth-metrics"),
    path("net-summary/", NetSummaryAPIView.as_view(), name="net-summary"),
]
