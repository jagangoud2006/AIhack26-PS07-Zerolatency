"""Tests for Nearest-Neighbour CVRPTW baseline solver."""

from __future__ import annotations

from src.baseline import solve_nearest_neighbour_baseline
from src.config import DEFAULT_DEPOT
from src.data_loader import DEFAULT_DEMO_VEHICLES, generate_kurnool_orders
from src.distance_matrix import build_distance_and_time_matrix


def test_baseline_respects_capacity_and_time_windows():
    orders = generate_kurnool_orders(count=20, seed=2026)
    vehicles = [dict(v) for v in DEFAULT_DEMO_VEHICLES[:4]]
    matrix = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=True)

    res = solve_nearest_neighbour_baseline(
        depot=DEFAULT_DEPOT,
        orders=orders,
        vehicles=vehicles,
        distance_matrix_m=matrix["distance_matrix_m"],
        speed_kmh=28.0,
    )
    assert res["assigned_orders"] > 0
    assert res["total_distance_km"] > 0
    for route in res["routes"]:
        assert route["total_load"] <= route["max_capacity"] + 1e-6
        assert route["within_shift"] is True
        for stop in route["stops"]:
            assert stop["on_time"] is True

