"""
Management command to fetch POIs across Nepal from OpenStreetMap Overpass API
and populate the TourismPlace database.
"""

from django.core.management.base import BaseCommand
from apps.tourism.osm_sync import sync_all_nepal_hubs_to_db, sync_osm_places_to_db
from apps.tourism.models import TourismPlace
from django.db.models import Count


class Command(BaseCommand):
    help = "Fetch real ATMs, Banks, Hospitals, Pharmacies, Police, Fuel, Hotels, Restaurants from OSM into TourismPlace DB"

    def add_arguments(self, parser):
        parser.add_argument(
            "--hub",
            type=str,
            help="Specific hub name or all",
            default="all"
        )
        parser.add_argument(
            "--limit",
            type=int,
            help="Limit per hub",
            default=600
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Starting OpenStreetMap POI Sync for Nepal..."))
        
        hub = options.get("hub", "all")
        limit = options.get("limit", 600)

        if hub == "all":
            result = sync_all_nepal_hubs_to_db(limit_per_hub=limit)
            self.stdout.write(self.style.SUCCESS(
                f"Sync completed! New created: {result.get('total_new_created')}, "
                f"Updated: {result.get('total_updated')}, "
                f"Total in DB: {result.get('total_places_in_db')}"
            ))
        else:
            result = sync_osm_places_to_db(limit=limit)
            self.stdout.write(self.style.SUCCESS(f"Single sync completed: {result}"))

        self.stdout.write(self.style.NOTICE("\nCurrent DB Place Type Breakdown:"))
        for item in TourismPlace.objects.values("place_type").annotate(count=Count("id")).order_by("-count"):
            self.stdout.write(f"  - {item['place_type']}: {item['count']}")
