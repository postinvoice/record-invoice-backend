from decimal import Decimal
from datetime import date
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status

from apps.account.models import Organization
from apps.organization.finance.models import AssetCategory, FixedAsset, AssetDepreciation, Party

User = get_user_model()


class FixedAssetAPITestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="assetuser",
            email="assetuser@example.com",
            password="Password123!",
        )
        self.organization = Organization.objects.create(
            name="Asset Org",
            user=self.user,
        )
        self.user.active_organization = self.organization
        self.user.save()

        self.client.force_authenticate(user=self.user)

        self.category = AssetCategory.objects.create(
            user=self.user,
            organization=self.organization,
            name="IT Equipment",
            code="IT",
            depreciation_method="straight_line",
            default_useful_life_years=5,
        )

        self.party = Party.objects.create(
            user=self.user,
            organization=self.organization,
            name="Tech Supplier Inc",
            is_supplier=True,
        )

    def test_create_asset_category(self):
        url = "/api/finance/asset-categories/"
        data = {
            "name": "Vehicles",
            "code": "VEH",
            "description": "Company vehicles",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 8,
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Vehicles")

    def test_list_asset_categories(self):
        url = "/api/finance/asset-categories/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "IT Equipment")

    def test_create_fixed_asset(self):
        url = "/api/finance/assets/"
        data = {
            "name": "MacBook Pro M3",
            "asset_code": "AST-001",
            "category": self.category.id,
            "party": self.party.id,
            "purchase_date": "2025-01-01",
            "purchase_cost": "250000.00",
            "salvage_value": "50000.00",
            "useful_life_years": "5.00",
            "depreciation_method": "straight_line",
            "location": "Main Office",
            "assigned_to": "IT Dept",
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "MacBook Pro M3")
        self.assertEqual(Decimal(response.data["purchase_cost"]), Decimal("250000.00"))

    def test_get_fixed_asset_detail_and_summary(self):
        asset = FixedAsset.objects.create(
            user=self.user,
            organization=self.organization,
            category=self.category,
            party=self.party,
            name="Dell Server",
            asset_code="AST-002",
            purchase_date=date(2025, 1, 1),
            purchase_cost=Decimal("500000.00"),
            salvage_value=Decimal("50000.00"),
            useful_life_years=Decimal("5.00"),
            depreciation_method="straight_line",
        )

        detail_url = f"/api/finance/assets/{asset.id}/"
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Dell Server")

        summary_url = "/api/finance/assets/summary/"
        summary_resp = self.client.get(summary_url)
        self.assertEqual(summary_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(summary_resp.data["total_assets_count"], 1)
        self.assertEqual(Decimal(str(summary_resp.data["total_original_cost"])), Decimal("500000.00"))

    def test_record_depreciation(self):
        asset = FixedAsset.objects.create(
            user=self.user,
            organization=self.organization,
            category=self.category,
            name="Office Generator",
            purchase_date=date(2025, 1, 1),
            purchase_cost=Decimal("100000.00"),
            salvage_value=Decimal("10000.00"),
            useful_life_years=Decimal("5.00"),
            depreciation_method="straight_line",
        )

        url = f"/api/finance/assets/{asset.id}/depreciations/"
        data = {
            "period_date": "2025-12-31",
            "fiscal_year": "2081/2082",
            "depreciation_amount": "18000.00",
            "notes": "Year 1 depreciation",
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Decimal(response.data["depreciation"]["depreciation_amount"]), Decimal("18000.00"))

        # Re-query asset book value
        asset.refresh_from_db()
        self.assertEqual(asset.accumulated_depreciation, Decimal("18000.00"))
        self.assertEqual(asset.current_book_value, Decimal("82000.00"))
