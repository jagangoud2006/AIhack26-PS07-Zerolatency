"""Headless Streamlit UI tests verifying form value preservation, zero widget state errors, and map legends."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from database.db import get_db
from src.data_loader import seed_database_if_empty
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_add_order_preserves_valid_fields_on_validation_error():
    at = AppTest.from_file(APP_PATH, default_timeout=30)
    at.run()
    assert len(at.exception) == 0

    at.sidebar.button(key="nav_Order Management").click().run()
    assert len(at.exception) == 0

    test_oid = "ORD-UI-PRESERVE-1"
    OrderManager(get_db()).delete_order(test_oid)

    at.text_input(key="add_ord_id").set_value(test_oid)
    at.text_input(key="add_ord_name").set_value("Ravi")
    at.text_input(key="add_ord_addr").set_value("Kurnool Main Road")
    at.number_input(key="add_ord_demand").set_value(25.0)
    at.selectbox(key="add_ord_early_h12").set_value(10)
    at.selectbox(key="add_ord_early_min").set_value(0)
    at.selectbox(key="add_ord_early_ampm").set_value("AM")
    at.selectbox(key="add_ord_late_h12").set_value(9)
    at.selectbox(key="add_ord_late_min").set_value(0)
    at.selectbox(key="add_ord_late_ampm").set_value("AM")

    add_btn = next(b for b in at.button if b.label == "Add New Order")
    add_btn.click().run()
    assert len(at.exception) == 0

    # Validation error shown, order NOT created, and ALL valid inputs preserved
    assert len(at.error) >= 1
    assert OrderManager(get_db()).get_order(test_oid) is None
    assert at.text_input(key="add_ord_name").value == "Ravi"
    assert at.text_input(key="add_ord_addr").value == "Kurnool Main Road"
    assert at.number_input(key="add_ord_demand").value == 25.0

    # Fix ONLY the invalid field (Latest Time -> 11:00 AM) and resubmit
    at.selectbox(key="add_ord_late_h12").set_value(11)
    at.selectbox(key="add_ord_late_ampm").set_value("AM")
    add_btn = next(b for b in at.button if b.label == "Add New Order")
    add_btn.click().run()
    assert len(at.exception) == 0

    created = OrderManager(get_db()).get_order(test_oid)
    assert created is not None
    assert created["customer_name"] == "Ravi"
    assert created["demand"] == 25.0
    assert created["earliest_time"] == "10:00"
    assert created["latest_time"] == "11:00"
    # Form cleanly reset after success
    assert at.text_input(key="add_ord_name").value == ""

    OrderManager(get_db()).delete_order(test_oid)


def test_add_and_edit_vehicle_no_widget_state_error_and_preserves_inputs():
    db = get_db()
    fm = FleetManager(db)
    test_vid = "VEH-UI-TEST-99"
    test_reg = "AP-21-UI-9999"
    # Clean up prior test artifacts if any
    db.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (test_vid,))

    at = AppTest.from_file(APP_PATH, default_timeout=30)
    at.run()
    assert len(at.exception) == 0

    at.sidebar.button(key="nav_Fleet Management").click().run()
    assert len(at.exception) == 0

    # 1. Enter valid details + invalid current_load (500 > max_capacity 250)
    at.text_input(key="add_veh_id").set_value(test_vid)
    at.text_input(key="add_veh_reg").set_value(test_reg)
    at.number_input(key="add_veh_cap").set_value(250.0)
    at.number_input(key="add_veh_load").set_value(500.0)
    at.text_input(key="add_veh_drv").set_value("Srinivasulu")
    at.text_input(key="add_veh_phone").set_value("+91-98480-77777")

    add_v_btn = next(b for b in at.button if b.label == "Add Vehicle")
    add_v_btn.click().run()
    assert len(at.exception) == 0

    # Validation error shown, vehicle NOT created, and valid entries preserved
    assert len(at.error) >= 1
    assert fm.get_vehicle(test_vid) is None
    assert at.text_input(key="add_veh_id").value == test_vid
    assert at.text_input(key="add_veh_reg").value == test_reg
    assert at.text_input(key="add_veh_drv").value == "Srinivasulu"
    assert at.text_input(key="add_veh_phone").value == "+91-98480-77777"

    # 2. Fix ONLY invalid field (current_load -> 0.0) and submit successfully
    at.number_input(key="add_veh_load").set_value(0.0)
    add_v_btn = next(b for b in at.button if b.label == "Add Vehicle")
    add_v_btn.click().run()
    assert len(at.exception) == 0

    saved_v = fm.get_vehicle(test_vid)
    assert saved_v is not None
    assert saved_v["registration_number"] == test_reg
    assert saved_v["driver_name"] == "Srinivasulu"
    # Form cleanly resets after successful submission
    assert at.text_input(key="add_veh_reg").value == ""
    assert at.text_input(key="add_veh_id").value != test_vid

    # 3. Navigate away and back to Fleet Management -> zero exceptions
    at.sidebar.button(key="nav_Overview").click().run()
    assert len(at.exception) == 0
    at.sidebar.button(key="nav_Fleet Management").click().run()
    assert len(at.exception) == 0

    # 4. Edit Vehicle works cleanly without widget errors
    edit_sel = next(s for s in at.selectbox if s.label == "Select Vehicle")
    target_opt = next(opt for opt in edit_sel.options if test_vid in opt)
    edit_sel.set_value(target_opt).run()
    assert len(at.exception) == 0

    at.number_input(key="edit_veh_cap").set_value(300.0)
    upd_btn = next(b for b in at.button if b.label == "Update Vehicle")
    upd_btn.click().run()
    assert len(at.exception) == 0
    assert fm.get_vehicle(test_vid)["max_capacity"] == 300.0

    # Clean up test vehicle
    db.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (test_vid,))


def test_all_pages_render_and_legends_present():
    # Ensure at least one persisted run exists even on a fresh CI checkout
    db = get_db()
    seed_database_if_empty(db, order_count=100)
    rm = RouteManager(db)
    if rm.get_latest_run() is None:
        orders = OrderManager(db).list_orders()[:10]
        vehicles = FleetManager(db).list_vehicles(enabled_only=True)
        rm.run_optimisation(orders, vehicles, time_limit_sec=3, persist=True)

    at = AppTest.from_file(APP_PATH, default_timeout=30)
    at.run()
    assert len(at.exception) == 0

    for page_name in [
        "Order Management",
        "Route Optimisation",
        "Live Route Tracking",
        "Fleet Management",
        "Urgent Orders",
        "Analytics & Reports",
        "Settings",
        "Overview",
    ]:
        at.sidebar.button(key=f"nav_{page_name}").click().run()
        assert len(at.exception) == 0, f"Page {page_name} raised exception: {at.exception}"
        if page_name in ("Order Management", "Route Optimisation", "Live Route Tracking", "Urgent Orders"):
            all_md = " ".join(m.value for m in at.markdown)
            assert "Legend" in all_md, f"Expected Map Legend on {page_name}"
