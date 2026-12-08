"""Shared travel-time, physical arrival, waiting duration, service start, and schedule evaluation service."""

from __future__ import annotations

from typing import Any

from src.order_manager import minutes_to_time_str, parse_time_to_minutes


def compute_travel_minutes(distance_km: float, speed_kmh: float) -> float:
    """Estimate travel time in minutes from road-network distance and configured speed."""
    if speed_kmh <= 0:
        raise ValueError("Configured average speed must be greater than 0 km/h.")
    if distance_km < 0:
        raise ValueError("Distance cannot be negative.")
    return (distance_km / speed_kmh) * 60.0


def evaluate_stop_timing(
    current_time_min: float,
    leg_distance_km: float,
    earliest_time: str,
    latest_time: str,
    service_duration_min: int,
    speed_kmh: float,
) -> dict[str, Any]:
    """
    Evaluate single-stop arrival, waiting, service start, departure, and time-window compliance.
    Distinguishes physical arrival from service start when arriving before earliest_time.
    """
    earliest_min = float(parse_time_to_minutes(earliest_time))
    latest_min = float(parse_time_to_minutes(latest_time))
    if earliest_min > latest_min:
        raise ValueError(f"Invalid delivery window: earliest ({earliest_time}) is after latest ({latest_time}).")
    if service_duration_min < 0:
        raise ValueError("Service duration cannot be negative.")

    travel_min = compute_travel_minutes(leg_distance_km, speed_kmh)
    arrival_min = current_time_min + travel_min
    waiting_min = max(0.0, earliest_min - arrival_min)
    service_start_min = max(arrival_min, earliest_min)
    departure_min = service_start_min + float(service_duration_min)
    is_on_time = service_start_min <= latest_min + 1e-6

    return {
        "leg_travel_min": round(travel_min, 1),
        "arrival_min": round(arrival_min, 2),
        "arrival_time": minutes_to_time_str(round(arrival_min)),
        "waiting_minutes": round(waiting_min, 1),
        "service_start_min": round(service_start_min, 2),
        "service_start_time": minutes_to_time_str(round(service_start_min)),
        "service_duration_minutes": int(service_duration_min),
        "departure_min": round(departure_min, 2),
        "departure_time": minutes_to_time_str(round(departure_min)),
        "is_on_time": bool(is_on_time),
    }


def check_stop_feasibility(
    current_time_min: float,
    current_load: float,
    max_capacity: float,
    shift_end_min: float,
    leg_distance_m: int,
    return_distance_m: int,
    order: dict[str, Any],
    speed_kmh: float,
    return_to_depot: bool = True,
    is_leg_reachable: bool = True,
    is_return_reachable: bool = True,
) -> tuple[bool, dict[str, Any] | None]:
    """Check whether appending an order to a vehicle route satisfies reachability, capacity, window, and shift."""
    if not is_leg_reachable:
        return False, None
    if return_to_depot and not is_return_reachable:
        return False, None

    demand = float(order["demand"])
    if demand < 0 or current_load + demand > max_capacity + 1e-6:
        return False, None

    timing = evaluate_stop_timing(
        current_time_min=current_time_min,
        leg_distance_km=leg_distance_m / 1000.0,
        earliest_time=str(order["earliest_time"]),
        latest_time=str(order["latest_time"]),
        service_duration_min=int(order.get("service_duration_min", 5)),
        speed_kmh=speed_kmh,
    )
    if not timing["is_on_time"]:
        return False, None

    ret_min = compute_travel_minutes(return_distance_m / 1000.0, speed_kmh) if return_to_depot else 0.0
    if timing["departure_min"] + ret_min > shift_end_min + 1e-6:
        return False, None

    return True, timing


