from django.core.management.base import BaseCommand
from apps.family.views import fetch_or_scrape_kalimati_prices

class Command(BaseCommand):
    help = "Scrapes Kalimati market daily wholesale rates at 6:00 AM daily"

    def handle(self, *args, **options):
        self.stdout.write("Running morning 6:00 AM Kalimati scraper...")
        for lang in ("np", "en"):
            data = fetch_or_scrape_kalimati_prices(lang=lang, force=True, triggered_by="SCHEDULED")
            if data.get("success"):
                self.stdout.write(self.style.SUCCESS(f"Successfully scraped {lang} prices: {data.get('total_items')} items (As of: {data.get('as_of_date')}, Scraped at: {data.get('scraped_at_formatted')})"))
            else:
                self.stdout.write(self.style.ERROR(f"Failed to scrape {lang} prices: {data.get('error')}"))

