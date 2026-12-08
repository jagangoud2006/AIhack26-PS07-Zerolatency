"""Independent Nearest-Neighbour CVRPTW baseline solver using the shared road matrix."""

from __future__ import annotations

import time
from typing import Any

from src.eta_calculator import compute_travel_minutes, evaluate_route_schedule
from src.order_manager import parse_time_to_minutes


def solve_nearest_neighbour_baseline(
    depot: dict[str, Any],
    orders: list[dict[str, Any]],
    vehicles: list[dict[str, Any]],
    distance_matrix_m: list[list[int]],
    speed_kmh: float = 28.0,
    return_to_depot: bool = True,
    unreachable_threshold_m: int = 500_000,
) -> dict[str, Any]:
    """
    Construct a fair greedy Nearest-Neighbour baseline over the exact same road-distance
    matrix, vehicle capacities, shift limits, and customer delivery time windows.
    """
    t0 = time.perf_counter()
    locations = [depot] + orders
    unassigned_indices: set[int] = set(range(1, len(locations)))
    routes: list[dict[str, Any]] = []

    # Sort vehicles deterministically by ID (mirrors real unoptimised sequential dispatch)
    ordered_vehicles = sorted(vehicles, key=lambda v: v["vehicle_id"])

    for vehicle in ordered_vehicles:
        if not unassigned_indices:
            break

        cap = float(vehicle["max_capacity"])
        shift_start = float(parse_time_to_minutes(vehicle["shift_start"]))
        shift_end = float(parse_time_to_minutes(vehicle["shift_end"]))

        current_idx = 0
        current_time = shift_start
        current_load = 0.0
        route_stops: list[int] = []

        while unassigned_indices:
            best_idx: int | None = None
            best_dist_m = float("inf")

            for cand_idx in sorted(unassigned_indices):
                order = locations[cand_idx]
                demand = float(order["demand"])
                if current_load + demand > cap + 1e-6:
                    continue

                leg_m = int(distance_matrix_m[current_idx][cand_idx])
                if leg_m >= unreachable_threshold_m:
                    continue

                travel_min = compute_travel_minutes(leg_m / 1000.0, speed_kmh)
                arrival = current_time + travel_min
                earliest = float(parse_time_to_minutes(order["earliest_time"]))
                latest = float(parse_time_to_minutes(order["latest_time"]))
                service_start = max(arrival, earliest)

                if service_start > latest + 1e-6:
                    continue

                service_dur = float(order.get("service_duration_min", 5))
                ret_m = int(distance_matrix_m[cand_idx][0]) if return_to_depot else 0
                if return_to_depot and ret_m >= unreachable_threshold_m:
                    continue
                ret_min = compute_travel_minutes(ret_m / 1000.0, speed_kmh) if return_to_depot else 0.0

                if service_start + service_dur + ret_min > shift_end + 1e-6:
                    continue

                if leg_m < best_dist_m:
                    best_dist_m = leg_m
                    best_idx = cand_idx

            if best_idx is None:
                break

            chosen = locations[best_idx]
            leg_m = int(distance_matrix_m[current_idx][best_idx])
            travel_min = compute_travel_minutes(leg_m / 1000.0, speed_kmh)
            arrival = current_time + travel_min
            earliest = float(parse_time_to_minutes(chosen["earliest_time"]))
            service_start = max(arrival, earliest)
            service_dur = float(chosen.get("service_duration_min", 5))

            current_time = service_start + service_dur
            current_load += float(chosen["demand"])
            current_idx = best_idx
            route_stops.append(best_idx)
            unassigned_indices.remove(best_idx)

        if route_stops:
            route_info = evaluate_route_schedule(
                vehicle=vehicle,
                stop_indices=route_stops,
                locations=locations,
                distance_matrix_m=distance_matrix_m,
                speed_kmh=speed_kmh,
                return_to_depot=return_to_depot,
            )
            routes.append(route_info)

    elapsed = round(time.perf_counter() - t0, 4)
    total_dist_km = round(sum(r["total_distance_km"] for r in routes), 3)
    assigned_count = sum(r["stop_count"] for r in routes)
    on_time_count = sum(r["on_time_count"] for r in routes)
    on_time_pct = round((on_time_count / assigned_count) * 100.0, 1) if assigned_count > 0 else 0.0
    unassigned_orders = [locations[i] for i in sorted(unassigned_indices)]

    return {
        "algorithm": "Nearest-Neighbour Baseline (Capacity + Time Windows)",
        "routes": routes,
        "total_distance_km": total_dist_km,
        "vehicles_used": len(routes),
        "assigned_orders": assigned_count,
        "unassigned_orders": [o["order_id"] for o in unassigned_orders],
        "unassigned_count": len(unassigned_orders),
        "on_time_deliveries": on_time_count,
        "on_time_pct": on_time_pct,
        "total_travel_time_min": round(sum(r["total_travel_time_min"] for r in routes), 1),
        "execution_time_sec": elapsed,
    }

