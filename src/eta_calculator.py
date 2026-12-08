"""Travel-time, ETA, and time-window evaluation utilities."""

from __future__ import annotations

from typing import Any

from src.order_manager import minutes_to_time_str, parse_time_to_minutes


def compute_travel_minutes(distance_km: float, speed_kmh: float) -> float:
    """Estimate travel time in minutes from road-network distance and configured speed."""
    if speed_kmh <= 0:
        raise ValueError("Configured average speed must be greater than 0 km/h.")
    return (max(0.0, distance_km) / speed_kmh) * 60.0


def evaluate_route_schedule(
    vehicle: dict[str, Any],
    stop_indices: list[int],
    locations: list[dict[str, Any]],
    distance_matrix_m: list[list[int]],
    speed_kmh: float,
    return_to_depot: bool = True,
) -> dict[str, Any]:
    """Compute exact arrival/departure ETAs, loads, distances, and time-window status for one vehicle route."""
    shift_start_min = parse_time_to_minutes(vehicle["shift_start"])
    shift_end_min = parse_time_to_minutes(vehicle["shift_end"])

    current_time_min = float(shift_start_min)
    prev_idx = 0  # Depot index is 0
    total_dist_m = 0
    total_travel_min = 0.0
    total_load = 0.0
    on_time_count = 0
    stops: list[dict[str, Any]] = []

    for seq, loc_idx in enumerate(stop_indices, start=1):
        order = locations[loc_idx]
        leg_m = int(distance_matrix_m[prev_idx][loc_idx])
        leg_km = round(leg_m / 1000.0, 3)
        travel_min = compute_travel_minutes(leg_km, speed_kmh)

        arrival_min = current_time_min + travel_min
        earliest_min = float(parse_time_to_minutes(order["earliest_time"]))
        latest_min = float(parse_time_to_minutes(order["latest_time"]))

        # Wait if vehicle arrives before customer's earliest delivery window
        service_start_min = max(arrival_min, earliest_min)
        on_time = int(service_start_min <= latest_min + 1e-6)
        if on_time:
            on_time_count += 1

        service_dur = int(order.get("service_duration_min", 5))
        departure_min = service_start_min + service_dur

        total_dist_m += leg_m
        total_travel_min += travel_min
        total_load += float(order["demand"])

        stops.append(
            {
                "stop_sequence": seq,
                "order_id": order["order_id"],
                "customer_name": order["customer_name"],
                "customer_address": order["customer_address"],
                "customer_phone": order.get("customer_phone", ""),
                "latitude": float(order["latitude"]),
                "longitude": float(order["longitude"]),
                "demand": float(order["demand"]),
                "priority": order["priority"],
                "earliest_time": order["earliest_time"],
                "latest_time": order["latest_time"],
                "service_duration_min": service_dur,
                "arrival_min": round(service_start_min, 1),
                "arrival_time": minutes_to_time_str(round(service_start_min)),
                "departure_time": minutes_to_time_str(round(departure_min)),
                "leg_distance_km": leg_km,
                "cumulative_distance_km": round(total_dist_m / 1000.0, 3),
                "leg_travel_min": round(travel_min, 1),
                "on_time": bool(on_time),
                "delivery_status": order.get("status", "Assigned"),
            }
        )

        current_time_min = departure_min
        prev_idx = loc_idx

    return_leg_km = 0.0
    return_travel_min = 0.0
    if return_to_depot and stop_indices:
        ret_m = int(distance_matrix_m[prev_idx][0])
        return_leg_km = round(ret_m / 1000.0, 3)
        return_travel_min = compute_travel_minutes(return_leg_km, speed_kmh)
        total_dist_m += ret_m
        total_travel_min += return_travel_min
        current_time_min += return_travel_min

    total_dist_km = round(total_dist_m / 1000.0, 3)
    capacity_pct = round((total_load / float(vehicle["max_capacity"])) * 100.0, 1) if vehicle["max_capacity"] > 0 else 0.0

    return {
        "vehicle_id": vehicle["vehicle_id"],
        "registration_number": vehicle["registration_number"],
        "vehicle_type": vehicle["vehicle_type"],
        "driver_name": vehicle["driver_name"],
        "driver_contact": vehicle["driver_contact"],
        "max_capacity": float(vehicle["max_capacity"]),
        "total_load": round(total_load, 2),
        "capacity_utilisation_pct": capacity_pct,
        "total_distance_km": total_dist_km,
        "return_leg_km": return_leg_km,
        "total_travel_time_min": round(total_travel_min, 1),
        "shift_start": vehicle["shift_start"],
        "shift_end": vehicle["shift_end"],
        "estimated_finish_time": minutes_to_time_str(round(current_time_min)),
        "within_shift": current_time_min <= shift_end_min + 1e-6,
        "stop_count": len(stops),
        "on_time_count": on_time_count,
        "stops": stops,
        "stop_indices": stop_indices,
    }

