"""Realistic Kurnool demonstration dataset generator, CSV exporter/loader, and DB seeder."""

from __future__ import annotations

import csv
import random
from pathlib import Path
from typing import Any

import pandas as pd

from database.db import DatabaseManager
from src.config import DATA_DIR, DEFAULT_DEPOT

# Real Kurnool localities and coordinates (Andhra Pradesh, India)
KURNOOL_ZONES: list[dict[str, Any]] = [
    {"area": "Rajvihar Circle", "street": "MG Road", "lat": 15.8289, "lon": 78.0362},
    {"area": "Bellary Chowrasta", "street": "Bellary Main Road", "lat": 15.8214, "lon": 78.0279},
    {"area": "C-Camp", "street": "C-Camp Quarters Road", "lat": 15.8165, "lon": 78.0485},
    {"area": "B-Camp", "street": "B-Camp Main Road", "lat": 15.8112, "lon": 78.0528},
    {"area": "Nandyal Checkpost", "street": "NH-40 Nandyal Road", "lat": 15.8058, "lon": 78.0615},
    {"area": "Kallur", "street": "Kallur Estate Road", "lat": 15.8392, "lon": 78.0154},
    {"area": "Budhawarpet", "street": "Old Town Bazaar Road", "lat": 15.8336, "lon": 78.0445},
    {"area": "Santosh Nagar", "street": "Santosh Nagar 2nd Cross", "lat": 15.8189, "lon": 78.0398},
    {"area": "Telecom Nagar", "street": "Telecom Colony Avenue", "lat": 15.8142, "lon": 78.0332},
    {"area": "Gayatri Estate", "street": "Gayatri Nagar Main Rd", "lat": 15.8245, "lon": 78.0468},
    {"area": "Birla Compound", "street": "Birla Gate Road", "lat": 15.8295, "lon": 78.0419},
    {"area": "Venkataramana Colony", "street": "VR Colony Road", "lat": 15.8220, "lon": 78.0336},
    {"area": "Srinagar Colony", "street": "Srinagar Park Lane", "lat": 15.8095, "lon": 78.0391},
    {"area": "Maddur Nagar", "street": "Maddur Nagar Bypass", "lat": 15.8042, "lon": 78.0446},
    {"area": "Prakash Nagar", "street": "Prakash Nagar St", "lat": 15.8355, "lon": 78.0321},
    {"area": "Abbas Nagar", "street": "Abbas Nagar Road", "lat": 15.8178, "lon": 78.0211},
    {"area": "Roza Area", "street": "Fort Road", "lat": 15.8368, "lon": 78.0512},
    {"area": "Joharapuram", "street": "Tungabhadra Bank Road", "lat": 15.8445, "lon": 78.0432},
    {"area": "Gooty Road", "street": "Gooty Petrol Bunk Rd", "lat": 15.8124, "lon": 78.0245},
    {"area": "Panchalingala", "street": "NH-44 North Service Rd", "lat": 15.8548, "lon": 78.0268},
    {"area": "Mamidalapadu", "street": "Mamidalapadu Cross", "lat": 15.8425, "lon": 78.0565},
    {"area": "Deva Nagar", "street": "Deva Nagar Lane 4", "lat": 15.8262, "lon": 78.0551},
    {"area": "Ashok Nagar", "street": "Ashok Nagar Main Rd", "lat": 15.8271, "lon": 78.0315},
    {"area": "Sunkesula Road", "street": "Medical College Rd", "lat": 15.8348, "lon": 78.0252},
    {"area": "Adoni Road", "street": "Shareen Nagar Cross", "lat": 15.8240, "lon": 78.0138},
]

DEMO_CUSTOMERS = [
    "Sri Venkateswara Medicals", "Rayalaseema Mart", "Kurnool Fresh Grocers",
    "Tungabhadra Electronics", "Nandi Agro Supplies", "Balaji Textiles",
    "Srinivasa Hardware", "Deccan Pharma Distributors", "Royal Bakers & Dairy",
    "Kallur Super Bazaar", "Ganga Book Depot", "Vijaya Opticals",
    "Anjaneya Traders", "Lakshmi Provision Store", "Sai Krupa Diagnostics",
    "Pragati Stationery", "A1 Mobile Hub", "Maruthi Auto Spares",
    "Surya Home Appliances", "Kaveri Kirana & General",
]

