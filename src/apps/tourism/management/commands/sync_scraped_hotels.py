from django.core.management.base import BaseCommand
from apps.tourism.scraper import sync_scraped_hotels_to_db

class Command(BaseCommand):
    help = "Scrape and update Nepal hotels, teahouses, and trekking destinations into database and Redis cache."

    def handle(self, *args, **options):
        self.stdout.write("Starting hotel & teahouse sync from scraper...")
        res = sync_scraped_hotels_to_db()
        self.stdout.write(self.style.SUCCESS(f"Successfully synced: {res}"))
