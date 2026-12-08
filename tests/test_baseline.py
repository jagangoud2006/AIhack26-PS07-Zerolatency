"""Tests for Nearest-Neighbour baseline solver and fair comparison validation."""

from __future__ import annotations

from src.baseline import solve_nearest_neighbour_baseline
from src.config import DEFAULT_DEPOT
from src.data_loader import DEFAULT_DEMO_VEHICLES, generate_kurnool_orders
from src.distance_matrix import build_distance_and_time_matrix
from src.route_manager import validate_and_compare_solutions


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
        reachability_matrix=matrix["reachability_matrix"],
    )
    assert res["assigned_orders"] > 0
    assert res["total_distance_km"] > 0
    for route in res["routes"]:
        assert route["total_load"] <= route["max_capacity"] + 1e-6
        assert route["within_shift"] is True
        for stop in route["stops"]:
            assert stop["is_on_time"] is True


def test_fair_comparison_scenarios():
    orders = generate_kurnool_orders(count=3, seed=1)
    ids = [o["order_id"] for o in orders]

    # 1. Same order sets -> fair percentage savings
    same_cmp = validate_and_compare_solutions(
        {"total_distance_km": 100.0, "assigned_order_ids": ids, "on_time_pct": 100.0, "on_time_pct_all_orders": 100.0},
        {"total_distance_km": 75.0, "assigned_order_ids": ids, "on_time_pct": 100.0, "on_time_pct_all_orders": 100.0},
        orders,
    )
    assert same_cmp["comparable"] is True
    assert same_cmp["distance_saved_km"] == 25.0
    assert same_cmp["distance_saved_pct"] == 25.0

    # 2. Different order sets -> not comparable, savings withheld
    diff_cmp = validate_and_compare_solutions(
        {"total_distance_km": 100.0, "assigned_order_ids": ids, "on_time_pct": 100.0},
        {"total_distance_km": 60.0, "assigned_order_ids": ids[:2], "on_time_pct": 100.0},
        orders,
    )
    assert diff_cmp["comparable"] is False
    assert diff_cmp["distance_saved_pct"] is None
    assert diff_cmp["only_baseline_orders"] == [ids[2]]

    # 3. Zero baseline distance -> safely handled
    zero_cmp = validate_and_compare_solutions(
        {"total_distance_km": 0.0, "assigned_order_ids": ids},
        {"total_distance_km": 10.0, "assigned_order_ids": ids},
        orders,
    )
    assert zero_cmp["comparable"] is False
    assert zero_cmp["distance_saved_pct"] is None

    # 4. Negative savings preserved honestly
    neg_cmp = validate_and_compare_solutions(
        {"total_distance_km": 50.0, "assigned_order_ids": ids},
        {"total_distance_km": 60.0, "assigned_order_ids": ids},
        orders,
    )
    assert neg_cmp["comparable"] is True
    assert neg_cmp["distance_saved_km"] == -10.0
    assert neg_cmp["distance_saved_pct"] == -20.0
