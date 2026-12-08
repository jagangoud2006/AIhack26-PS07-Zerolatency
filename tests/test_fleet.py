"""Tests for vehicle CRUD, capacity utilisation thresholds, and disabled vehicle exclusion."""

from __future__ import annotations

import pytest

from database.db import DatabaseManager
from src.data_loader import seed_database_if_empty
from src.fleet_manager import (
    FleetManager,
    compute_fleet_capacity_summary,
    compute_vehicle_capacity_summary,
)
from src.order_manager import OrderManager
from src.route_manager import RouteManager


@pytest.mark.parametrize(
    "load,cap,expected_pct,expected_band",
    [
        (0.0, 500.0, 0.0, "Low utilisation"),
        (250.0, 500.0, 50.0, "Low utilisation"),
        (350.0, 500.0, 70.0, "Moderate utilisation"),
        (450.0, 500.0, 90.0, "High utilisation"),
        (500.0, 500.0, 100.0, "High utilisation"),
    ],
)
def test_capacity_utilisation_calculations(load, cap, expected_pct, expected_band):
    summary = compute_vehicle_capacity_summary({"max_capacity": cap, "current_load": load})
    assert summary["utilisation_pct"] == expected_pct
    assert summary["remaining_capacity_kg"] == round(cap - load, 2)
    assert summary["band_label"] == expected_band


def test_vehicle_crud_disable_and_capacity_enforcement(tmp_path):
    db = DatabaseManager(tmp_path / "fleet_test.db")
    seed_database_if_empty(db, order_count=10)
    fm = FleetManager(db)
    om = OrderManager(db)
    rm = RouteManager(db)

    # 1. Add new vehicle with 12-hour shift strings
    created = fm.create_vehicle(
        {
            "vehicle_id": "VEH-NEW-09",
            "registration_number": "AP-21-NEW-0009",
            "vehicle_type": "Mini Van",
            "max_capacity": 400.0,
            "current_load": 0.0,
            "driver_name": "Arjun Rao",
            "driver_contact": "+91-98480-99999",
            "warehouse_id": "WH-KNL-01",
            "shift_start": "08:30 AM",
            "shift_end": "06:30 PM",
            "status": "Active",
        }
    )
    assert created["shift_start"] == "08:30"
    assert created["shift_end"] == "18:30"

    # 2. Over-capacity rejected
    with pytest.raises(ValueError, match="cannot exceed maximum capacity"):
        fm.update_vehicle("VEH-NEW-09", {"current_load": 450.0})

    # 3. Disable all except VEH-NEW-09 and verify optimisation uses only enabled vehicle
    for v in fm.list_vehicles():
        if v["vehicle_id"] != "VEH-NEW-09":
            fm.toggle_vehicle(v["vehicle_id"], False)

    enabled = fm.list_vehicles(enabled_only=True)
    assert [v["vehicle_id"] for v in enabled] == ["VEH-NEW-09"]

    fleet_sum = compute_fleet_capacity_summary(fm.list_vehicles())
    assert fleet_sum["enabled_count"] == 1
    assert fleet_sum["total_max_capacity_kg"] == 400.0

    # 4. Run optimisation -> only VEH-NEW-09 can be used, and it cannot be deleted afterwards
    orders = om.list_orders()[:5]
    run = rm.run_optimisation(orders, enabled, time_limit_sec=3, persist=True)
    assert [r["vehicle_id"] for r in run["routes"]] == ["VEH-NEW-09"]
    with pytest.raises(ValueError, match="historical route assignment"):
        fm.delete_vehicle("VEH-NEW-09")

