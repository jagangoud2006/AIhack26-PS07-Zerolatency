"""Tests for Google OR-Tools CVRPTW solver constraints, reachability blocking, and 100-stop speed."""

from __future__ import annotations

from src.baseline import solve_nearest_neighbour_baseline
from src.config import DEFAULT_DEPOT
from src.data_loader import DEFAULT_DEMO_VEHICLES, generate_kurnool_orders
from src.distance_matrix import build_distance_and_time_matrix
from src.optimizer import solve_cvrptw_ortools


def test_ortools_single_vehicle_and_return_to_depot_toggle():
    orders = generate_kurnool_orders(count=5, seed=10)
    vehicles = [dict(DEFAULT_DEMO_VEHICLES[0])]
    mat = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=True)

    with_ret = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, vehicles, mat["distance_matrix_m"], mat["time_matrix_min"],
        return_to_depot=True, reachability_matrix=mat["reachability_matrix"], time_limit_sec=3
    )
    no_ret = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, vehicles, mat["distance_matrix_m"], mat["time_matrix_min"],
        return_to_depot=False, reachability_matrix=mat["reachability_matrix"], time_limit_sec=3
    )
    assert with_ret["assigned_orders"] == 5
    assert no_ret["assigned_orders"] == 5
    assert with_ret["routes"][0]["return_leg_km"] > 0
    assert no_ret["routes"][0]["return_leg_km"] == 0.0
    assert with_ret["total_distance_km"] > no_ret["total_distance_km"]


def test_ortools_capacity_and_time_window_violations():
    orders = generate_kurnool_orders(count=4, seed=2026)
    orders[0]["demand"] = 500.0  # Exceeds 120 kg vehicle
    orders[1]["earliest_time"] = "22:00"
    orders[1]["latest_time"] = "23:00"  # Outside 17:30 vehicle shift
    small_veh = [dict(DEFAULT_DEMO_VEHICLES[4])]  # 120 kg, ends 17:30
    mat = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=True)

    opt_drop = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, small_veh, mat["distance_matrix_m"], mat["time_matrix_min"],
        allow_order_dropping=True, reachability_matrix=mat["reachability_matrix"], time_limit_sec=3
    )
    assert orders[0]["order_id"] in opt_drop["unassigned_orders"]
    assert orders[1]["order_id"] in opt_drop["unassigned_orders"]
    assert opt_drop["verification_passed"] is True

    opt_strict = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, small_veh, mat["distance_matrix_m"], mat["time_matrix_min"],
        allow_order_dropping=False, reachability_matrix=mat["reachability_matrix"], time_limit_sec=2
    )
    assert opt_strict["solver_status"] == "INFEASIBLE"


def test_ortools_never_routes_unreachable_order():
    orders = generate_kurnool_orders(count=4, seed=2026)
    orders.append(
        {
            "order_id": "ORD-UNREACH-1",
            "customer_name": "Unreachable Island",
            "customer_address": "Mumbai",
            "latitude": 19.076,
            "longitude": 72.877,
            "demand": 5.0,
            "earliest_time": "09:00",
            "latest_time": "17:00",
            "service_duration_min": 5,
            "priority": "Urgent",
        }
    )
    vehicles = [dict(v) for v in DEFAULT_DEMO_VEHICLES[:2]]
    mat = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=False)

    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, vehicles, mat["distance_matrix_m"], mat["time_matrix_min"],
        allow_order_dropping=True, reachability_matrix=mat["reachability_matrix"], time_limit_sec=3
    )
    assert "ORD-UNREACH-1" in opt["unreachable_orders"]
    assert "ORD-UNREACH-1" in opt["unassigned_orders"]
    assert "ORD-UNREACH-1" not in opt["assigned_order_ids"]
    assert opt["verification_passed"] is True

    opt_strict = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, vehicles, mat["distance_matrix_m"], mat["time_matrix_min"],
        allow_order_dropping=False, reachability_matrix=mat["reachability_matrix"], time_limit_sec=3
    )
    assert opt_strict["solver_status"] == "INFEASIBLE"


def test_ortools_100_stops_under_60s_and_beats_baseline():
    orders = generate_kurnool_orders(count=100, seed=2026)
    vehicles = [dict(v) for v in DEFAULT_DEMO_VEHICLES]
    matrix = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, speed_kmh=28.0, use_disk_cache=True)

    baseline = solve_nearest_neighbour_baseline(
        DEFAULT_DEPOT, orders, vehicles, matrix["distance_matrix_m"],
        speed_kmh=28.0, reachability_matrix=matrix["reachability_matrix"]
    )
    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT,
        orders,
        vehicles,
        matrix["distance_matrix_m"],
        matrix["time_matrix_min"],
        speed_kmh=28.0,
        time_limit_sec=10,
        reachability_matrix=matrix["reachability_matrix"],
    )

    assert opt["execution_time_sec"] < 60.0
    assert opt["assigned_orders"] == 100
    assert opt["verification_passed"] is True
    assert opt["total_distance_km"] < baseline["total_distance_km"]
    savings_pct = (baseline["total_distance_km"] - opt["total_distance_km"]) / baseline["total_distance_km"] * 100.0
    assert savings_pct >= 15.0


def test_ortools_handles_infeasible_empty_fleet():
    orders = generate_kurnool_orders(count=5, seed=2026)
    matrix = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=True)
    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, [], matrix["distance_matrix_m"], matrix["time_matrix_min"],
        reachability_matrix=matrix["reachability_matrix"]
    )
    assert opt["solver_status"] == "INFEASIBLE"
    assert opt["assigned_orders"] == 0
    assert opt["unassigned_count"] == 5