DEFAULT_DEMO_VEHICLES: list[dict[str, Any]] = [
    {
        "vehicle_id": "VEH-KNL-01",
        "registration_number": "AP-21-TC-4101",
        "vehicle_type": "Mini Van (Tata Ace)",
        "max_capacity": 350.0,
        "current_load": 0.0,
        "driver_name": "Ramesh Naidu",
        "driver_contact": "+91-98480-11201",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:00",
        "shift_end": "18:30",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-02",
        "registration_number": "AP-21-TC-4102",
        "vehicle_type": "Mini Van (Tata Ace)",
        "max_capacity": 350.0,
        "current_load": 0.0,
        "driver_name": "Suresh Reddy",
        "driver_contact": "+91-98480-11202",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:00",
        "shift_end": "18:30",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-03",
        "registration_number": "AP-21-TC-4103",
        "vehicle_type": "3-Wheeler Cargo",
        "max_capacity": 220.0,
        "current_load": 0.0,
        "driver_name": "Shaik Mastan",
        "driver_contact": "+91-98480-11203",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:30",
        "shift_end": "18:00",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-04",
        "registration_number": "AP-21-TC-4104",
        "vehicle_type": "3-Wheeler Cargo",
        "max_capacity": 220.0,
        "current_load": 0.0,
        "driver_name": "Venkatesh Goud",
        "driver_contact": "+91-98480-11204",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:30",
        "shift_end": "18:00",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-05",
        "registration_number": "AP-21-EV-2205",
        "vehicle_type": "2-Wheeler EV",
        "max_capacity": 120.0,
        "current_load": 0.0,
        "driver_name": "Imran Khan",
        "driver_contact": "+91-98480-11205",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:00",
        "shift_end": "17:30",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-06",
        "registration_number": "AP-21-EV-2206",
        "vehicle_type": "2-Wheeler EV",
        "max_capacity": 120.0,
        "current_load": 0.0,
        "driver_name": "Prakash Rao",
        "driver_contact": "+91-98480-11206",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:00",
        "shift_end": "17:30",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-07",
        "registration_number": "AP-21-TD-7707",
        "vehicle_type": "Light Truck (407)",
        "max_capacity": 500.0,
        "current_load": 0.0,
        "driver_name": "Murali Krishna",
        "driver_contact": "+91-98480-11207",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:00",
        "shift_end": "19:00",
        "status": "Active",
        "is_enabled": 1,
    },
    {
        "vehicle_id": "VEH-KNL-08",
        "registration_number": "AP-21-TD-7708",
        "vehicle_type": "Light Truck (407)",
        "max_capacity": 450.0,
        "current_load": 0.0,
        "driver_name": "Nageswara Rao",
        "driver_contact": "+91-98480-11208",
        "start_location_name": DEFAULT_DEPOT["name"],
        "start_lat": DEFAULT_DEPOT["latitude"],
        "start_lon": DEFAULT_DEPOT["longitude"],
        "shift_start": "08:30",
        "shift_end": "19:00",
        "status": "Active",
        "is_enabled": 1,
    },
]

# Staggered realistic delivery windows covering morning, mid-day, and afternoon
TIME_WINDOWS = [
    ("08:30", "11:00"),
    ("09:00", "12:00"),
    ("09:30", "12:30"),
    ("10:00", "13:30"),
    ("11:00", "14:30"),
    ("12:00", "15:30"),
    ("13:00", "16:30"),
    ("14:00", "17:30"),
    ("15:00", "18:00"),
]


