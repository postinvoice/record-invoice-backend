"""
apps/tourism/tasks.py

Celery periodic background tasks & weekly cron runner to scrape and update Nepal trek routes,
hotels, teahouses, and destinations.
"""

import logging
from celery import shared_task
from .scraper import sync_scraped_hotels_to_db, sync_scraped_routes_to_db

logger = logging.getLogger(__name__)


@shared_task(name="tourism.tasks.sync_scraped_hotels_task")
def sync_scraped_hotels_task():
    """
    Periodic background task for hotel synchronization.
    """
    logger.info("Starting scheduled hotel scraper background task...")
    try:
        hotel_res = sync_scraped_hotels_to_db()
        route_res = sync_scraped_routes_to_db()
        logger.info(f"Sync task completed successfully: Hotels={hotel_res}, Routes={route_res}")
        return {"hotels": hotel_res, "routes": route_res}
    except Exception as e:
        logger.error(f"Hotel scraper background task failed: {e}", exc_info=True)
        return {"error": str(e)}


@shared_task(name="tourism.tasks.weekly_hotel_and_route_sync_task")
def weekly_hotel_and_route_sync_task():
    """
    Weekly cron task to scrape & sync dynamic trek routes, places, contact numbers,
    and refresh Redis cache.
    """
    logger.info("Executing weekly cron sync for Nepal trek routes and hotel places...")
    route_res = sync_scraped_routes_to_db()
    hotel_res = sync_scraped_hotels_to_db()
    return {"status": "weekly_sync_complete", "routes": route_res, "hotels": hotel_res}
