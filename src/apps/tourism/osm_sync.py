"""
apps/tourism/osm_sync.py
OpenStreetMap Overpass API client and database sync service.
Fetches POIs (hospitals, banks, ATMs, pharmacies, police, fuel, hotels, restaurants),
persists them into PostgreSQL (TourismPlace), and invalidates Redis cache.
"""

import logging
import time
from typing import Any, Dict, List, Optional
from django.core.cache import cache
import requests

from .models import TourismPlace, TourismPlaceType

logger = logging.getLogger(__name__)

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

CATEGORY_TAG_MAP = {
    "hospital": [
        ('node["amenity"="hospital"]', "General Hospital"),
        ('node["amenity"="clinic"]', "Clinic / Medical Post"),
        ('node["healthcare"="hospital"]', "Hospital"),
        ('node["healthcare"="clinic"]', "Medical Clinic"),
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
        ('node["tourism"="chalet"]', "Chalet / Lodge"),
        ('way["tourism"="hotel"]', "Hotel Complex"),
    ],
    "restaurant": [
        ('node["amenity"="restaurant"]', "Restaurant"),
        ('node["amenity"="cafe"]', "Café & Bakery"),
        ('node["amenity"="fast_food"]', "Fast Food & Eatery"),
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

NEPAL_REGIONAL_HUBS = [
    {
        "name": "Kathmandu Valley (Core & Thamel)",
        "region": "Kathmandu",
        "bbox": [27.68, 85.28, 27.75, 85.36],
        "lat": 27.7172,
        "lon": 85.3240,
    },
    {
        "name": "Patan & Lalitpur",
        "region": "Kathmandu",
        "bbox": [27.64, 85.29, 27.68, 85.35],
        "lat": 27.6670,
        "lon": 85.3200,
    },
    {
        "name": "Bhaktapur & Nagarkot",
        "region": "Kathmandu",
        "bbox": [27.65, 85.40, 27.73, 85.54],
        "lat": 27.6710,
        "lon": 85.4298,
    },
    {
        "name": "Pokhara & Lakeside",
        "region": "Pokhara",
        "bbox": [28.18, 83.93, 28.25, 84.02],
        "lat": 28.2096,
        "lon": 83.9856,
    },
    {
        "name": "Annapurna & Ghandruk / Jomsom",
        "region": "Annapurna",
        "bbox": [28.30, 83.65, 28.85, 83.95],
        "lat": 28.3750,
        "lon": 83.8070,
    },
    {
        "name": "Mustang & Muktinath",
        "region": "Mustang",
        "bbox": [28.70, 83.65, 29.20, 84.00],
        "lat": 28.7844,
        "lon": 83.7231,
    },
    {
        "name": "Everest & Namche Bazaar",
        "region": "Everest Base Camp",
        "bbox": [27.75, 86.65, 28.02, 86.90],
        "lat": 27.8069,
        "lon": 86.7140,
    },
    {
        "name": "Lukla & Khumbu Trail",
        "region": "Everest Base Camp",
        "bbox": [27.62, 86.68, 27.75, 86.76],
        "lat": 27.6869,
        "lon": 86.7290,
    },
    {
        "name": "Langtang & Syabrubesi",
        "region": "Langtang Valley",
        "bbox": [28.08, 85.28, 28.25, 85.60],
        "lat": 28.1570,
        "lon": 85.3340,
    },
    {
        "name": "Chitwan & Sauraha / Bharatpur",
        "region": "Chitwan",
        "bbox": [27.55, 84.38, 27.72, 84.52],
        "lat": 27.5833,
        "lon": 84.4833,
    },
    {
        "name": "Lumbini & Bhairahawa",
        "region": "Lumbini",
        "bbox": [27.44, 83.25, 27.56, 83.48],
        "lat": 27.4833,
        "lon": 83.2833,
    },
    {
        "name": "Butwal & Palpa",
        "region": "Lumbini",
        "bbox": [27.66, 83.42, 27.76, 83.50],
        "lat": 27.7000,
        "lon": 83.4500,
    },
    {
        "name": "Bandipur & Gorkha",
        "region": "Bandipur",
        "bbox": [27.90, 84.38, 28.05, 84.66],
        "lat": 27.9300,
        "lon": 84.4200,
    },
    {
        "name": "Biratnagar & Itahari",
        "region": "Eastern Nepal",
        "bbox": [26.43, 87.23, 26.68, 87.32],
        "lat": 26.4525,
        "lon": 87.2718,
    },
    {
        "name": "Dharan & Bhedetar",
        "region": "Eastern Nepal",
        "bbox": [26.78, 87.25, 26.88, 87.34],
        "lat": 26.8124,
        "lon": 87.2836,
    },
    {
        "name": "Ilam & Tea Corridors",
        "region": "Ilam",
        "bbox": [26.86, 87.88, 26.96, 87.96],
        "lat": 26.9089,
        "lon": 87.9263,
    },
    {
        "name": "Janakpur Dham",
        "region": "Janakpur",
        "bbox": [26.70, 85.90, 26.76, 85.96],
        "lat": 26.7288,
        "lon": 85.9244,
    },
    {
        "name": "Hetauda",
        "region": "Hetauda",
        "bbox": [27.39, 85.00, 27.46, 85.06],
        "lat": 27.4289,
        "lon": 85.0328,
    },
    {
        "name": "Birgunj",
        "region": "Birgunj",
        "bbox": [26.98, 84.84, 27.05, 84.91],
        "lat": 27.0104,
        "lon": 84.8774,
    },
    {
        "name": "Nepalgunj & Bardiya",
        "region": "Bardiya",
        "bbox": [28.02, 81.58, 28.10, 81.65],
        "lat": 28.0500,
        "lon": 81.6167,
    },
    {
        "name": "Surkhet / Birendranagar",
        "region": "Karnali",
        "bbox": [28.56, 81.59, 28.63, 81.67],
        "lat": 28.6000,
        "lon": 81.6333,
    },
    {
        "name": "Dhangadhi",
        "region": "Far-Western",
        "bbox": [28.66, 80.56, 28.73, 80.64],
        "lat": 28.6833,
        "lon": 80.6000,
    },
]


def build_overpass_ql(
    categories: List[str],
    center: Optional[Dict[str, float]] = None,
    radius_meters: int = 15000,
    bbox: Optional[List[float]] = None,
    limit: int = 400,
) -> str:
    """Build fast indexed Overpass QL query string."""
    if bbox and len(bbox) == 4:
        area_filter = f"({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})"
    elif center and "lat" in center and "lon" in center:
        lat = center["lat"]
        lon = center["lon"]
        # Convert radius to bounding box approximation for 10x faster spatial indexing
        d_lat = radius_meters / 111320.0
        d_lon = radius_meters / (111320.0 * max(0.2, math.cos(math.radians(lat))))
        min_lat = round(lat - d_lat, 4)
        max_lat = round(lat + d_lat, 4)
        min_lon = round(lon - d_lon, 4)
        max_lon = round(lon + d_lon, 4)
        area_filter = f"({min_lat},{min_lon},{max_lat},{max_lon})"
    else:
        # Default Kathmandu Valley core
        area_filter = "(27.66,85.28,27.76,85.38)"

    # Build optimized compact queries
    statements = [
        f'node["amenity"~"hospital|clinic|bank|atm|pharmacy|police|fuel|restaurant|cafe"]{area_filter};',
        f'node["tourism"~"hotel|guest_house|hostel|alpine_hut|chalet"]{area_filter};',
        f'node["healthcare"~"hospital|clinic|pharmacy"]{area_filter};',
        f'node["atm"="yes"]{area_filter};',
    ]

    query_body = "\n  ".join(statements)
    return f"""[out:json][timeout:20];
(
  {query_body}
);
out center body {limit};
"""


def fetch_from_overpass(query_str: str) -> List[Dict[str, Any]]:
    """Execute Overpass QL query with endpoint failover."""
    last_error = None

    for endpoint in OVERPASS_ENDPOINTS:
        try:
            logger.info("Executing Overpass query against %s", endpoint)
            response = requests.get(
                endpoint,
                params={"data": query_str},
                headers={"User-Agent": "TourismNepal-Services/2.0"},
                timeout=25,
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
            time.sleep(0.5)

    logger.error("All Overpass endpoints failed. Last error: %s", last_error)
    return []


def parse_osm_element(
    element: Dict[str, Any],
    requested_categories: List[str],
    default_region: str = "Nepal",
) -> Optional[Dict[str, Any]]:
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
            if '["healthcare"="hospital"]' in tq and tags.get("healthcare") == "hospital":
                detected_cat = "hospital"; sub_type = "Hospital"; break
            if '["healthcare"="clinic"]' in tq and tags.get("healthcare") == "clinic":
                detected_cat = "hospital"; sub_type = "Clinic"; break
            if '["amenity"="bank"]' in tq and tags.get("amenity") == "bank":
                detected_cat = "bank"; sub_type = st_label; break
            if '["amenity"="atm"]' in tq and tags.get("amenity") == "atm":
                detected_cat = "atm"; sub_type = st_label; break
            if '["atm"="yes"]' in tq and tags.get("atm") == "yes":
                detected_cat = "atm"; sub_type = "ATM Point"; break
            if '["amenity"="pharmacy"]' in tq and tags.get("amenity") == "pharmacy":
                detected_cat = "pharmacy"; sub_type = st_label; break
            if '["healthcare"="pharmacy"]' in tq and tags.get("healthcare") == "pharmacy":
                detected_cat = "pharmacy"; sub_type = "Medical Store"; break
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
            if '["tourism"="chalet"]' in tq and tags.get("tourism") == "chalet":
                detected_cat = "hotel"; sub_type = "Chalet / Lodge"; break
            if '["amenity"="restaurant"]' in tq and tags.get("amenity") == "restaurant":
                detected_cat = "restaurant"; sub_type = st_label; break
            if '["amenity"="cafe"]' in tq and tags.get("amenity") == "cafe":
                detected_cat = "restaurant"; sub_type = "Café"; break
            if '["amenity"="fast_food"]' in tq and tags.get("amenity") == "fast_food":
                detected_cat = "restaurant"; sub_type = "Fast Food"; break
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

    # Region assignment
    city = tags.get("addr:city") or tags.get("city") or tags.get("is_in:city") or ""
    district = tags.get("addr:district") or tags.get("addr:province") or ""
    settlement = tags.get("addr:suburb") or tags.get("addr:village") or tags.get("addr:neighbourhood") or ""

    region = default_region
    if city and city.lower() in ["kathmandu", "pokhara", "lalitpur", "bhaktapur", "chitwan", "lumbini", "mustang"]:
        region = city.capitalize()

    return {
        "osm_id": str(osm_id)[:100],
        "name": str(name)[:255],
        "place_type": place_type,
        "sub_type": str(sub_type or tags.get("amenity") or tags.get("tourism") or "")[:100],
        "region": str(region)[:100],
        "latitude": float(lat),
        "longitude": float(lon),
        "city": str(city)[:100],
        "district": str(district)[:100],
        "settlement": str(settlement)[:150],
        "address": str(tags.get("addr:full") or tags.get("addr:street") or tags.get("address") or "")[:255],
        "phone": str(tags.get("phone") or tags.get("contact:phone") or "")[:50],
        "emergency_phone": str(tags.get("emergency:phone") or tags.get("phone:emergency") or "")[:50],
        "email": str(tags.get("email") or tags.get("contact:email") or "")[:254] if (tags.get("email") or tags.get("contact:email")) else None,
        "website": str(tags.get("website") or tags.get("contact:website") or "")[:200] if (tags.get("website") or tags.get("contact:website")) else None,
        "opening_hours": str(tags.get("opening_hours") or "")[:150],
        "operator": str(tags.get("operator") or tags.get("brand") or "")[:150],
        "network": str(tags.get("network") or tags.get("atm:network") or "")[:150],
        "wheelchair": tags.get("wheelchair") == "yes",
        "emergency": tags.get("emergency") == "yes",
        "source": "osm_overpass",
        "raw_tags": tags,
        "is_active": True,
    }


def sync_osm_places_to_db(
    categories: Optional[List[str]] = None,
    center: Optional[Dict[str, float]] = None,
    bbox: Optional[List[float]] = None,
    radius_meters: int = 15000,
    limit: int = 500,
    default_region: str = "Nepal",
) -> Dict[str, Any]:
    """
    Fetch POIs from Overpass API for a given bbox or center, save/update in DB, and invalidate Redis cache.
    """
    if not categories:
        categories = ["hospital", "bank", "atm", "pharmacy", "police", "fuel", "hotel", "restaurant"]

    overpass_query = build_overpass_ql(
        categories=categories,
        center=center,
        bbox=bbox,
        radius_meters=radius_meters,
        limit=limit,
    )
    raw_elements = fetch_from_overpass(overpass_query)

    saved_count = 0
    updated_count = 0
    category_counts = {cat: 0 for cat in categories}

    for el in raw_elements[:limit]:
        parsed = parse_osm_element(el, categories, default_region=default_region)
        if not parsed:
            continue

        osm_id = parsed["osm_id"]
        place_type = parsed["place_type"]
        cat_key = place_type.lower() if isinstance(place_type, str) else str(place_type).lower()

        _obj, created = TourismPlace.objects.update_or_create(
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


def sync_all_nepal_hubs_to_db(categories: Optional[List[str]] = None, limit_per_hub: int = 350) -> Dict[str, Any]:
    """
    Iterate over all major tourist regions and cities in Nepal, fetching real OSM POIs
    (ATMs, Banks, Hospitals, Pharmacies, Police, Fuel, Hotels, Restaurants).
    """
    if not categories:
        categories = ["hospital", "bank", "atm", "pharmacy", "police", "fuel", "hotel", "restaurant"]

    total_fetched = 0
    total_new = 0
    total_updated = 0
    hub_results = []

    for hub in NEPAL_REGIONAL_HUBS:
        logger.info("Syncing OSM POIs for hub: %s (%s)...", hub["name"], hub["region"])
        try:
            res = sync_osm_places_to_db(
                categories=categories,
                bbox=hub.get("bbox"),
                center={"lat": hub["lat"], "lon": hub["lon"]} if not hub.get("bbox") else None,
                limit=limit_per_hub,
                default_region=hub["region"],
            )
            total_fetched += res.get("total_fetched", 0)
            total_new += res.get("new_created", 0)
            total_updated += res.get("updated", 0)
            hub_results.append({
                "hub": hub["name"],
                "region": hub["region"],
                "fetched": res.get("total_fetched", 0),
                "created": res.get("new_created", 0),
            })
            time.sleep(0.8)  # Rate limiting
        except Exception as exc:
            logger.error("Error syncing hub %s: %s", hub["name"], exc)

    clear_nearby_services_redis_cache()

    overall = {
        "status": "success",
        "hubs_synced": len(NEPAL_REGIONAL_HUBS),
        "total_fetched": total_fetched,
        "total_new_created": total_new,
        "total_updated": total_updated,
        "total_places_in_db": TourismPlace.objects.count(),
        "hub_results": hub_results,
        "synced_at": int(time.time() * 1000),
    }
    cache.set("nearby_services_global_sync_meta", overall, timeout=86400 * 30)
    return overall


def clear_nearby_services_redis_cache():
    """Clear cached nearby services from Redis."""
    try:
        if hasattr(cache, "delete_pattern"):
            cache.delete_pattern("nearby_services:*")
            cache.delete_pattern("tourism_places:*")
        else:
            cache.clear()
        logger.info("Cleared nearby services Redis cache.")
    except Exception as e:
        logger.warning("Error clearing Redis cache: %s", e)
