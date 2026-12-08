"""Tests for 12-hour AM/PM time conversions, edge cases, and OR-Tools integration."""

from __future__ import annotations

import pytest

from src.config import DEFAULT_DEPOT
from src.data_loader import DEFAULT_DEMO_VEHICLES
from src.distance_matrix import build_distance_and_time_matrix
from src.optimizer import solve_cvrptw_ortools
from src.time_utils import (
    format_time_12h,
    minutes_to_12h_str,
    normalize_time_to_24h,
    parse_time_to_minutes,
    parts_12h_to_24h,
    split_24h_to_12h_parts,
)


@pytest.mark.parametrize(
    "time_12h,expected_min,expected_24h",
    [
        ("12:00 AM", 0, "00:00"),
        ("09:00 AM", 9 * 60, "09:00"),
        ("12:00 PM", 12 * 60, "12:00"),
        ("01:30 PM", 13 * 60 + 30, "13:30"),
        ("11:59 PM", 23 * 60 + 59, "23:59"),
    ],
)
def test_12h_time_conversions(time_12h, expected_min, expected_24h):
    assert parse_time_to_minutes(time_12h) == expected_min
    assert normalize_time_to_24h(time_12h) == expected_24h
    assert minutes_to_12h_str(expected_min) == time_12h
    assert format_time_12h(expected_24h) == time_12h

    h12, minute, period = split_24h_to_12h_parts(expected_24h)
    assert parts_12h_to_24h(h12, minute, period) == expected_24h


def test_ortools_with_12h_converted_windows():
    order = {
        "order_id": "ORD-12H-1",
        "customer_name": "Kurnool Test",
        "customer_address": "MG Road, Kurnool",
        "latitude": 15.829,
        "longitude": 78.036,
        "demand": 10.0,
        "earliest_time": normalize_time_to_24h("09:00 AM"),
        "latest_time": normalize_time_to_24h("01:30 PM"),
        "service_duration_min": 5,
        "priority": "Normal",
    }
    veh = [dict(DEFAULT_DEMO_VEHICLES[0])]
    mat = build_distance_and_time_matrix(DEFAULT_DEPOT, [order], use_disk_cache=True)
    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT,
        [order],
        veh,
        mat["distance_matrix_m"],
        mat["time_matrix_min"],
        reachability_matrix=mat["reachability_matrix"],
        time_limit_sec=3,
    )
    assert opt["assigned_orders"] == 1
    assert opt["verification_passed"] is True

