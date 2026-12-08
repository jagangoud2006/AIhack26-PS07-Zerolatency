"""Tests for Google OR-Tools CVRPTW solver constraints, status reporting, and 100-stop speed."""

from __future__ import annotations

from src.baseline import solve_nearest_neighbour_baseline
from src.config import DEFAULT_DEPOT
from src.data_loader import DEFAULT_DEMO_VEHICLES, generate_kurnool_orders
from src.distance_matrix import build_distance_and_time_matrix
from src.optimizer import solve_cvrptw_ortools


def test_ortools_100_stops_under_60s_and_beats_baseline():
    orders = generate_kurnool_orders(count=100, seed=2026)
    vehicles = [dict(v) for v in DEFAULT_DEMO_VEHICLES]
    matrix = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, speed_kmh=28.0, use_disk_cache=True)

    baseline = solve_nearest_neighbour_baseline(
        DEFAULT_DEPOT, orders, vehicles, matrix["distance_matrix_m"], speed_kmh=28.0
    )
    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT,
        orders,
        vehicles,
        matrix["distance_matrix_m"],
        matrix["time_matrix_min"],
        speed_kmh=28.0,
        time_limit_sec=10,
    )

    assert opt["execution_time_sec"] < 60.0
    assert opt["assigned_orders"] == 100
    assert opt["total_distance_km"] < baseline["total_distance_km"]
    savings_pct = (baseline["total_distance_km"] - opt["total_distance_km"]) / baseline["total_distance_km"] * 100.0
    assert savings_pct >= 15.0

    for route in opt["routes"]:
        assert route["total_load"] <= route["max_capacity"] + 1e-6
        for stop in route["stops"]:
            assert stop["on_time"] is True


def test_ortools_handles_infeasible_empty_fleet():
    orders = generate_kurnool_orders(count=5, seed=2026)
    matrix = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=True)
    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, [], matrix["distance_matrix_m"], matrix["time_matrix_min"]
    )
    assert opt["solver_status"] == "INFEASIBLE"
    assert opt["assigned_orders"] == 0
    assert opt["unassigned_count"] == 5