def generate_kurnool_orders(count: int = 100, seed: int = 2026) -> list[dict[str, Any]]:
    """Generate deterministic demonstration delivery orders across Kurnool city."""
    rng = random.Random(seed)
    orders: list[dict[str, Any]] = []

    for idx in range(1, count + 1):
        zone = KURNOOL_ZONES[(idx - 1) % len(KURNOOL_ZONES)]
        # Small deterministic jitter (approx 150-500m) around real Kurnool locality centers
        lat = round(zone["lat"] + rng.uniform(-0.0038, 0.0038), 6)
        lon = round(zone["lon"] + rng.uniform(-0.0042, 0.0042), 6)

        customer_base = DEMO_CUSTOMERS[(idx - 1) % len(DEMO_CUSTOMERS)]
        branch_num = ((idx - 1) // len(DEMO_CUSTOMERS)) + 1
        customer_name = f"{customer_base} ({zone['area']})" if branch_num == 1 else f"{customer_base} #{branch_num}"

        door_no = 10 + ((idx * 7) % 89)
        address = f"Plot {door_no}, {zone['street']}, {zone['area']}, Kurnool, AP"

        # Assign realistic weights (3–32 kg) and staggered time windows
        demand = round(rng.choice([4.5, 6.0, 8.5, 10.0, 12.5, 15.0, 18.0, 22.0, 26.0, 30.0]), 1)
        earliest, latest = TIME_WINDOWS[(idx + rng.randint(0, 2)) % len(TIME_WINDOWS)]
        service_min = rng.choice([4, 5, 6, 8, 10])

        roll = idx % 10
        if roll == 0:
            priority = "Urgent"
        elif roll in (3, 7):
            priority = "High"
        else:
            priority = "Normal"

        orders.append(
            {
                "order_id": f"ORD-KNL-{idx:03d}",
                "customer_name": customer_name,
                "customer_address": address,
                "latitude": lat,
                "longitude": lon,
                "demand": demand,
                "earliest_time": earliest,
                "latest_time": latest,
                "service_duration_min": service_min,
                "priority": priority,
                "status": "Pending",
                "customer_phone": f"+91-9440{idx % 10}-{(51000 + idx * 17) % 99999:05d}",
                "is_demo": 1,
            }
        )

    return orders


def write_demo_orders_csv(output_path: Path | None = None, count: int = 100) -> Path:
    """Write deterministic Kurnool demonstration orders to data/orders.csv."""
    target = output_path or (DATA_DIR / "orders.csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    orders = generate_kurnool_orders(count=count)
    fieldnames = [
        "order_id",
        "customer_name",
        "customer_address",
        "latitude",
        "longitude",
        "demand",
        "earliest_time",
        "latest_time",
        "service_duration_min",
        "priority",
        "status",
        "customer_phone",
        "is_demo",
    ]
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(orders)
    return target


def seed_database_if_empty(db: DatabaseManager, order_count: int = 100) -> dict[str, int]:
    """Seed sample Kurnool orders and vehicles if database tables are empty."""
    existing_orders = db.fetch_one("SELECT COUNT(*) AS cnt FROM orders")
    existing_vehicles = db.fetch_one("SELECT COUNT(*) AS cnt FROM vehicles")

    inserted_orders = 0
    inserted_vehicles = 0

    if not existing_orders or existing_orders["cnt"] == 0:
        csv_path = DATA_DIR / "orders.csv"
        if not csv_path.exists():
            write_demo_orders_csv(csv_path, count=order_count)
        df = pd.read_csv(csv_path)
        rows = [
            (
                str(r["order_id"]),
                str(r["customer_name"]),
                str(r["customer_address"]),
                float(r["latitude"]),
                float(r["longitude"]),
                float(r["demand"]),
                str(r["earliest_time"]),
                str(r["latest_time"]),
                int(r["service_duration_min"]),
                str(r["priority"]),
                str(r["status"]),
                str(r.get("customer_phone", "")),
                int(r.get("is_demo", 1)),
            )
            for _, r in df.iterrows()
        ]
        db.execute_many(
            """
            INSERT OR IGNORE INTO orders (
                order_id, customer_name, customer_address, latitude, longitude,
                demand, earliest_time, latest_time, service_duration_min,
                priority, status, customer_phone, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        inserted_orders = len(rows)

    if not existing_vehicles or existing_vehicles["cnt"] == 0:
        d_rows = []
        v_rows = []
        for idx, v in enumerate(DEFAULT_DEMO_VEHICLES, start=1):
            d_id = f"DRV-KNL-{idx:02d}"
            d_rows.append(
                (
                    d_id,
                    v["driver_name"],
                    v["driver_contact"],
                    f"AP21-{202000 + idx}",
                    DEFAULT_DEPOT["id"],
                    "Active",
                    1,
                )
            )
            v_rows.append(
                (
                    v["vehicle_id"],
                    v["registration_number"],
                    v["vehicle_type"],
                    v["max_capacity"],
                    v["current_load"],
                    d_id,
                    v["driver_name"],
                    v["driver_contact"],
                    DEFAULT_DEPOT["id"],
                    v["start_location_name"],
                    v["start_lat"],
                    v["start_lon"],
                    v["shift_start"],
                    v["shift_end"],
                    v["status"],
                    v["is_enabled"],
                )
            )
        db.execute_many(
            """
            INSERT OR IGNORE INTO drivers (
                driver_id, name, phone, license_number, warehouse_id, status, is_available
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            d_rows,
        )
        db.execute_many(
            """
            INSERT OR IGNORE INTO vehicles (
                vehicle_id, registration_number, vehicle_type, max_capacity,
                current_load, driver_id, driver_name, driver_contact, warehouse_id,
                start_location_name, start_lat, start_lon, shift_start, shift_end,
                status, is_enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            v_rows,
        )
        inserted_vehicles = len(v_rows)

    return {"orders_seeded": inserted_orders, "vehicles_seeded": inserted_vehicles}


def reset_demo_dataset(db: DatabaseManager, order_count: int = 100) -> dict[str, int]:
    """Restore clean demonstration orders and fleet vehicles in SQLite."""
    db.execute("DELETE FROM route_assignments")
    db.execute("DELETE FROM optimisation_runs")
    db.execute("DELETE FROM urgent_events")
    db.execute("DELETE FROM orders")
    db.execute("DELETE FROM vehicles")
    db.execute("DELETE FROM drivers")
    write_demo_orders_csv(DATA_DIR / "orders.csv", count=order_count)
    return seed_database_if_empty(db, order_count=order_count)

