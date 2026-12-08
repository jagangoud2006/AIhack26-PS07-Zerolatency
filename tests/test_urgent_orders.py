"""Tests for dynamic urgent order insertion, vehicle states, and atomic DB rollback."""

from __future__ import annotations

import pytest

from database.db import DatabaseManager
from src.data_loader import seed_database_if_empty
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager
from src.urgent_orders import handle_urgent_order_reoptimisation


def test_urgent_order_preserves_completed_and_committed_travelling_stops(tmp_path):
    db = DatabaseManager(tmp_path / "urgent_test.db")
    seed_database_if_empty(db, order_count=20)
    orders = OrderManager(db).list_orders()[:20]
    vehicles = FleetManager(db).list_vehicles(enabled_only=True)
    rm = RouteManager(db)

    base_run = rm.run_optimisation(orders, vehicles, time_limit_sec=5, persist=True)
    assert base_run["assigned_orders"] == 20

    # Mark stop 1 Delivered and stop 2 In Transit (vehicle currently travelling to stop 2!)
    r0 = base_run["routes"][0]
    done_id = r0["stops"][0]["order_id"]
    travelling_id = r0["stops"][1]["order_id"]
    rm.update_assignment_status(base_run["run_id"], done_id, "Delivered")
    rm.update_assignment_status(base_run["run_id"], travelling_id, "In Transit")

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

    assert comparison["assigned"] is True
    assert comparison["urgent_order"]["priority"] == "Urgent"
    assert comparison["assigned_vehicle_id"] is not None
    assert comparison["preserved_completed_count"] == 1
    assert comparison["committed_in_transit_count"] >= 1
    assert comparison["vehicle_states"][r0["vehicle_id"]]["status"] in (
        "Travelling",
        "Waiting",
        "At delivery location",
    )

    # Verify both delivered stop and committed in-transit stop stayed on r0 in sequence!
    new_r0 = next(r for r in comparison["new_bundle"]["routes"] if r["vehicle_id"] == r0["vehicle_id"])
    assert new_r0["stops"][0]["order_id"] == done_id
    assert new_r0["stops"][0]["delivery_status"] == "Delivered"
    assert new_r0["stops"][1]["order_id"] == travelling_id

    # Verify history logged
    events = db.fetch_all("SELECT * FROM urgent_events")
    assert len(events) == 1


def test_infeasible_urgent_order_does_not_corrupt_database(tmp_path):
    db = DatabaseManager(tmp_path / "urgent_rollback.db")
    seed_database_if_empty(db, order_count=10)
    orders = OrderManager(db).list_orders()[:10]
    vehicles = FleetManager(db).list_vehicles(enabled_only=True)
    rm = RouteManager(db)

    base_run = rm.run_optimisation(orders, vehicles, time_limit_sec=3, persist=True)
    prev_run_count = len(rm.list_runs())

    # Impossible demand (5000 kg) -> cannot be assigned to any vehicle
    res = handle_urgent_order_reoptimisation(
        db=db,
        new_order_payload={
            "order_id": "ORD-URG-FAIL",
            "customer_name": "Too Heavy",
            "customer_address": "Kurnool",
            "latitude": 15.8290,
            "longitude": 78.0360,
            "demand": 5000.0,
            "earliest_time": "11:00",
            "latest_time": "14:00",
            "service_duration_min": 5,
        },
        base_run=base_run,
    )
    assert res["assigned"] is False
    assert res["database_rolled_back"] is True
    assert OrderManager(db).get_order("ORD-URG-FAIL") is None
    assert len(rm.list_runs()) == prev_run_count


def test_urgent_db_transaction_rolls_back_on_sql_error(tmp_path, monkeypatch):
    db = DatabaseManager(tmp_path / "urgent_sql_err.db")
    seed_database_if_empty(db, order_count=10)
    orders = OrderManager(db).list_orders()[:10]
    vehicles = FleetManager(db).list_vehicles(enabled_only=True)
    rm = RouteManager(db)
    base_run = rm.run_optimisation(orders, vehicles, time_limit_sec=3, persist=True)

    # Force save_run to fail mid-transaction
    def broken_save(*args, **kwargs):
        with db.connection() as conn:
            conn.execute(
                "INSERT INTO orders (order_id, customer_name, customer_address, latitude, longitude, demand, earliest_time, latest_time) VALUES ('ORD-PARTIAL', 'X', 'Y', 15.8, 78.0, 1.0, '09:00', '10:00')"
            )
            raise RuntimeError("Simulated mid-transaction DB failure")

    monkeypatch.setattr(RouteManager, "save_run", broken_save)
    with pytest.raises(RuntimeError, match="Simulated mid-transaction DB failure"):
        handle_urgent_order_reoptimisation(
            db=db,
            new_order_payload={
                "order_id": "ORD-URG-ERR",
                "customer_name": "Kurnool Test",
                "customer_address": "Kurnool",
                "latitude": 15.8290,
                "longitude": 78.0360,
                "demand": 5.0,
                "earliest_time": "11:00",
                "latest_time": "14:00",
            },
            base_run=base_run,
        )
    assert OrderManager(db).get_order("ORD-PARTIAL") is None
    assert OrderManager(db).get_order("ORD-URG-ERR") is None
