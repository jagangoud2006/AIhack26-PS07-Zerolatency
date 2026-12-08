"""Tests for shared ETA, physical arrival, waiting duration, service start, and shift checks."""

from __future__ import annotations

from src.eta_calculator import evaluate_route_schedule, evaluate_stop_timing


def test_arrival_before_earliest_computes_waiting_and_service_start():
    timing = evaluate_stop_timing(
        current_time_min=10 * 60,  # 10:00
        leg_distance_km=14.0,      # 30 min @ 28 km/h -> arrives 10:30
        earliest_time="11:00",
        latest_time="12:00",
        service_duration_min=10,
        speed_kmh=28.0,
    )
    assert timing["arrival_time"] == "10:30"
    assert timing["waiting_minutes"] == 30.0
    assert timing["service_start_time"] == "11:00"
    assert timing["departure_time"] == "11:10"
    assert timing["is_on_time"] is True


def test_arrival_exact_and_within_window():
    exact = evaluate_stop_timing(8 * 60 + 30, 14.0, "09:00", "10:00", 5, 28.0)
    assert exact["arrival_time"] == "09:00"
    assert exact["waiting_minutes"] == 0.0
    assert exact["service_start_time"] == "09:00"
    assert exact["departure_time"] == "09:05"
    assert exact["is_on_time"] is True

    within = evaluate_stop_timing(9 * 60, 14.0, "09:00", "10:00", 5, 28.0)
    assert within["arrival_time"] == "09:30"
    assert within["waiting_minutes"] == 0.0
    assert within["service_start_time"] == "09:30"
    assert within["departure_time"] == "09:35"
    assert within["is_on_time"] is True


def test_arrival_after_latest_and_shift_violation():
    late = evaluate_stop_timing(11 * 60 + 45, 14.0, "09:00", "12:00", 5, 28.0)
    assert late["arrival_time"] == "12:15"
    assert late["is_on_time"] is False

    vehicle = {
        "vehicle_id": "V-SHIFT",
        "registration_number": "AP-21-01",
        "vehicle_type": "Van",
        "max_capacity": 100.0,
        "driver_name": "Test",
        "driver_contact": "000",
        "shift_start": "08:00",
        "shift_end": "09:00",
    }
    depot = {"id": "D0", "latitude": 15.82, "longitude": 78.03}
    order = {
        "order_id": "O-1",
        "customer_name": "Cust",
        "customer_address": "Addr",
        "latitude": 15.83,
        "longitude": 78.04,
        "demand": 10.0,
        "earliest_time": "08:00",
        "latest_time": "10:00",
        "service_duration_min": 30,
        "priority": "Normal",
    }
    # 14 km out + 30 min service + 14 km back = 90 min -> 09:30 > 09:00 shift end
    dist_m = [[0, 14_000], [14_000, 0]]
    route = evaluate_route_schedule(vehicle, [1], [depot, order], dist_m, speed_kmh=28.0, return_to_depot=True)
    assert route["within_shift"] is False
    assert route["estimated_finish_time"] == "09:30"

