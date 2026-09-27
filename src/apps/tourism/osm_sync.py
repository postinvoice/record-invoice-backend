"""
apps/tourism/osm_sync.py
OpenStreetMap Overpass API client and database sync service.
Fetches POIs (hospitals, banks, ATMs, pharmacies, police, fuel, hotels, restaurants),
persists them into PostgreSQL (TourismPlace), and invalidates Redis cache.
"""

import time
import math
import logging
import requests
from typing import List, Dict, Any, Optional
from django.core.cache import cache
from .models import TourismPlace, TourismPlaceType

logger = logging.getLogger(__name__)

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

CATEGORY_TAG_MAP = {
    "hospital": [
        ('node["amenity"="hospital"]', "General Hospital"),
        ('node["amenity"="clinic"]', "Clinic / Medical Post"),
        ('way["amenity"="hospital"]', "Hospital Compound"),
    ],
    "bank": [
        ('node["amenity"="bank"]', "Commercial Bank"),
        ('way["amenity"="bank"]', "Bank Branch"),
    ],
    "atm": [
        ('node["amenity"="atm"]', "24/7 ATM"),
        ('node["atm"="yes"]', "ATM Point"),
    ],
    "pharmacy": [
        ('node["amenity"="pharmacy"]', "Pharmacy / Chemist"),
        ('node["healthcare"="pharmacy"]', "Medical Store"),
    ],
    "police": [
        ('node["amenity"="police"]', "Police Station"),
        ('way["amenity"="police"]', "Police Office"),
    ],
    "fuel": [
        ('node["amenity"="fuel"]', "Petrol Pump / Fuel"),
        ('way["amenity"="fuel"]', "Fuel Station"),
    ],
    "hotel": [
        ('node["tourism"="hotel"]', "Hotel / Resort"),
        ('node["tourism"="guest_house"]', "Tea House & Lodge"),
        ('node["tourism"="hostel"]', "Backpackers Hostel"),
        ('node["tourism"="alpine_hut"]', "Mountain Refuge / Hut"),
        ('way["tourism"="hotel"]', "Hotel Complex"),
    ],
    "restaurant": [
        ('node["amenity"="restaurant"]', "Restaurant"),
        ('node["amenity"="cafe"]', "Café & Bakery"),
    ],
}

CATEGORY_TO_PLACE_TYPE = {
    "hospital": TourismPlaceType.HOSPITAL,
    "bank": TourismPlaceType.BANK,
    "atm": TourismPlaceType.ATM,
    "pharmacy": TourismPlaceType.PHARMACY,
    "police": TourismPlaceType.POLICE,
    "fuel": TourismPlaceType.FUEL,
    "hotel": TourismPlaceType.HOTEL,
    "restaurant": TourismPlaceType.RESTAURANT,
}


def build_overpass_ql(categories: List[str], center: Optional[Dict[str, float]] = None, radius_meters: int = 25000, bbox: Optional[List[float]] = None) -> str:
    """Build Overpass QL query string."""
    statements = []

    if center and "lat" in center and "lon" in center:
        lat = center["lat"]
        lon = center["lon"]
        area_filter = f"(around:{radius_meters},{lat},{lon})"
    elif bbox and len(bbox) == 4:
        area_filter = f"({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})"
    else:
        # Default Nepal bounding box
        area_filter = "(26.347,80.058,30.447,88.201)"

    for cat in categories:
        tag_queries = CATEGORY_TAG_MAP.get(cat.lower(), [])
        for tq, _ in tag_queries:
            statements.append(f"{tq}{area_filter};")

    query_body = "\n  ".join(statements)
    return f"""[out:json][timeout:35];
(
  {query_body}
);
out center body;
"""


