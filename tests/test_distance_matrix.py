"""Tests for OSMnx road network caching, distance matrix, and Haversine fallback."""

from __future__ import annotations

from src.config import DEFAULT_DEPOT
from src.data_loader import generate_kurnool_orders
from src.distance_matrix import UNREACHABLE_DISTANCE_M, build_distance_and_time_matrix


def test_road_network_matrix_uses_kurnool_cache():
    orders = generate_kurnool_orders(count=10, seed=2026)
    res = build_distance_and_time_matrix(
        depot=DEFAULT_DEPOT,
        orders=orders,
        speed_kmh=28.0,
        graph_filename="kurnool_drive.graphml",
        use_disk_cache=False,
    )
    assert res["distance_mode"] == "road_network"
    assert res["graph_meta"]["available"] is True
    assert len(res["distance_matrix_m"]) == 11
    assert res["unreachable_order_ids"] == []
    assert all(res["distance_matrix_m"][0][i] > 0 for i in range(1, 11))


def test_unreachable_out_of_region_order_flagged():
    far_order = {
        "order_id": "ORD-FAR-1",
        "customer_name": "Far Away",
        "customer_address": "Mumbai",
        "latitude": 19.076,
        "longitude": 72.877,
        "demand": 5.0,
        "earliest_time": "09:00",
        "latest_time": "17:00",
    }
    res = build_distance_and_time_matrix(
        depot=DEFAULT_DEPOT,
        orders=[far_order],
        speed_kmh=28.0,
        graph_filename="kurnool_drive.graphml",
        use_disk_cache=False,
    )
    assert "ORD-FAR-1" in res["unreachable_order_ids"]
    assert res["distance_matrix_m"][0][1] == UNREACHABLE_DISTANCE_M


def test_missing_graph_triggers_labeled_haversine_fallback():
    orders = generate_kurnool_orders(count=5, seed=2026)
    res = build_distance_and_time_matrix(
        depot=DEFAULT_DEPOT,
        orders=orders,
        speed_kmh=28.0,
        graph_filename="nonexistent_graph.graphml",
        use_disk_cache=False,
    )
    assert res["distance_mode"] == "haversine_fallback"
    assert len(res["distance_matrix_m"]) == 6

