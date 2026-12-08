"""Tests for dynamic urgent order insertion and route re-optimisation."""

from __future__ import annotations

from database.db import DatabaseManager
from src.data_loader import seed_database_if_empty
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager
from src.urgent_orders import handle_urgent_order_reoptimisation


def test_urgent_order_reoptimisation_preserves_completed_stops(tmp_path):
    db = DatabaseManager(tmp_path / "urgent_test.db")
    seed_database_if_empty(db, order_count=20)
    orders = OrderManager(db).list_orders()[:20]
    vehicles = FleetManager(db).list_vehicles(enabled_only=True)
    rm = RouteManager(db)

    base_run = rm.run_optimisation(orders, vehicles, time_limit_sec=5, persist=True)
    assert base_run["assigned_orders"] == 20

    # Mark first stop of first two routes as Delivered
    delivered_ids = []
    for route in base_run["routes"][:2]:
        oid = route["stops"][0]["order_id"]
        rm.update_assignment_status(base_run["run_id"], oid, "Delivered")
        delivered_ids.append(oid)

    comparison = handle_urgent_order_reoptimisation(
        db=db,
        new_order_payload={
            "order_id": "ORD-URG-TEST",
            "customer_name": "Kurnool Urgent Clinic",
            "customer_address": "Rajvihar Circle, Kurnool, AP",
            "latitude": 15.8290,
            "longitude": 78.0360,
            "demand": 7.5,
            "earliest_time": "11:00",
            "latest_time": "14:00",
            "service_duration_min": 5,
        },
        base_run=base_run,
    )

    assert comparison["urgent_order"]["priority"] == "Urgent"
    assert comparison["assigned_vehicle_id"] is not None
    assert comparison["preserved_completed_count"] == len(delivered_ids)

    # Verify delivered stops remain Delivered in new run assignments
    new_assignments = rm.get_run_assignments(comparison["new_run_id"])
    status_map = {a["order_id"]: a["delivery_status"] for a in new_assignments}
    for did in delivered_ids:
        assert status_map[did] == "Delivered"
    assert "ORD-URG-TEST" in status_map