def evaluate_route_schedule(
    vehicle: dict[str, Any],
    stop_indices: list[int],
    locations: list[dict[str, Any]],
    distance_matrix_m: list[list[int]],
    speed_kmh: float,
    return_to_depot: bool = True,
    start_loc_idx: int = 0,
    start_time_min: float | None = None,
    initial_load: float = 0.0,
    preserved_completed_stops: list[dict[str, Any]] | None = None,
    reachability_matrix: list[list[bool]] | None = None,
) -> dict[str, Any]:
    """
    Compute exact physical arrival, waiting duration, service start, departure,
    loads, distances, reachability checks, and shift/window compliance for one vehicle.
    Shared across baseline, OR-Tools, and urgent-order re-optimisation.
    """
    shift_start_min = float(parse_time_to_minutes(vehicle["shift_start"]))
    shift_end_min = float(parse_time_to_minutes(vehicle["shift_end"]))
    if shift_start_min >= shift_end_min:
        raise ValueError(f"Vehicle {vehicle['vehicle_id']} has invalid shift ({vehicle['shift_start']} - {vehicle['shift_end']}).")

    stops: list[dict[str, Any]] = []
    cum_dist_km = 0.0
    total_travel_min = 0.0
    total_waiting_min = 0.0
    total_load = float(initial_load)
    on_time_count = 0
    has_unreachable_leg = False

    if preserved_completed_stops:
        for seq, ps in enumerate(preserved_completed_stops, start=1):
            s_copy = dict(ps)
            s_copy["stop_sequence"] = seq
            cum_dist_km = round(cum_dist_km + float(s_copy["leg_distance_km"]), 3)
            s_copy["cumulative_distance_km"] = cum_dist_km
            total_travel_min += float(s_copy.get("leg_travel_min", 0.0))
            total_waiting_min += float(s_copy.get("waiting_minutes", 0.0))
            # Ensure preserved stops have full timing fields populated
            if "service_start_time" not in s_copy:
                s_copy["service_start_time"] = s_copy["arrival_time"]
            if "waiting_minutes" not in s_copy:
                s_copy["waiting_minutes"] = 0.0
            if "service_duration_minutes" not in s_copy:
                s_copy["service_duration_minutes"] = int(s_copy.get("service_duration_min", 5))
            s_copy["is_on_time"] = bool(s_copy.get("is_on_time", s_copy.get("on_time", True)))
            s_copy["on_time"] = s_copy["is_on_time"]
            if s_copy["is_on_time"]:
                on_time_count += 1
            stops.append(s_copy)
        # Note: initial_load is already accounted for by caller or summed from preserved stops if initial_load == 0
        if initial_load == 0.0:
            total_load = sum(float(ps["demand"]) for ps in preserved_completed_stops)

    current_time_min = float(start_time_min) if start_time_min is not None else shift_start_min
    prev_idx = start_loc_idx
    seq_start = len(stops) + 1

    for seq, loc_idx in enumerate(stop_indices, start=seq_start):
        order = locations[loc_idx]
        if reachability_matrix is not None and not reachability_matrix[prev_idx][loc_idx]:
            has_unreachable_leg = True

        leg_m = int(distance_matrix_m[prev_idx][loc_idx])
        leg_km = round(leg_m / 1000.0, 3)

        timing = evaluate_stop_timing(
            current_time_min=current_time_min,
            leg_distance_km=leg_km,
            earliest_time=str(order["earliest_time"]),
            latest_time=str(order["latest_time"]),
            service_duration_min=int(order.get("service_duration_min", 5)),
            speed_kmh=speed_kmh,
        )

        if timing["is_on_time"]:
            on_time_count += 1

        cum_dist_km = round(cum_dist_km + leg_km, 3)
        total_travel_min += float(timing["leg_travel_min"])
        total_waiting_min += float(timing["waiting_minutes"])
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
                "service_duration_min": timing["service_duration_minutes"],
                "service_duration_minutes": timing["service_duration_minutes"],
                "arrival_min": timing["arrival_min"],
                "arrival_time": timing["arrival_time"],
                "waiting_minutes": timing["waiting_minutes"],
                "service_start_min": timing["service_start_min"],
                "service_start_time": timing["service_start_time"],
                "departure_min": timing["departure_min"],
                "departure_time": timing["departure_time"],
                "leg_distance_km": leg_km,
                "cumulative_distance_km": cum_dist_km,
                "leg_travel_min": timing["leg_travel_min"],
                "is_on_time": timing["is_on_time"],
                "on_time": timing["is_on_time"],
                "delivery_status": order.get("status", "Assigned"),
            }
        )

        current_time_min = float(timing["departure_min"])
        prev_idx = loc_idx

    return_leg_km = 0.0
    return_travel_min = 0.0
    if return_to_depot and stops:
        if reachability_matrix is not None and not reachability_matrix[prev_idx][0]:
            has_unreachable_leg = True
        ret_m = int(distance_matrix_m[prev_idx][0])
        return_leg_km = round(ret_m / 1000.0, 3)
        return_travel_min = compute_travel_minutes(return_leg_km, speed_kmh)
        cum_dist_km = round(cum_dist_km + return_leg_km, 3)
        total_travel_min += return_travel_min
        current_time_min += return_travel_min

    max_cap = float(vehicle["max_capacity"])
    capacity_pct = round((total_load / max_cap) * 100.0, 1) if max_cap > 0 else 0.0

    return {
        "vehicle_id": vehicle["vehicle_id"],
        "registration_number": vehicle["registration_number"],
        "vehicle_type": vehicle["vehicle_type"],
        "driver_id": vehicle.get("driver_id"),
        "driver_name": vehicle["driver_name"],
        "driver_contact": vehicle["driver_contact"],
        "max_capacity": max_cap,
        "total_load": round(total_load, 2),
        "capacity_utilisation_pct": capacity_pct,
        "capacity_feasible": total_load <= max_cap + 1e-6,
        "total_distance_km": round(cum_dist_km, 3),
        "return_leg_km": return_leg_km,
        "total_travel_time_min": round(total_travel_min, 1),
        "total_waiting_min": round(total_waiting_min, 1),
        "shift_start": vehicle["shift_start"],
        "shift_end": vehicle["shift_end"],
        "estimated_finish_time": minutes_to_time_str(round(current_time_min)),
        "estimated_finish_min": round(current_time_min, 2),
        "within_shift": current_time_min <= shift_end_min + 1e-6,
        "has_unreachable_leg": has_unreachable_leg,
        "stop_count": len(stops),
        "on_time_count": on_time_count,
        "stops": stops,
        "stop_indices": stop_indices,
    }
