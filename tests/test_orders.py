"""Tests for order validation, CRUD, filtering, and CSV import/export."""

from __future__ import annotations

import pytest

from database.db import DatabaseManager
from src.order_manager import OrderManager, validate_order_payload


def test_order_validation_rejects_bad_inputs():
    ok, errors, _ = validate_order_payload(
        {
            "order_id": "",
            "customer_name": "Test",
            "customer_address": "Kurnool",
            "latitude": 15.82,
            "longitude": 78.03,
            "demand": -5,
            "earliest_time": "14:00",
            "latest_time": "12:00",
        }
    )
    assert not ok
    assert any("Order ID" in e for e in errors)
    assert any("greater than 0" in e for e in errors)
    assert any("cannot be later than latest" in e for e in errors)


def test_order_crud_and_duplicate_detection(tmp_path):
    db = DatabaseManager(tmp_path / "test.db")
    mgr = OrderManager(db)

    created = mgr.create_order(
        {
            "order_id": "ORD-T-001",
            "customer_name": "Kurnool Meds",
            "customer_address": "MG Road, Kurnool",
            "latitude": 15.8289,
            "longitude": 78.0362,
            "demand": 10.5,
            "earliest_time": "09:00",
            "latest_time": "12:00",
            "priority": "High",
            "status": "Pending",
        }
    )
    assert created["order_id"] == "ORD-T-001"
    assert created["demand"] == 10.5

    with pytest.raises(ValueError, match="Duplicate Order ID"):
        mgr.create_order(created)

    updated = mgr.update_order("ORD-T-001", {"priority": "Urgent", "demand": 12.0})
    assert updated["priority"] == "Urgent"
    assert updated["demand"] == 12.0

    assert len(mgr.list_orders(priority="Urgent")) == 1
    assert mgr.delete_order("ORD-T-001") is True
    assert mgr.get_order("ORD-T-001") is None


def test_csv_import_reports_invalid_rows(tmp_path):
    db = DatabaseManager(tmp_path / "test_csv.db")
    mgr = OrderManager(db)

    csv_content = (
        "order_id,customer_name,customer_address,latitude,longitude,demand,earliest_time,latest_time,priority\n"
        "ORD-CSV-1,Valid Store,Rajvihar Kurnool,15.828,78.036,8.0,09:00,12:00,Normal\n"
        "ORD-CSV-2,Bad Demand,C-Camp Kurnool,15.816,78.048,-3.0,09:00,12:00,Normal\n"
        "ORD-CSV-3,Bad Window,Kallur Kurnool,15.839,78.015,5.0,15:00,11:00,High\n"
    ).encode("utf-8")

    summary = mgr.import_csv(csv_content)
    assert summary["total_rows"] == 3
    assert summary["imported_count"] == 1
    assert summary["invalid_count"] == 2
    assert len(summary["invalid_rows"]) == 2
    exported = mgr.export_csv()
    assert b"ORD-CSV-1" in exported

