"""Automated tests for Distance Comparison chart formatting/accuracy and Live Route Tracking simulation."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from database.db import DatabaseManager
from src.analytics import build_distance_comparison_chart, evaluate_run_comparison_metrics
from src.config import DEFAULT_DEPOT, PALETTE
from src.data_loader import seed_database_if_empty
from src.driver_manager import DriverManager
from src.eta_calculator import evaluate_run_tracking_state
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_distance_comparison_chart_labels_tooltips_and_accuracy():
    runs = []
    # 10 synthetic runs returned newest-first (matching list_runs DESC)
    for idx in range(10, 0, -1):
        runs.append(
            {
                "run_id": f"RUN-20261208-100{idx:02d}-ABCD{idx:02d}",
                "created_at": f"2026-12-08 05:{idx:02d}:00",
                "baseline_distance_km": 200.0 + idx,
                "optimised_distance_km": 120.0 + idx,
                "assigned_orders": 20,
                "total_orders": 20,
                "solver_exec_sec": 10.0,
                "result_json": json.dumps({"comparison_valid": True}),
            }
        )
    # Match prompt's Run 1 example numbers on the oldest run
    runs[-1]["run_id"] = "RUN-20261208-111116-2BCA"
    runs[-1]["baseline_distance_km"] = 217.283
    runs[-1]["optimised_distance_km"] = 121.57
    runs[-1]["assigned_orders"] = 100
    runs[-1]["total_orders"] = 100
    runs[-1]["solver_exec_sec"] = 10.07

    fig = build_distance_comparison_chart(runs)
    assert fig.layout.title.text == "Distance Comparison: Baseline vs OR-Tools (km)"
    assert fig.layout.yaxis.title.text == "Distance (km)"
    assert len(fig.data) == 2

    base_trace, opt_trace = fig.data[0], fig.data[1]
    assert base_trace.name == "Nearest-Neighbour Baseline"
    assert base_trace.marker.color == PALETTE["accent_secondary"]
    assert opt_trace.name == "OR-Tools Optimised"
    assert opt_trace.marker.color == PALETTE["brand_primary"]

    expected_x = [f"Run {i}" for i in range(1, 11)]
    assert list(base_trace.x) == expected_x
    assert list(opt_trace.x) == expected_x

    # Run 1 tooltip data carries exact run ID and accurate distances/savings/stops/time
    r1_custom = list(base_trace.customdata[0])
    assert r1_custom == [
        "Run 1",
        "RUN-20261208-111116-2BCA",
        "217.3 km",
        "121.6 km",
        "95.7 km",
        "44.0%",
        "100 / 100",
        "10.07 s",
    ]
    assert list(opt_trace.customdata[0]) == r1_custom
    assert "%{customdata[1]}" in base_trace.hovertemplate
    assert "%{customdata[6]}" in base_trace.hovertemplate
    assert "%{customdata[7]}" in opt_trace.hovertemplate

    # Incomplete and incomparable runs must never show fake savings
    incomplete_run = {
        "run_id": "RUN-20261208-114816-465B",
        "created_at": "2026-12-08 06:00:00",
        "baseline_distance_km": 103.347,
        "optimised_distance_km": 0.0,
        "assigned_orders": 0,
        "result_json": json.dumps({"baseline": {"routes": [{"stop_count": 84}]}}),
    }
    incomp_metrics = evaluate_run_comparison_metrics(incomplete_run)
    assert incomp_metrics["comparable"] is False
    assert incomp_metrics["distance_saved_km"] is None
    assert incomp_metrics["pct_display"] == "N/A"

    mismatched_run = {
        "run_id": "RUN-20261208-114901-686B",
        "created_at": "2026-12-08 06:05:00",
        "baseline_distance_km": 131.396,
        "optimised_distance_km": 153.018,
        "assigned_orders": 89,
        "result_json": json.dumps({"baseline": {"routes": [{"stop_count": 84}]}}),
    }
    mis_metrics = evaluate_run_comparison_metrics(mismatched_run)
    assert mis_metrics["comparable"] is False
    assert "84" in mis_metrics["incomparable_reason"]
    assert mis_metrics["pct_display"] == "N/A"


def _make_tracking_run_fixture(tmp_path: Path):
    db = DatabaseManager(tmp_path / "tracking_sim.db")
    seed_database_if_empty(db, order_count=15)
    fm = FleetManager(db)
    dm = DriverManager(db)
    rm = RouteManager(db)

    # Ensure 3 distinct active drivers and vehicles at WH-KNL-01
    vehicles = fm.list_vehicles(enabled_only=True)[:3]
    drivers = dm.list_drivers(active_only=True)

    run_id = "RUN-TRACK-TEST-01"
    # Vehicle 1 (shift 08:00-18:30): 3 stops completing at 09:05, 10:15, 14:20
    # Vehicle 2 (shift 08:00-12:00 short shift!): stop 1 completes 09:40, stop 2 completes 13:10 (exceeds shift!)
    # Vehicle 3 (shift 08:00-18:30): 1 stop with late evening window 19:30-20:00 (still pending at 7:00 PM!)
    run_bundle = {
        "run_id": run_id,
        "created_at": "2026-12-08 07:30:00",
        "depot": dict(DEFAULT_DEPOT),
        "distance_mode": "road_network",
        "distance_methodology": "OSMnx test",
        "graph_meta": {"available": True},
        "matrix_build_sec": 0.1,
        "speed_kmh": 28.0,
        "time_limit_sec": 5,
        "return_to_depot": True,
        "solver_status": "OPTIMAL",
        "solver_status_code": 1,
        "total_orders": 6,
        "assigned_orders": 6,
        "unassigned_orders": [],
        "unassigned_count": 0,
        "vehicles_used": 3,
        "baseline_distance_km": 40.0,
        "optimised_distance_km": 28.0,
        "distance_saved_km": 12.0,
        "distance_saved_pct": 30.0,
        "comparison_valid": True,
        "baseline_on_time_pct": 100.0,
        "optimised_on_time_pct": 100.0,
        "baseline_exec_sec": 0.1,
        "solver_exec_sec": 0.1,
        "total_travel_time_min": 60.0,
        "constraint_warnings": [],
        "routes": [
            {
                "vehicle_id": vehicles[0]["vehicle_id"],
                "registration_number": vehicles[0]["registration_number"],
                "vehicle_type": vehicles[0]["vehicle_type"],
                "driver_id": vehicles[0]["driver_id"],
                "driver_name": vehicles[0]["driver_name"],
                "driver_contact": vehicles[0]["driver_contact"],
                "max_capacity": float(vehicles[0]["max_capacity"]),
                "total_load": 30.0,
                "capacity_utilisation_pct": 10.0,
                "total_distance_km": 12.0,
                "return_leg_km": 2.0,
                "total_travel_time_min": 30.0,
                "shift_start": "08:00",
                "shift_end": "18:30",
                "estimated_finish_time": "14:30",
                "stop_count": 3,
                "on_time_count": 3,
                "stops": [
                    {
                        "stop_sequence": 1,
                        "order_id": "ORD-KNL-001",
                        "customer_name": "Customer 1",
                        "customer_address": "Addr 1",
                        "latitude": 15.8300,
                        "longitude": 78.0400,
                        "demand": 10.0,
                        "priority": "Normal",
                        "earliest_time": "08:30",
                        "latest_time": "10:00",
                        "service_duration_min": 5,
                        "arrival_time": "09:00",
                        "arrival_min": 540,
                        "service_start_time": "09:00",
                        "service_start_min": 540,
                        "departure_time": "09:05",
                        "departure_min": 545,
                        "leg_distance_km": 3.0,
                        "cumulative_distance_km": 3.0,
                        "leg_travel_min": 10.0,
                        "is_on_time": True,
                        "delivery_status": "Assigned",
                    },
                    {
                        "stop_sequence": 2,
                        "order_id": "ORD-KNL-002",
                        "customer_name": "Customer 2",
                        "customer_address": "Addr 2",
                        "latitude": 15.8350,
                        "longitude": 78.0450,
                        "demand": 10.0,
                        "priority": "Normal",
                        "earliest_time": "09:30",
                        "latest_time": "11:30",
                        "service_duration_min": 5,
                        "arrival_time": "10:10",
                        "arrival_min": 610,
                        "service_start_time": "10:10",
                        "service_start_min": 610,
                        "departure_time": "10:15",
                        "departure_min": 615,
                        "leg_distance_km": 3.0,
                        "cumulative_distance_km": 6.0,
                        "leg_travel_min": 10.0,
                        "is_on_time": True,
                        "delivery_status": "Assigned",
                    },
                    {
                        "stop_sequence": 3,
                        "order_id": "ORD-KNL-003",
                        "customer_name": "Customer 3",
                        "customer_address": "Addr 3",
                        "latitude": 15.8400,
                        "longitude": 78.0500,
                        "demand": 10.0,
                        "priority": "Normal",
                        "earliest_time": "13:30",
                        "latest_time": "15:00",
                        "service_duration_min": 10,
                        "arrival_time": "14:10",
                        "arrival_min": 850,
                        "service_start_time": "14:10",
                        "service_start_min": 850,
                        "departure_time": "14:20",
                        "departure_min": 860,
                        "leg_distance_km": 4.0,
                        "cumulative_distance_km": 10.0,
                        "leg_travel_min": 15.0,
                        "is_on_time": True,
                        "delivery_status": "Assigned",
                    },
                ],
            },
            {
                "vehicle_id": vehicles[1]["vehicle_id"],
                "registration_number": vehicles[1]["registration_number"],
                "vehicle_type": vehicles[1]["vehicle_type"],
                "driver_id": vehicles[1]["driver_id"],
                "driver_name": vehicles[1]["driver_name"],
                "driver_contact": vehicles[1]["driver_contact"],
                "max_capacity": float(vehicles[1]["max_capacity"]),
                "total_load": 20.0,
                "capacity_utilisation_pct": 8.0,
                "total_distance_km": 10.0,
                "return_leg_km": 2.0,
                "total_travel_time_min": 20.0,
                "shift_start": "08:00",
                "shift_end": "12:00",
                "estimated_finish_time": "13:20",
                "stop_count": 2,
                "on_time_count": 2,
                "stops": [
                    {
                        "stop_sequence": 1,
                        "order_id": "ORD-KNL-004",
                        "customer_name": "Customer 4",
                        "customer_address": "Addr 4",
                        "latitude": 15.8250,
                        "longitude": 78.0320,
                        "demand": 10.0,
                        "priority": "Normal",
                        "earliest_time": "09:00",
                        "latest_time": "11:00",
                        "service_duration_min": 10,
                        "arrival_time": "09:30",
                        "arrival_min": 570,
                        "service_start_time": "09:30",
                        "service_start_min": 570,
                        "departure_time": "09:40",
                        "departure_min": 580,
                        "leg_distance_km": 4.0,
                        "cumulative_distance_km": 4.0,
                        "leg_travel_min": 10.0,
                        "is_on_time": True,
                        "delivery_status": "Assigned",
                    },
                    {
                        "stop_sequence": 2,
                        "order_id": "ORD-KNL-005",
                        "customer_name": "Customer 5",
                        "customer_address": "Addr 5",
                        "latitude": 15.8200,
                        "longitude": 78.0280,
                        "demand": 10.0,
                        "priority": "Normal",
                        "earliest_time": "12:30",
                        "latest_time": "14:00",
                        "service_duration_min": 10,
                        "arrival_time": "13:00",
                        "arrival_min": 780,
                        "service_start_time": "13:00",
                        "service_start_min": 780,
                        "departure_time": "13:10",
                        "departure_min": 790,
                        "leg_distance_km": 4.0,
                        "cumulative_distance_km": 8.0,
                        "leg_travel_min": 10.0,
                        "is_on_time": True,
                        "delivery_status": "Assigned",
                    },
                ],
            },
            {
                "vehicle_id": vehicles[2]["vehicle_id"],
                "registration_number": vehicles[2]["registration_number"],
                "vehicle_type": vehicles[2]["vehicle_type"],
                "driver_id": vehicles[2]["driver_id"],
                "driver_name": vehicles[2]["driver_name"],
                "driver_contact": vehicles[2]["driver_contact"],
                "max_capacity": float(vehicles[2]["max_capacity"]),
                "total_load": 10.0,
                "capacity_utilisation_pct": 5.0,
                "total_distance_km": 6.0,
                "return_leg_km": 2.0,
                "total_travel_time_min": 10.0,
                "shift_start": "08:00",
                "shift_end": "21:00",
                "estimated_finish_time": "19:45",
                "stop_count": 1,
                "on_time_count": 1,
                "stops": [
                    {
                        "stop_sequence": 1,
                        "order_id": "ORD-KNL-006",
                        "customer_name": "Customer 6",
                        "customer_address": "Addr 6",
                        "latitude": 15.8150,
                        "longitude": 78.0250,
                        "demand": 10.0,
                        "priority": "High",
                        "earliest_time": "19:30",
                        "latest_time": "20:00",
                        "service_duration_min": 5,
                        "arrival_time": "19:30",
                        "arrival_min": 1170,
                        "service_start_time": "19:30",
                        "service_start_min": 1170,
                        "departure_time": "19:35",
                        "departure_min": 1175,
                        "leg_distance_km": 4.0,
                        "cumulative_distance_km": 4.0,
                        "leg_travel_min": 10.0,
                        "is_on_time": True,
                        "delivery_status": "Assigned",
                    },
                ],
            },
        ],
    }
    rm.save_run(run_bundle)
    return db, rm, fm, dm, run_id


def test_live_tracking_progression_sync_idempotency_and_reasons(tmp_path):
    db, rm, fm, dm, run_id = _make_tracking_run_fixture(tmp_path)
    run_bundle = rm.get_latest_run()
    vehicles = fm.list_vehicles()
    drivers = dm.list_drivers()
    assignments = rm.get_run_assignments(run_id)

    # 8:00 AM (480): nothing completed yet
    s_8am = evaluate_run_tracking_state(run_bundle, vehicles, drivers, assignments, 480)
    assert s_8am["completed_stops"] == 0
    assert s_8am["pending_stops"] == 6
    assert s_8am["in_transit_stops"] == 0
    assert s_8am["overall_progress_pct"] == 0.0

    # 10:00 AM (600): ORD-001 (09:05) & ORD-004 (09:40) completed; ORD-002 (10:15) In Transit!
    s_10am = evaluate_run_tracking_state(run_bundle, vehicles, drivers, assignments, 600)
    assert s_10am["completed_stops"] == 2
    assert s_10am["computed_by_order"]["ORD-KNL-001"]["computed_status"] == "Delivered"
    assert s_10am["computed_by_order"]["ORD-KNL-004"]["computed_status"] == "Delivered"
    assert s_10am["computed_by_order"]["ORD-KNL-002"]["computed_status"] == "In Transit"
    assert s_10am["computed_by_order"]["ORD-KNL-003"]["computed_status"] == "Assigned"
    assert (
        s_10am["completed_stops"] + s_10am["in_transit_stops"] + s_10am["pending_stops"]
        == s_10am["total_assigned_stops"]
    )
    # Remaining distance on vehicle 1 must be strictly less than original 12.0 km
    v1_state = s_10am["vehicle_states"][0]
    assert 0.0 < v1_state["remaining_distance_km"] < v1_state["total_distance_km"]

    # 1:30 PM (810): ORD-002 delivered; ORD-003 en route; ORD-005 blocked by 12:00 PM shift end!
    s_130pm = evaluate_run_tracking_state(run_bundle, vehicles, drivers, assignments, 810)
    assert s_130pm["completed_stops"] == 3
    assert s_130pm["computed_by_order"]["ORD-KNL-002"]["computed_status"] == "Delivered"
    assert s_130pm["computed_by_order"]["ORD-KNL-003"]["computed_status"] == "In Transit"
    assert s_130pm["computed_by_order"]["ORD-KNL-005"]["computed_status"] != "Delivered"

    # 7:00 PM (1140): ORD-003 completes at 14:20 (Delivered), but ORD-005 (shift ended 12:00 PM) and ORD-006 (window opens 7:30 PM) stay outstanding with reasons
    s_7pm = evaluate_run_tracking_state(run_bundle, vehicles, drivers, assignments, 1140)
    assert s_7pm["completed_stops"] == 4
    assert s_7pm["remaining_stops"] == 2
    assert "shift duration" in s_7pm["computed_by_order"]["ORD-KNL-005"]["pending_reason"].lower()
    assert "window opens" in s_7pm["computed_by_order"]["ORD-KNL-006"]["pending_reason"].lower()

    # Repeated sync calls at 7:00 PM must be idempotent (preserve completed_at & create zero duplicates)
    rm.sync_run_statuses_to_clock(run_id, 1140)
    ra_first = {
        a["order_id"]: a["completed_at"] for a in rm.get_run_assignments(run_id) if a["delivery_status"] == "Delivered"
    }
    evt_count_1 = db.fetch_one("SELECT COUNT(*) AS c FROM delivery_events WHERE run_id = ?", (run_id,))["c"]

    rm.sync_run_statuses_to_clock(run_id, 1140)
    ra_second = {
        a["order_id"]: a["completed_at"] for a in rm.get_run_assignments(run_id) if a["delivery_status"] == "Delivered"
    }
    evt_count_2 = db.fetch_one("SELECT COUNT(*) AS c FROM delivery_events WHERE run_id = ?", (run_id,))["c"]
    assert ra_first == ra_second
    # 4 Delivered events + 1 In Transit event (ORD-KNL-006 waiting for 7:30 PM window) = 5, with 0 duplicates on re-sync
    assert evt_count_1 == evt_count_2 == 5
    assert db.get_config()["sim_clock_minutes"] == "1140"

    # Manual completion and monotonic DB sync preserved even when clock moves backwards to 8:00 AM
    rm.sync_run_statuses_to_clock(run_id, 480)
    ra_after_back = {
        a["order_id"]: a["completed_at"] for a in rm.get_run_assignments(run_id) if a["delivery_status"] == "Delivered"
    }
    assert ra_after_back == ra_first  # Moving clock backward does NOT erase permanent DB completed deliveries!

    # Replay mode cleanly shows 8:00 AM schedule state separately from permanent DB records (preserving manual overrides)
    rm.update_assignment_status(run_id, "ORD-KNL-001", "Delivered", status_source="manual")
    s_back_8am = evaluate_run_tracking_state(
        run_bundle, vehicles, drivers, rm.get_run_assignments(run_id), 480, preserve_db_completed=False
    )
    assert s_back_8am["computed_by_order"]["ORD-KNL-001"]["computed_status"] == "Delivered"
    assert s_back_8am["computed_by_order"]["ORD-KNL-002"]["operational_stage"] == "Assigned"
    assert "delayed_stops" in s_back_8am and "available_vehicles" in s_back_8am and "active_drivers" in s_back_8am
    assert s_7pm["delayed_stops"] >= 1  # ORD-KNL-005 window closed 2:00 PM -> delayed at 7:00 PM


def test_tracking_driver_validation_missing_and_duplicate_driver(tmp_path):
    db, rm, fm, dm, run_id = _make_tracking_run_fixture(tmp_path)
    run_bundle = rm.get_latest_run()

    # Deactivate driver 1 (no valid active driver) and force driver 2 onto vehicle 3 (duplicate active driver!)
    v1_did = run_bundle["routes"][0]["driver_id"]
    v2_did = run_bundle["routes"][1]["driver_id"]
    v3_id = run_bundle["routes"][2]["vehicle_id"]
    db.execute("UPDATE drivers SET status = 'On Leave', is_available = 0 WHERE driver_id = ?", (v1_did,))
    db.execute("UPDATE vehicles SET driver_id = ? WHERE vehicle_id = ?", (v2_did, v3_id))
    run_bundle["routes"][2]["driver_id"] = v2_did

    vehicles = fm.list_vehicles()
    drivers = dm.list_drivers()
    assignments = rm.get_run_assignments(run_id)

    state = evaluate_run_tracking_state(run_bundle, vehicles, drivers, assignments, 1020)
    assert state["dispatched_vehicles"] == 1  # only vehicle 2 is valid & non-conflicting
    assert any("On Leave" in w for w in state["warnings"])
    assert any("already operating" in w for w in state["warnings"])
    assert state["vehicle_states"][0]["driver_valid"] is False
    assert state["vehicle_states"][2]["driver_valid"] is False
    assert state["computed_by_order"]["ORD-KNL-001"]["computed_status"] != "Delivered"


def test_streamlit_pages_overview_analytics_and_tracking_render_with_slider(tmp_path, monkeypatch):
    import src.config as cfg_mod
    import database.db as db_mod

    db, rm, fm, dm, run_id = _make_tracking_run_fixture(tmp_path)
    monkeypatch.setenv("ROUTEOPT_DATABASE_PATH", str(tmp_path / "tracking_sim.db"))
    importlib.reload(cfg_mod)
    importlib.reload(db_mod)

    try:
        for page_name in ("Overview", "Analytics & Reports", "Live Route Tracking"):
            at = AppTest.from_file(APP_PATH, default_timeout=25)
            at.run()
            assert not at.exception
            sidebar_html = "\n".join(m.value for m in at.sidebar.markdown)
            assert "data:image/png;base64," in sidebar_html
            assert "RouteOpt AI" in sidebar_html
            assert "Last-Mile Dispatch · Kurnool" in sidebar_html
            at.sidebar.button(key=f"nav_{page_name}").click().run()
            assert not at.exception

            if page_name == "Live Route Tracking":
                slider = at.slider(key="tracking_sim_clock_min")
                assert slider.min == 480
                assert slider.max == 1140
                slider.set_value(1140).run()
                assert not at.exception
                sync_btn = next(b for b in at.button if "Sync Stop Statuses" in b.label)
                sync_btn.click().run()
                assert not at.exception
                assert db.get_config()["sim_clock_minutes"] == "1140"

                # Refresh / re-open keeps persisted synced clock & completed deliveries
                at_reloaded = AppTest.from_file(APP_PATH, default_timeout=25)
                at_reloaded.run()
                at_reloaded.sidebar.button(key="nav_Live Route Tracking").click().run()
                assert not at_reloaded.exception
                assert at_reloaded.slider(key="tracking_sim_clock_min").value == 1140
    finally:
        monkeypatch.delenv("ROUTEOPT_DATABASE_PATH", raising=False)
        importlib.reload(cfg_mod)
        importlib.reload(db_mod)

