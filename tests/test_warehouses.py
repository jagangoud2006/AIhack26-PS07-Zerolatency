"""Tests for warehouse CRUD, depot switching, history preservation, and deletion guards."""

from __future__ import annotations

import pytest

from database.db import DatabaseManager
from src.data_loader import seed_database_if_empty
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager
from src.warehouse_manager import WarehouseManager


def test_warehouse_crud_and_route_switching(tmp_path):
    db = DatabaseManager(tmp_path / "wh_test.db")
    seed_database_if_empty(db, order_count=10)
    wh_mgr = WarehouseManager(db)
    rm = RouteManager(db)
    orders = OrderManager(db).list_orders()[:8]
    vehicles = FleetManager(db).list_vehicles(enabled_only=True)

    # 1. Add second warehouse (Kallur North)
    wh2 = wh_mgr.create_warehouse(
        {
            "id": "WH-KNL-02",
            "name": "Kallur North Hub",
            "address": "Kallur Estate, Kurnool, AP",
            "latitude": 15.8392,
            "longitude": 78.0154,
            "is_default": False,
        }
    )
    assert wh2["id"] == "WH-KNL-02"

    # 2. Edit warehouse
    updated = wh_mgr.update_warehouse("WH-KNL-02", {"name": "Kallur Express Depot"})
    assert updated["name"] == "Kallur Express Depot"

    # 3. Run optimisation from default warehouse then switch to WH-KNL-02
    r1 = rm.run_optimisation(orders, vehicles, depot=wh_mgr.get_warehouse("WH-KNL-01"), time_limit_sec=3, persist=True)
    r2 = rm.run_optimisation(orders, vehicles, depot=wh_mgr.get_warehouse("WH-KNL-02"), time_limit_sec=3, persist=True)

    assert r1["depot"]["id"] == "WH-KNL-01"
    assert r2["depot"]["id"] == "WH-KNL-02"
    assert r1["optimised_distance_km"] != r2["optimised_distance_km"]
    # Both historical runs preserved
    assert len(rm.list_runs()) == 2

    # 4. Cannot delete warehouse referenced by historical optimisation runs
    with pytest.raises(ValueError, match="historical optimisation run"):
        wh_mgr.delete_warehouse("WH-KNL-02")

    # 5. Unreferenced warehouse can be deleted safely
    wh3 = wh_mgr.create_warehouse(
        {
            "id": "WH-TEMP-03",
            "name": "Temp Hub",
            "address": "Kurnool",
            "latitude": 15.82,
            "longitude": 78.03,
            "is_default": False,
        }
    )
    assert wh_mgr.delete_warehouse(wh3["id"]) is True