def fetch_from_overpass(query_str: str) -> List[Dict[str, Any]]:
    """Execute Overpass QL query with endpoint failover."""
    last_error = None

    for endpoint in OVERPASS_ENDPOINTS:
        try:
            logger.info("Executing Overpass query against %s", endpoint)
            response = requests.post(
                endpoint,
                data={"data": query_str},
                headers={"User-Agent": "SPMS-Nepal-Services/2.0"},
                timeout=40,
            )
            if response.status_code == 200:
                data = response.json()
                return data.get("elements", [])
            else:
                last_error = f"HTTP {response.status_code} from {endpoint}"
                logger.warning(last_error)
        except Exception as exc:
            last_error = str(exc)
            logger.warning("Overpass endpoint %s failed: %s", endpoint, exc)
            time.sleep(1)

    raise RuntimeError(f"All Overpass endpoints failed. Last error: {last_error}")


def parse_osm_element(element: Dict[str, Any], requested_categories: List[str]) -> Optional[Dict[str, Any]]:
    """Parse raw OSM element into a clean TourismPlace dict."""
    tags = element.get("tags", {})
    lat = element.get("lat") or (element.get("center") or {}).get("lat")
    lon = element.get("lon") or (element.get("center") or {}).get("lon")

    if lat is None or lon is None:
        return None

    # Detect category and subtype
    detected_cat = None
    sub_type = None

    for cat in requested_categories:
        cat_lower = cat.lower()
        tag_list = CATEGORY_TAG_MAP.get(cat_lower, [])
        for tq, st_label in tag_list:
            if '["amenity"="hospital"]' in tq and tags.get("amenity") == "hospital":
                detected_cat = "hospital"; sub_type = st_label; break
            if '["amenity"="clinic"]' in tq and tags.get("amenity") == "clinic":
                detected_cat = "hospital"; sub_type = "Clinic / Health Post"; break
            if '["amenity"="bank"]' in tq and tags.get("amenity") == "bank":
                detected_cat = "bank"; sub_type = st_label; break
            if '["amenity"="atm"]' in tq and tags.get("amenity") == "atm":
                detected_cat = "atm"; sub_type = st_label; break
            if '["atm"="yes"]' in tq and tags.get("atm") == "yes":
                detected_cat = "atm"; sub_type = "ATM Point"; break
            if '["amenity"="pharmacy"]' in tq and tags.get("amenity") == "pharmacy":
                detected_cat = "pharmacy"; sub_type = st_label; break
            if '["amenity"="police"]' in tq and tags.get("amenity") == "police":
                detected_cat = "police"; sub_type = st_label; break
            if '["amenity"="fuel"]' in tq and tags.get("amenity") == "fuel":
                detected_cat = "fuel"; sub_type = st_label; break
            if '["tourism"="hotel"]' in tq and tags.get("tourism") == "hotel":
                detected_cat = "hotel"; sub_type = st_label; break
            if '["tourism"="guest_house"]' in tq and tags.get("tourism") == "guest_house":
                detected_cat = "hotel"; sub_type = "Tea House & Lodge"; break
            if '["tourism"="hostel"]' in tq and tags.get("tourism") == "hostel":
                detected_cat = "hotel"; sub_type = "Hostel"; break
            if '["tourism"="alpine_hut"]' in tq and tags.get("tourism") == "alpine_hut":
                detected_cat = "hotel"; sub_type = "Mountain Hut / Refuge"; break
            if '["amenity"="restaurant"]' in tq and tags.get("amenity") == "restaurant":
                detected_cat = "restaurant"; sub_type = st_label; break
            if '["amenity"="cafe"]' in tq and tags.get("amenity") == "cafe":
                detected_cat = "restaurant"; sub_type = "Café"; break
        if detected_cat:
            break

    if not detected_cat:
        detected_cat = requested_categories[0] if requested_categories else "hospital"
        sub_type = detected_cat.capitalize()

    # Name normalization
    name = (
        tags.get("name")
        or tags.get("name:en")
        or tags.get("name:ne")
        or tags.get("operator")
        or tags.get("brand")
        or f"{sub_type or detected_cat.capitalize()} ({element.get('type')}_{element.get('id')})"
    )

    place_type = CATEGORY_TO_PLACE_TYPE.get(detected_cat, TourismPlaceType.HOTEL)
    osm_id = f"osm_{element.get('type')}_{element.get('id')}"

    return {
        "osm_id": osm_id,
        "name": name,
        "place_type": place_type,
        "sub_type": sub_type or tags.get("amenity") or tags.get("tourism") or "",
        "latitude": float(lat),
        "longitude": float(lon),
        "city": tags.get("addr:city") or tags.get("city") or tags.get("is_in:city") or "",
        "district": tags.get("addr:district") or tags.get("addr:province") or "",
        "settlement": tags.get("addr:suburb") or tags.get("addr:village") or tags.get("addr:neighbourhood") or "",
        "address": tags.get("addr:full") or tags.get("addr:street") or tags.get("address") or "",
        "phone": tags.get("phone") or tags.get("contact:phone") or "",
        "emergency_phone": tags.get("emergency:phone") or tags.get("phone:emergency") or "",
        "email": tags.get("email") or tags.get("contact:email") or "",
        "website": tags.get("website") or tags.get("contact:website") or "",
        "opening_hours": tags.get("opening_hours") or "",
        "operator": tags.get("operator") or tags.get("brand") or "",
        "network": tags.get("network") or tags.get("atm:network") or "",
        "wheelchair": tags.get("wheelchair") == "yes",
        "emergency": tags.get("emergency") == "yes",
        "source": "osm_overpass",
        "raw_tags": tags,
        "is_active": True,
    }


