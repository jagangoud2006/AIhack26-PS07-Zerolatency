"""Central configuration, palette tokens, and Kurnool defaults for RouteOpt AI."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ROUTEOPT_DATA_DIR", str(BASE_DIR / "data")))
ROAD_NETWORK_DIR = Path(os.getenv("ROUTEOPT_ROAD_NETWORK_DIR", str(DATA_DIR / "road_network")))
DATABASE_DIR = Path(os.getenv("ROUTEOPT_DATABASE_DIR", str(BASE_DIR / "database")))
DATABASE_PATH = Path(os.getenv("ROUTEOPT_DATABASE_PATH", str(DATABASE_DIR / "routeopt.db")))
OUTPUTS_DIR = Path(os.getenv("ROUTEOPT_OUTPUTS_DIR", str(BASE_DIR / "outputs")))
ASSETS_DIR = BASE_DIR / "assets"
DOCS_DIR = BASE_DIR / "docs"

# Design system colour tokens (strictly consistent across UI, charts, maps, PDFs)
PALETTE = {
    "bg_primary": "#F5F6F2",
    "sidebar_bg": "#172A35",
    "brand_primary": "#167D75",
    "btn_primary": "#176B63",
    "accent_secondary": "#E6A04B",
    "text_main": "#202B33",
    "text_secondary": "#71808A",
    "card_bg": "#FFFFFF",
    "border": "#E3E8E5",
    "success": "#24845D",
    "warning": "#D99A35",
    "danger": "#C65353",
}

# Distinct vehicle route colours (high-contrast on light OSM maps)
VEHICLE_COLORS = [
    "#167D75",  # Deep Teal
    "#D97706",  # Warm Amber
    "#1F4E78",  # Steel Navy
    "#C65353",  # Muted Crimson
    "#24845D",  # Forest Green
    "#7C4D2B",  # Earth Umber
    "#0E7490",  # Petrol Cyan
    "#475569",  # Slate Charcoal
    "#B45309",  # Ochre
    "#881337",  # Burgundy
]

# Default Kurnool Depot & Road Network configuration
DEFAULT_DEPOT = {
    "id": "WH-KNL-01",
    "name": "Kurnool Central Distribution Hub",
    "address": "Bellary Chowrasta Logistics Park, NH-44 Bypass, Kurnool, AP 518003",
    "latitude": 15.8281,
    "longitude": 78.0373,
}

KURNOOL_BOUNDS = {
    "min_lat": 15.73,
    "max_lat": 15.92,
    "min_lon": 77.95,
    "max_lon": 78.15,
    "center_lat": 15.8281,
    "center_lon": 78.0373,
    "radius_m": 10000,
    "place_query": "Kurnool, Andhra Pradesh, India",
}

DEFAULT_SETTINGS = {
    "city_name": "Kurnool, Andhra Pradesh, India",
    "default_speed_kmh": os.getenv("ROUTEOPT_DEFAULT_SPEED_KMH", "28.0"),
    "solver_time_limit_sec": os.getenv("ROUTEOPT_SOLVER_TIME_LIMIT_SEC", "15"),
    "return_to_depot": "true",
    "allow_order_dropping": "true",
    "unassigned_penalty_base": "100000",
    "urgent_priority_multiplier": "4",
    "high_priority_multiplier": "2",
    "osm_cache_filename": os.getenv("ROUTEOPT_OSM_CACHE_FILENAME", "kurnool_drive.graphml"),
    "demo_mode_label": "DEMONSTRATION DATA — Simulated Kurnool Last-Mile Operations",
}

ORDER_PRIORITIES = ["Normal", "High", "Urgent"]
ORDER_STATUSES = ["Pending", "Assigned", "In Transit", "Delivered", "Failed"]
VEHICLE_TYPES = [
    "Mini Van",
    "Two-Wheeler",
    "Three-Wheeler",
    "Light Truck",
    "2-Wheeler EV",
    "3-Wheeler Cargo",
    "Mini Van (Tata Ace)",
    "Light Truck (407)",
    "Other",
]
VEHICLE_STATUSES = ["Active", "In Transit", "Maintenance", "Disabled"]

