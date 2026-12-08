"""Tests for OSMnx road network caching, snap distances, reachability, and cache invalidation."""

from __future__ import annotations

import math

from src.config import DEFAULT_DEPOT
from src.data_loader import generate_kurnool_orders
from src.distance_matrix import UNREACHABLE_DISTANCE_M, build_distance_and_time_matrix


def test_road_network_matrix_uses_kurnool_cache_and_snap_distances():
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
    assert len(res["reachability_matrix"]) == 11
    assert res["unreachable_order_ids"] == []
    # Same origin and destination must be 0
    for i in range(11):
        assert res["distance_matrix_m"][i][i] == 0
        assert res["time_matrix_min"][i][i] == 0
        assert res["reachability_matrix"][i][i] is True
    # Positive road + snap distances and preserved original/snapped coords
    for i in range(1, 11):
        assert res["distance_matrix_m"][0][i] > 0
        assert res["snap_distances_m"][i] >= 0.0
        assert res["original_coords"][i] == (float(orders[i - 1]["latitude"]), float(orders[i - 1]["longitude"]))
        assert res["snapped_coords"][i] is not None


def test_same_snapped_node_avoids_double_counting():
    o1 = {
        "order_id": "ORD-SAME-1",
        "customer_name": "Stop A",
        "customer_address": "Rajvihar",
        "latitude": 15.828900,
        "longitude": 78.036200,
        "demand": 5.0,
        "earliest_time": "09:00",
        "latest_time": "12:00",
    }
    o2 = {
        "order_id": "ORD-SAME-2",
        "customer_name": "Stop B",
        "customer_address": "Rajvihar Nearby",
        "latitude": 15.828920,
        "longitude": 78.036220,
        "demand": 5.0,
        "earliest_time": "09:00",
        "latest_time": "12:00",
    }
    res = build_distance_and_time_matrix(DEFAULT_DEPOT, [o1, o2], use_disk_cache=False)
    # Only a few meters apart (< 30m), NOT 2 * snap_distance
    assert res["distance_matrix_m"][1][2] < 30


def test_unreachable_and_invalid_coordinates_flagged():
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
    invalid_order = {
        "order_id": "ORD-INV-1",
        "customer_name": "Invalid Coords",
        "customer_address": "Nowhere",
        "latitude": 0.0,
        "longitude": 0.0,
        "demand": 5.0,
        "earliest_time": "09:00",
        "latest_time": "17:00",
    }
    nan_order = {
        "order_id": "ORD-NAN-1",
        "customer_name": "NaN Coords",
        "customer_address": "Nowhere",
        "latitude": math.nan,
        "longitude": 78.03,
        "demand": 5.0,
        "earliest_time": "09:00",
        "latest_time": "17:00",
    }
    res = build_distance_and_time_matrix(
        depot=DEFAULT_DEPOT,
        orders=[far_order, invalid_order, nan_order],
        speed_kmh=28.0,
        graph_filename="kurnool_drive.graphml",
        use_disk_cache=False,
    )
    assert set(res["unreachable_order_ids"]) == {"ORD-FAR-1", "ORD-INV-1", "ORD-NAN-1"}
    for idx in (1, 2, 3):
        assert res["reachability_matrix"][0][idx] is False
        assert res["reachability_matrix"][idx][0] is False
        assert res["distance_matrix_m"][0][idx] == UNREACHABLE_DISTANCE_M


def test_matrix_cache_reuse_and_invalidation():
    from src.config import ROAD_NETWORK_DIR
    orders = generate_kurnool_orders(count=6, seed=99)
    # Remove any prior cache files for deterministic fresh-build test
    for f in ROAD_NETWORK_DIR.glob("matrix_*.json"):
        f.unlink(missing_ok=True)

    r1 = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, speed_kmh=28.0, use_disk_cache=True)
    assert r1["cache_hit"] is False
    r2 = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, speed_kmh=28.0, use_disk_cache=True)
    assert r2["cache_hit"] is True
    assert r2["distance_matrix_m"] == r1["distance_matrix_m"]

    # Changing speed invalidates cache key
    r3 = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, speed_kmh=35.0, use_disk_cache=True)
    assert r3["cache_hit"] is False
    assert r3["cache_meta"]["speed_kmh"] == 35.0

    # Reordering locations invalidates cache key
    reordered = list(reversed(orders))
    r4 = build_distance_and_time_matrix(DEFAULT_DEPOT, reordered, speed_kmh=28.0, use_disk_cache=True)
    assert r4["cache_hit"] is False
    assert r4["cache_meta"]["ordered_ids"] != r1["cache_meta"]["ordered_ids"]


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
