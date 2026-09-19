from django.core.management.base import BaseCommand
from apps.family.views import scrape_kalimati_prices
from django.core.cache import cache

class Command(BaseCommand):
    help = "Scrapes Kalimati market daily wholesale rates at 6:00 AM daily"

    def handle(self, *args, **options):
        self.stdout.write("Running morning 6:00 AM Kalimati scraper...")
        for lang in ("np", "en"):
            data = scrape_kalimati_prices(lang=lang, triggered_by="SCHEDULED")
            if data.get("success"):
                cache.set(f"kalimati_prices_cache_{lang}", data, 86400)
                self.stdout.write(self.style.SUCCESS(f"Successfully scraped {lang} prices: {data.get('total_items')} items"))
            else:
                self.stdout.write(self.style.ERROR(f"Failed to scrape {lang} prices: {data.get('error')}"))