def sync_osm_places_to_db(categories: Optional[List[str]] = None, center: Optional[Dict[str, float]] = None, radius_meters: int = 30000, limit: int = 1000) -> Dict[str, Any]:
    """
    Fetch POIs from Overpass API, save/update in DB, and invalidate Redis cache.
    """
    if not categories:
        categories = ["hospital", "bank", "atm", "pharmacy", "police", "fuel", "hotel", "restaurant"]

    overpass_query = build_overpass_ql(categories, center=center, radius_meters=radius_meters)
    raw_elements = fetch_from_overpass(overpass_query)

    saved_count = 0
    updated_count = 0
    category_counts = {cat: 0 for cat in categories}

    for el in raw_elements[:limit]:
        parsed = parse_osm_element(el, categories)
        if not parsed:
            continue

        osm_id = parsed["osm_id"]
        place_type = parsed["place_type"]
        cat_key = place_type.lower() if isinstance(place_type, str) else str(place_type).lower()

        obj, created = TourismPlace.objects.update_or_create(
            osm_id=osm_id,
            defaults=parsed,
        )

        if created:
            saved_count += 1
        else:
            updated_count += 1

        if cat_key in category_counts:
            category_counts[cat_key] += 1

    # Invalidate Redis cache
    clear_nearby_services_redis_cache()

    now_ms = int(time.time() * 1000)
    result = {
        "status": "success",
        "total_fetched": len(raw_elements),
        "new_created": saved_count,
        "updated": updated_count,
        "total_records_in_db": TourismPlace.objects.count(),
        "category_counts": category_counts,
        "last_synced_at": now_ms,
    }

    # Store global sync metadata in Redis
    cache.set("nearby_services_global_sync_meta", result, timeout=86400 * 30)
    return result


def clear_nearby_services_redis_cache():
    """Clear cached nearby services from Redis."""
    try:
        # Django Redis cache clear / deletion
        if hasattr(cache, "delete_pattern"):
            cache.delete_pattern("nearby_services:*")
            cache.delete_pattern("tourism_places:*")
        else:
            cache.clear()
        logger.info("Cleared nearby services Redis cache.")
    except Exception as e:
        logger.warning("Error clearing Redis cache: %s", e)
