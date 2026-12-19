from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.account.models import Organization, OrganizationMember, User
from apps.core.cache import bump_cache_version, make_versioned_key, safe_cache_get, safe_cache_set
from apps.core.throttling import DefaultUserTokenThrottle, LoginRateThrottle, VerifyOtpRateThrottle


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class RedisRateLimitingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="ratelimit_user",
            email="ratelimit@example.com",
            password="StrongPassword123!",
            name="Rate Limit User",
            is_varified=True,
        )
        self.client = APIClient()

    def test_verify_otp_rate_limited_after_5_attempts_and_across_ips(self):
        # 5 attempts allowed (may return 400/404 for wrong OTP, NOT 429)
        for i in range(5):
            res = self.client.post(
                "/api/auth/verify-otp/",
                {"email": "ratelimit@example.com", "otp": f"100{i}"},
                format="json",
                REMOTE_ADDR="10.0.0.1",
            )
            self.assertNotEqual(res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # 6th attempt from same IP -> 429
        res6 = self.client.post(
            "/api/auth/verify-otp/",
            {"email": "ratelimit@example.com", "otp": "9999"},
            format="json",
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(res6.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Distributed attack from a DIFFERENT IP against the same email -> STILL 429
        res_other_ip = self.client.post(
            "/api/auth/verify-otp/",
            {"email": "ratelimit@example.com", "otp": "8888"},
            format="json",
            REMOTE_ADDR="10.0.0.99",
        )
        self.assertEqual(res_other_ip.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_login_rate_limited_after_10_attempts(self):
        for i in range(10):
            res = self.client.post(
                "/api/auth/login/",
                {"username": "ratelimit_user", "password": f"wrongpass{i}"},
                format="json",
                REMOTE_ADDR="10.0.0.2",
            )
            self.assertNotEqual(res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # 11th attempt -> 429
        res11 = self.client.post(
            "/api/auth/login/",
            {"username": "ratelimit_user", "password": "wrongpass10"},
            format="json",
            REMOTE_ADDR="10.0.0.2",
        )
        self.assertEqual(res11.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_send_otp_rate_limited_per_authenticated_user(self):
        self.client.force_authenticate(user=self.user)
        for _ in range(3):
            res = self.client.post("/api/auth/send-otp/", {}, format="json")
            self.assertNotEqual(res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        res4 = self.client.post("/api/auth/send-otp/", {}, format="json")
        self.assertEqual(res4.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_user_token_throttle_keys_by_user_id_when_authenticated(self):
        from rest_framework.test import APIRequestFactory

        rf = APIRequestFactory()
        req = rf.get("/api/sales/products/", HTTP_AUTHORIZATION="Bearer token-abc")
        req.user = self.user
        throttle = DefaultUserTokenThrottle()
        key = throttle.get_cache_key(req, view=None)
        self.assertIn(f"user:{self.user.pk}", key)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class RedisVersionedCachingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="cache_user",
            email="cache@example.com",
            password="StrongPassword123!",
            name="Cache User",
            is_varified=True,
        )
        self.org = Organization.objects.create(
            user=self.user,
            created_by=self.user,
            name="Cache Org",
            email="cacheorg@example.com",
            is_default=True,
            is_varified=True,
        )
        OrganizationMember.objects.create(organization=self.org, user=self.user, role="OWNER")
        self.user.active_organization = self.org
        self.user.save(update_fields=["active_organization"])
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_versioned_cache_bump_invalidates_immediately(self):
        k1 = make_versioned_key("demo", "org:1")
        safe_cache_set(k1, {"value": 1}, timeout=60)
        self.assertEqual(safe_cache_get(k1), {"value": 1})

        bump_cache_version("demo", "org:1")
        k2 = make_versioned_key("demo", "org:1")
        self.assertNotEqual(k1, k2)
        self.assertIsNone(safe_cache_get(k2))

    def test_product_list_cache_invalidated_on_patch(self):
        from apps.organization.sales.models import Product

        prod = Product.objects.create(
            user=self.user,
            organization=self.org,
            name="Cached Widget",
            rate=250.0,
            is_vatable=False,
        )

        # First GET populates cache
        res1 = self.client.get("/api/sales/products/")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertFalse(res1.data[0]["is_vatable"])

        # PATCH invalidates cache
        patch_res = self.client.patch(
            f"/api/sales/products/{prod.id}/",
            {"is_vatable": True},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)

        # Next GET must reflect updated value (not stale cache)
        res2 = self.client.get("/api/sales/products/")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertTrue(res2.data[0]["is_vatable"])
