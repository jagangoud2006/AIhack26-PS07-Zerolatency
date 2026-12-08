"""Tests for Driver CRUD, live SQLite eligibility, route assignment, and UI visibility."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from database.db import DatabaseManager, get_db
from src.data_loader import seed_database_if_empty
from src.driver_manager import DriverManager
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_driver_lifecycle_eligibility_and_route_release(tmp_path):
    db = DatabaseManager(tmp_path / "drv_test.db")
    seed_database_if_empty(db, order_count=15)

    dm = DriverManager(db)
    fm = FleetManager(db)
    om = OrderManager(db)
    rm = RouteManager(db)

    # 1. Add a new active driver at WH-KNL-01 and an inactive/other-warehouse driver
    new_drv = dm.create_driver(
        {
            "driver_id": "DRV-NEW-09",
            "name": "Karthikeya Reddy",
            "phone": "+91-98480-55509",
            "license_number": "AP21-2026099",
            "warehouse_id": "WH-KNL-01",
            "status": "Active",
            "is_available": True,
        }
    )
    assert new_drv["driver_id"] == "DRV-NEW-09"

    dm.create_driver(
        {
            "driver_id": "DRV-LEAVE-10",
            "name": "Leave Driver",
            "phone": "+91-98480-55510",
            "warehouse_id": "WH-KNL-01",
            "status": "On Leave",
            "is_available": False,
        }
    )

    # 2. Add an available vehicle at WH-KNL-01
    new_veh = fm.create_vehicle(
        {
            "vehicle_id": "VEH-NEW-09",
            "registration_number": "AP-21-DRV-0009",
            "vehicle_type": "Mini Van",
            "max_capacity": 400.0,
            "driver_id": "DRV-KNL-01",
            "warehouse_id": "WH-KNL-01",
            "shift_start": "08:00",
            "shift_end": "18:30",
            "status": "Active",
        }
    )
    assert new_veh["vehicle_id"] == "VEH-NEW-09"

    # 3. Run optimisation using existing vehicles so active routes exist, leaving DRV-NEW-09 unassigned
    orders = om.list_orders()[:12]
    # Use only VEH-KNL-01 and VEH-KNL-02 so VEH-NEW-09 and DRV-NEW-09 stay unassigned
    subset_vehicles = [fm.get_vehicle("VEH-KNL-01"), fm.get_vehicle("VEH-KNL-02")]
    run = rm.run_optimisation(orders, subset_vehicles, time_limit_sec=5, persist=True)
    assert len(run["routes"]) >= 1

    # 4. Confirm DRV-NEW-09 and VEH-NEW-09 appear as eligible unassigned; On Leave driver excluded
    eligible_drvs = dm.get_eligible_drivers(warehouse_id="WH-KNL-01", exclude_busy=True, run_id=run["run_id"])
    eligible_ids = {d["driver_id"] for d in eligible_drvs}
    assert "DRV-NEW-09" in eligible_ids
    assert "DRV-LEAVE-10" not in eligible_ids

    eligible_vehs = dm.get_eligible_vehicles(warehouse_id="WH-KNL-01", exclude_busy=True, run_id=run["run_id"])
    assert "VEH-NEW-09" in {v["vehicle_id"] for v in eligible_vehs}

    # 5. Assign DRV-NEW-09 and VEH-NEW-09 to first route in run
    first_vid = run["routes"][0]["vehicle_id"]
    assigned_route = dm.assign_driver_and_vehicle_to_route(
        run_id=run["run_id"],
        current_vehicle_id=first_vid,
        new_driver_id="DRV-NEW-09",
        new_vehicle_id="VEH-NEW-09",
    )
    assert assigned_route["driver_id"] == "DRV-NEW-09"
    assert assigned_route["vehicle_id"] == "VEH-NEW-09"

    # 6. Confirm DRV-NEW-09 and VEH-NEW-09 are NO LONGER shown as available while route is active
    post_drvs = dm.get_eligible_drivers(warehouse_id="WH-KNL-01", exclude_busy=True, run_id=run["run_id"])
    assert "DRV-NEW-09" not in {d["driver_id"] for d in post_drvs}
    post_vehs = dm.get_eligible_vehicles(warehouse_id="WH-KNL-01", exclude_busy=True, run_id=run["run_id"])
    assert "VEH-NEW-09" not in {v["vehicle_id"] for v in post_vehs}

    # Duplicate assignment on another route must be blocked
    if len(run["routes"]) > 1:
        second_vid = run["routes"][1]["vehicle_id"]
        with pytest.raises(ValueError, match="already assigned"):
            dm.assign_driver_and_vehicle_to_route(
                run_id=run["run_id"],
                current_vehicle_id=second_vid,
                new_driver_id="DRV-NEW-09",
                new_vehicle_id="VEH-NEW-09",
            )

    # 7. Complete the route and confirm DRV-NEW-09 & VEH-NEW-09 become eligible again
    dm.release_route_assignments(run["run_id"], "VEH-NEW-09", mark_completed=True)
    released_drvs = dm.get_eligible_drivers(warehouse_id="WH-KNL-01", exclude_busy=True, run_id=run["run_id"])
    assert "DRV-NEW-09" in {d["driver_id"] for d in released_drvs}
    released_vehs = dm.get_eligible_vehicles(warehouse_id="WH-KNL-01", exclude_busy=True, run_id=run["run_id"])
    assert "VEH-NEW-09" in {v["vehicle_id"] for v in released_vehs}


def test_newly_added_driver_appears_in_route_optimisation_ui():
    db = get_db()
    dm = DriverManager(db)
    test_did = "DRV-UI-NEW-88"
    db.execute("DELETE FROM drivers WHERE driver_id = ?", (test_did,))

    at = AppTest.from_file(APP_PATH, default_timeout=30)
    at.run()
    assert len(at.exception) == 0

    # Add a new driver through Fleet Management -> Manage Drivers
    at.sidebar.button(key="nav_Fleet Management").click().run()
    assert len(at.exception) == 0

    at.text_input(key="add_drv_id").set_value(test_did)
    at.text_input(key="add_drv_name").set_value("Praveen Kumar UI")
    at.text_input(key="add_drv_phone").set_value("+91-98480-88888")
    add_drv_btn = next(b for b in at.button if b.label == "Add Driver")
    add_drv_btn.click().run()
    assert len(at.exception) == 0
    assert dm.get_driver(test_did) is not None

    # Navigate to Route Optimisation and confirm DRV-UI-NEW-88 appears in live dropdowns
    at.sidebar.button(key="nav_Route Optimisation").click().run()
    assert len(at.exception) == 0

    step3_sel = at.selectbox(key="opt_step3_driver_preview")
    assert any(test_did in opt and "Praveen Kumar UI" in opt for opt in step3_sel.options)

    # Clean up test driver
    db.execute("DELETE FROM drivers WHERE driver_id = ?", (test_did,))

