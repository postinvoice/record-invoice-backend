from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.account.models import Organization, OrganizationMember, User
from apps.organization.restaurant.models import (
    KitchenOrder,
    MenuCategory,
    MenuItem,
    RestaurantTable,
    TableSession,
)
from apps.organization.sales.models import Invoice, Payment


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class RestaurantEndToEndTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(
            username="rest_owner",
            email="rest@example.com",
            password="StrongPassword123!",
            name="Restaurant Owner",
            is_varified=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.anon_client = APIClient()

        # Create a RESTAURANT organization via API
        org_res = self.client.post(
            "/api/organizations/",
            {
                "name": "Himalayan Cafe",
                "organization_name": "Himalayan Cafe Pvt Ltd",
                "business_category": "Restaurant / Cafe",
                "system_type": "RESTAURANT",
            },
            format="json",
        )
        self.assertEqual(org_res.status_code, status.HTTP_201_CREATED, org_res.data)
        self.assertEqual(org_res.data["system_type"], "RESTAURANT")
        self.org = Organization.objects.get(pk=org_res.data["id"])
        self.client.credentials(HTTP_X_ORGANIZATION_ID=str(self.org.id))

    def test_full_qr_order_to_invoice_checkout_flow(self):
        # 1. Create table
        t_res = self.client.post(
            "/api/restaurant/tables/",
            {"name": "Table 5", "area": "Rooftop", "capacity": 4},
            format="json",
        )
        self.assertEqual(t_res.status_code, status.HTTP_201_CREATED, t_res.data)
        table_id = t_res.data["id"]
        qr_token = t_res.data["qr_token"]
        self.assertTrue(qr_token.startswith("tbl_"))

        # 2. Create menu category + 2 items (1 vatable 13%, 1 PAN-only)
        cat_res = self.client.post(
            "/api/restaurant/categories/",
            {"name": "Mo:Mo & Drinks"},
            format="json",
        )
        self.assertEqual(cat_res.status_code, status.HTTP_201_CREATED)
        cat_id = cat_res.data["id"]

        sample_photo = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="
        momo_res = self.client.post(
            "/api/restaurant/menu-items/",
            {
                "category": cat_id,
                "item_code": "m01",
                "name": "Steam Buff Mo:Mo",
                "price": 250.0,
                "is_vatable": True,
                "vat_rate": 13.0,
                "is_veg": False,
                "image_url": sample_photo,
            },
            format="json",
        )
        self.assertEqual(momo_res.status_code, status.HTTP_201_CREATED, momo_res.data)
        self.assertEqual(momo_res.data["item_code"], "M01")
        self.assertEqual(momo_res.data["image_url"], sample_photo)
        momo_id = momo_res.data["id"]
        self.assertIsNotNone(momo_res.data["product"])

        # Duplicate item_code within same org must be rejected
        dup_code_res = self.client.post(
            "/api/restaurant/menu-items/",
            {
                "category": cat_id,
                "item_code": "M01",
                "name": "Duplicate Code Mo:Mo",
                "price": 200.0,
            },
            format="json",
        )
        self.assertEqual(dup_code_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Unsafe SVG data URL must be rejected
        bad_svg_res = self.client.post(
            "/api/restaurant/menu-items/",
            {
                "category": cat_id,
                "name": "Bad Item",
                "price": 100.0,
                "image_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
            },
            format="json",
        )
        self.assertEqual(bad_svg_res.status_code, status.HTTP_400_BAD_REQUEST)

        tea_res = self.client.post(
            "/api/restaurant/menu-items/",
            {
                "category": cat_id,
                "name": "Milk Tea",
                "price": 50.0,
                "is_vatable": False,
                "is_veg": True,
            },
            format="json",
        )
        self.assertEqual(tea_res.status_code, status.HTTP_201_CREATED)
        tea_id = tea_res.data["id"]

        # 3. Guest scans Table 5 QR (unauthenticated) -> sees menu with dish photo
        pub_menu = self.anon_client.get(f"/api/restaurant/public/table/{qr_token}/")
        self.assertEqual(pub_menu.status_code, status.HTTP_200_OK, pub_menu.data)
        self.assertEqual(pub_menu.data["table"]["name"], "Table 5")
        self.assertEqual(len(pub_menu.data["items"]), 2)
        momo_public = next(i for i in pub_menu.data["items"] if i["id"] == momo_id)
        self.assertEqual(momo_public["item_code"], "M01")
        self.assertEqual(momo_public["image_url"], sample_photo)
        self.assertIsNone(pub_menu.data["active_session"])

        # 4. Guest places order from Table 5 (2x Mo:Mo = 500 + 13% VAT 65; 2x Tea = 100 + 0% VAT)
        order_res = self.anon_client.post(
            f"/api/restaurant/public/table/{qr_token}/order/",
            {
                "customer_name": "Bipin",
                "notes": "Less spicy",
                "items": [
                    {"menu_item": momo_id, "quantity": 2},
                    {"menu_item": tea_id, "quantity": 2},
                ],
            },
            format="json",
        )
        self.assertEqual(order_res.status_code, status.HTTP_201_CREATED, order_res.data)
        kot_id = order_res.data["order"]["id"]
        self.assertEqual(order_res.data["order"]["status"], "PENDING")
        self.assertEqual(order_res.data["active_session"]["totals"]["sub_total"], 600.0)
        self.assertEqual(order_res.data["active_session"]["totals"]["vat_amount"], 65.0)
        self.assertEqual(order_res.data["active_session"]["totals"]["total_amount"], 665.0)

        # 5. Staff confirms -> prepares -> serves KOT
        for next_status in ("CONFIRMED", "PREPARING", "READY", "SERVED"):
            st_res = self.client.patch(
                f"/api/restaurant/orders/{kot_id}/status/",
                {"status": next_status},
                format="json",
            )
            self.assertEqual(st_res.status_code, status.HTTP_200_OK)
            self.assertEqual(st_res.data["status"], next_status)

        # 6. Guest requests bill
        bill_req = self.anon_client.post(f"/api/restaurant/public/table/{qr_token}/request-bill/")
        self.assertEqual(bill_req.status_code, status.HTTP_200_OK)
        self.assertEqual(RestaurantTable.objects.get(pk=table_id).status, "BILL_REQUESTED")

        # 7. Staff checks out Table 5 -> generates real sales.Invoice + Payment and frees table
        checkout_res = self.client.post(
            f"/api/restaurant/tables/{table_id}/checkout/",
            {"payment_method": "ESEWA", "payment_status": "PAID"},
            format="json",
        )
        self.assertEqual(checkout_res.status_code, status.HTTP_201_CREATED, checkout_res.data)
        self.assertEqual(checkout_res.data["sub_total"], 600.0)
        self.assertEqual(checkout_res.data["vat_amount"], 65.0)
        self.assertEqual(checkout_res.data["total_amount"], 665.0)

        inv = Invoice.objects.get(pk=checkout_res.data["invoice_id"])
        self.assertEqual(inv.organization_id, self.org.id)
        self.assertEqual(inv.total_amount, 665.0)
        self.assertEqual(inv.vat_amount, 65.0)
        self.assertTrue(inv.is_vat_invoice)
        self.assertEqual(inv.invoice_status, "PAID")
        self.assertEqual(inv.products.count(), 2)
        self.assertEqual(Payment.objects.filter(invoice=inv, amount_paid=665.0).count(), 1)

        # Table is AVAILABLE again and next guest sees a clean empty session
        self.assertEqual(RestaurantTable.objects.get(pk=table_id).status, "AVAILABLE")
        next_guest = self.anon_client.get(f"/api/restaurant/public/table/{qr_token}/")
        self.assertIsNone(next_guest.data["active_session"])

        # 8. Dashboard reflects today's sales
        dash = self.client.get("/api/restaurant/dashboard/")
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.data["today_sales"], 665.0)
        self.assertEqual(dash.data["today_bills"], 1)
        self.assertEqual(dash.data["table_counts"]["available"], 1)

        # 9. Clicking a menu item increments enroll_count and surfaces it in Quick Menu
        click_res = self.anon_client.post(f"/api/restaurant/public/table/{qr_token}/item/{momo_id}/click/")
        self.assertEqual(click_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(click_res.data["enroll_count"], 3)  # 2 ordered + 1 click
        refreshed_menu = self.anon_client.get(f"/api/restaurant/public/table/{qr_token}/")
        self.assertEqual(refreshed_menu.data["quick_menu"][0]["id"], momo_id)

    def test_public_qr_order_throttling_and_dedup(self):
        from django.core.cache import caches
        from django.test import override_settings

        t_res = self.client.post(
            "/api/restaurant/tables/",
            {"name": "Table 9", "area": "Hall", "capacity": 4},
            format="json",
        )
        qr_token = t_res.data["qr_token"]
        item_res = self.client.post(
            "/api/restaurant/menu-items/",
            {"item_code": "101", "name": "Aata Veg Mo:Mo", "price": 180.0, "is_veg": True},
            format="json",
        )
        self.assertEqual(item_res.status_code, status.HTTP_201_CREATED)
        item_id = item_res.data["id"]

        with override_settings(
            CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
        ):
            from apps.organization.restaurant import views as restaurant_views

            locmem = caches["default"]
            locmem.clear()
            orig_burst_cache = restaurant_views.PublicQrOrderBurstThrottle.cache
            orig_hourly_cache = restaurant_views.PublicQrOrderHourlyThrottle.cache
            restaurant_views.PublicQrOrderBurstThrottle.cache = locmem
            restaurant_views.PublicQrOrderHourlyThrottle.cache = locmem
            try:
                # 1st order succeeds
                r1 = self.anon_client.post(
                    f"/api/restaurant/public/table/{qr_token}/order/",
                    {"items": [{"menu_item": item_id, "quantity": 1}]},
                    format="json",
                )
                self.assertEqual(r1.status_code, status.HTTP_201_CREATED, r1.data)

                # Immediate duplicate order is rejected with 429
                r_dup = self.anon_client.post(
                    f"/api/restaurant/public/table/{qr_token}/order/",
                    {"items": [{"menu_item": item_id, "quantity": 1}]},
                    format="json",
                )
                self.assertEqual(r_dup.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

                # 2nd distinct order succeeds, 3rd distinct hits burst limit (since r_dup counted against burst)
                r2 = self.anon_client.post(
                    f"/api/restaurant/public/table/{qr_token}/order/",
                    {"items": [{"menu_item": item_id, "quantity": 2}]},
                    format="json",
                )
                self.assertEqual(r2.status_code, status.HTTP_201_CREATED, r2.data)
                r3 = self.anon_client.post(
                    f"/api/restaurant/public/table/{qr_token}/order/",
                    {"items": [{"menu_item": item_id, "quantity": 3}]},
                    format="json",
                )
                self.assertEqual(r3.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
            finally:
                restaurant_views.PublicQrOrderBurstThrottle.cache = orig_burst_cache
                restaurant_views.PublicQrOrderHourlyThrottle.cache = orig_hourly_cache

    def test_waiter_role_close_order_and_new_customer_session_isolation(self):
        from apps.account.models import OrganizationMember

        # Create Table 1 & dish as Owner
        t_res = self.client.post(
            "/api/restaurant/tables/",
            {"name": "Table 1", "area": "Main", "capacity": 4},
            format="json",
        )
        table_id = t_res.data["id"]
        qr_token = t_res.data["qr_token"]
        item_res = self.client.post(
            "/api/restaurant/menu-items/",
            {"item_code": "101", "name": "Aata Veg Mo:Mo", "price": 180.0, "is_veg": True},
            format="json",
        )
        item_id = item_res.data["id"]

        # Create a WAITER user in the same restaurant organization
        waiter = User.objects.create_user(
            username="waiter1",
            email="waiter1@test.com",
            name="Waiter One",
            password="Password123!",
        )
        OrganizationMember.objects.create(organization=self.org, user=waiter, role="WAITER")
        waiter_client = APIClient()
        waiter_client.force_authenticate(user=waiter)
        waiter_client.credentials(HTTP_X_ORGANIZATION_ID=str(self.org.id))

        # Waiter cannot create/modify menu items or tables (403)
        denied = waiter_client.post(
            "/api/restaurant/menu-items/",
            {"name": "Unauthorized Dish", "price": 100.0},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        # Customer 1 orders from Table 1 QR
        c1_order = self.anon_client.post(
            f"/api/restaurant/public/table/{qr_token}/order/",
            {"customer_name": "Customer 1", "items": [{"menu_item": item_id, "quantity": 2}]},
            format="json",
        )
        self.assertEqual(c1_order.status_code, status.HTTP_201_CREATED)
        c1_session_code = c1_order.data["active_session"]["session_code"]

        # Waiter closes Table 1 order -> Customer 1's session is locked & closed
        close_res = waiter_client.post(f"/api/restaurant/tables/{table_id}/close-session/")
        self.assertEqual(close_res.status_code, status.HTTP_200_OK, close_res.data)
        self.assertEqual(close_res.data["table"]["status"], "AVAILABLE")
        self.assertIn(c1_session_code, close_res.data["closed_sessions"])

        # Waiter clicks "New Customer in Table 1" -> brand-new isolated session opens
        new_cust = waiter_client.post(f"/api/restaurant/tables/{table_id}/new-customer/")
        self.assertEqual(new_cust.status_code, status.HTTP_201_CREATED, new_cust.data)
        c2_session_code = new_cust.data["session"]["session_code"]
        self.assertNotEqual(c1_session_code, c2_session_code)
        self.assertEqual(new_cust.data["session"]["totals"]["item_count"], 0)
        self.assertEqual(new_cust.data["table"]["status"], "OCCUPIED")

        # Customer 2 scans Table 1 QR -> sees ONLY their clean new session (0 orders from Customer 1)
        pub_c2 = self.anon_client.get(f"/api/restaurant/public/table/{qr_token}/")
        self.assertEqual(pub_c2.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_c2.data["active_session"]["session_code"], c2_session_code)
        self.assertEqual(pub_c2.data["active_session"]["totals"]["item_count"], 0)

        # Waiter marks Table 1 as UNAVAILABLE -> public QR order is blocked
        unavail = waiter_client.post(
            f"/api/restaurant/tables/{table_id}/status/",
            {"status": "UNAVAILABLE"},
            format="json",
        )
        self.assertEqual(unavail.status_code, status.HTTP_200_OK)
        self.assertEqual(unavail.data["table"]["status"], "UNAVAILABLE")
        blocked_order = self.anon_client.post(
            f"/api/restaurant/public/table/{qr_token}/order/",
            {"items": [{"menu_item": item_id, "quantity": 1}]},
            format="json",
        )
        self.assertEqual(blocked_order.status_code, status.HTTP_400_BAD_REQUEST)

    def test_staff_announcements_read_receipts_and_meeting_poll(self):
        from apps.account.models import OrganizationMember

        emp = User.objects.create_user(
            username="staff_john_team",
            email="emp@test.com",
            name="Ramesh Waiter",
            password="Password123!",
        )
        OrganizationMember.objects.create(organization=self.org, user=emp, role="WAITER")
        emp_client = APIClient()
        emp_client.force_authenticate(user=emp)
        emp_client.credentials(HTTP_X_ORGANIZATION_ID=str(self.org.id))

        # 1. Manager sends targeted one-way notice to specific employee
        notice_res = self.client.post(
            "/api/hrm/announcements/",
            {
                "title": "Call Manager John",
                "message": "Call me, I am Manager John.",
                "announcement_type": "NOTICE",
                "target_all": False,
                "recipient_ids": [emp.id],
            },
            format="json",
        )
        self.assertEqual(notice_res.status_code, status.HTTP_201_CREATED, notice_res.data)
        notice_id = notice_res.data["id"]
        self.assertEqual(notice_res.data["read_count"], 0)

        # Employee cannot create announcements (403)
        emp_create = emp_client.post(
            "/api/hrm/announcements/",
            {"title": "Nope", "message": "Not allowed"},
            format="json",
        )
        self.assertEqual(emp_create.status_code, status.HTTP_403_FORBIDDEN)

        # Employee marks notice as read -> Manager immediately sees read_count = 1
        mark_res = emp_client.post(f"/api/hrm/announcements/{notice_id}/mark-read/")
        self.assertEqual(mark_res.status_code, status.HTTP_200_OK)
        self.assertTrue(mark_res.data["receipt"]["is_read"])

        mgr_list = self.client.get("/api/hrm/announcements/")
        self.assertEqual(mgr_list.status_code, status.HTTP_200_OK)
        notice_item = next(a for a in mgr_list.data["announcements"] if a["id"] == notice_id)
        self.assertEqual(notice_item["read_count"], 1)

        # 2. Manager posts a Meeting Poll ("Meeting at 4 PM")
        poll_res = self.client.post(
            "/api/hrm/announcements/",
            {
                "title": "Team Meeting at 4 PM",
                "message": "Please confirm availability for the 4 PM meeting.",
                "announcement_type": "POLL",
                "event_time": "Today 4:00 PM",
                "target_all": True,
            },
            format="json",
        )
        self.assertEqual(poll_res.status_code, status.HTTP_201_CREATED, poll_res.data)
        poll_id = poll_res.data["id"]

        # Employee responds "15 mins late" with short note (auto-marks as read)
        resp_res = emp_client.post(
            f"/api/hrm/announcements/{poll_id}/respond/",
            {"response_option": "15 mins late", "response_note": "Finishing delivery, 15 mins late"},
            format="json",
        )
        self.assertEqual(resp_res.status_code, status.HTTP_200_OK, resp_res.data)
        self.assertTrue(resp_res.data["receipt"]["is_read"])
        self.assertEqual(resp_res.data["receipt"]["response_option"], "15 mins late")

        mgr_after = self.client.get("/api/hrm/announcements/")
        poll_item = next(a for a in mgr_after.data["announcements"] if a["id"] == poll_id)
        self.assertEqual(poll_item["poll_tally"]["15 mins late"], 1)
        self.assertEqual(poll_item["read_count"], 1)

    def test_permanent_table_qr_and_prep_time_defaults_zero(self):
        t_res = self.client.post(
            "/api/restaurant/tables/",
            {"name": "Table QR Lock", "area": "Garden", "capacity": 4},
            format="json",
        )
        self.assertEqual(t_res.status_code, status.HTTP_201_CREATED)
        table_id = t_res.data["id"]
        original_token = t_res.data["qr_token"]

        # Regenerating QR must be forbidden and keep token unchanged
        regen_res = self.client.post(f"/api/restaurant/tables/{table_id}/regenerate-qr/")
        self.assertEqual(regen_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(RestaurantTable.objects.get(pk=table_id).qr_token, original_token)

        # New dish without prep_time_mins must default to 0 (never random 15)
        item_res = self.client.post(
            "/api/restaurant/menu-items/",
            {"name": "Plain Coffee", "price": 120.0},
            format="json",
        )
        self.assertEqual(item_res.status_code, status.HTTP_201_CREATED, item_res.data)
        self.assertEqual(item_res.data["prep_time_mins"], 0)
        item_id = item_res.data["id"]

        # Admin can update prep_time_mins and clear back to 0
        upd = self.client.patch(
            f"/api/restaurant/menu-items/{item_id}/",
            {"prep_time_mins": 12},
            format="json",
        )
        self.assertEqual(upd.status_code, status.HTTP_200_OK)
        self.assertEqual(upd.data["prep_time_mins"], 12)

        cleared = self.client.patch(
            f"/api/restaurant/menu-items/{item_id}/",
            {"prep_time_mins": 0},
            format="json",
        )
        self.assertEqual(cleared.status_code, status.HTTP_200_OK)
        self.assertEqual(cleared.data["prep_time_mins"], 0)

    def test_public_call_and_eta_service_requests(self):
        t_res = self.client.post(
            "/api/restaurant/tables/",
            {"name": "Table 9", "area": "Main Hall", "capacity": 4},
            format="json",
        )
        self.assertEqual(t_res.status_code, status.HTTP_201_CREATED)
        table_id = t_res.data["id"]
        qr_token = t_res.data["qr_token"]

        # Unauthenticated guest calls staff with optional message
        call_res = self.anon_client.post(
            f"/api/restaurant/public/table/{qr_token}/service-request/",
            {"request_type": "CALL_WAITER", "message": "Need water and extra spoon"},
            format="json",
        )
        self.assertEqual(call_res.status_code, status.HTTP_201_CREATED, call_res.data)
        req_id = call_res.data["request"]["id"]
        self.assertEqual(call_res.data["request"]["table_name"], "Table 9")
        self.assertEqual(call_res.data["request"]["status"], "OPEN")

        # Staff lists open service requests
        staff_list = self.client.get("/api/restaurant/service-requests/")
        self.assertEqual(staff_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(staff_list.data), 1)
        self.assertEqual(staff_list.data[0]["id"], req_id)

        # Staff replies with ETA and acknowledges
        reply_res = self.client.patch(
            f"/api/restaurant/service-requests/{req_id}/",
            {"status": "ACKNOWLEDGED", "eta_mins": 10, "staff_reply": "On the way!"},
            format="json",
        )
        self.assertEqual(reply_res.status_code, status.HTTP_200_OK, reply_res.data)
        self.assertEqual(reply_res.data["eta_mins"], 10)
        self.assertEqual(reply_res.data["staff_reply"], "On the way!")

        # Guest sees the updated status and ETA
        guest_list = self.anon_client.get(
            f"/api/restaurant/public/table/{qr_token}/service-request/"
        )
        self.assertEqual(guest_list.status_code, status.HTTP_200_OK)
        self.assertEqual(guest_list.data[0]["status"], "ACKNOWLEDGED")
        self.assertEqual(guest_list.data[0]["eta_mins"], 10)

        # Closing table session resolves open calls for that table
        close_res = self.client.post(f"/api/restaurant/tables/{table_id}/close-session/")
        self.assertEqual(close_res.status_code, status.HTTP_200_OK)
        after_close = self.client.get("/api/restaurant/service-requests/?status=OPEN,ACKNOWLEDGED")
        self.assertEqual(after_close.status_code, status.HTTP_200_OK)
        self.assertEqual(len(after_close.data), 0)

    def test_live_events_ping_delivers_bell_and_order_alerts(self):
        t_res = self.client.post(
            "/api/restaurant/tables/",
            {"name": "Table 7", "area": "Garden", "capacity": 4},
            format="json",
        )
        qr_token = t_res.data["qr_token"]
        item_res = self.client.post(
            "/api/restaurant/menu-items/",
            {"item_code": "M07", "name": "C. Mo:Mo", "price": 220.0},
            format="json",
        )
        item_id = item_res.data["id"]

        # Baseline ping
        p0 = self.client.get("/api/restaurant/events/ping/?since=0")
        self.assertEqual(p0.status_code, status.HTTP_200_OK)
        v0 = p0.data["version"]

        # Guest places an order + rings the waiter bell
        self.anon_client.post(
            f"/api/restaurant/public/table/{qr_token}/order/",
            {"items": [{"menu_item": item_id, "quantity": 1}]},
            format="json",
        )
        self.anon_client.post(
            f"/api/restaurant/public/table/{qr_token}/service-request/",
            {"request_type": "CALL_WAITER", "message": "Need water please"},
            format="json",
        )

        p1 = self.client.get(f"/api/restaurant/events/ping/?since={v0}")
        self.assertEqual(p1.status_code, status.HTTP_200_OK)
        self.assertGreater(p1.data["version"], v0)
        types = [e["type"] for e in p1.data["events"]]
        self.assertIn("NEW_ORDER", types)
        self.assertIn("SERVICE_BELL", types)
