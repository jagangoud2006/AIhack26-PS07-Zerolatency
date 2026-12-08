"""Independent Nearest-Neighbour CVRPTW baseline solver using the shared road matrix and reachability."""

from __future__ import annotations

import time
from typing import Any

from src.eta_calculator import check_stop_feasibility, evaluate_route_schedule
from src.order_manager import parse_time_to_minutes


def solve_nearest_neighbour_baseline(
    depot: dict[str, Any],
    orders: list[dict[str, Any]],
    vehicles: list[dict[str, Any]],
    distance_matrix_m: list[list[int]],
    speed_kmh: float = 28.0,
    return_to_depot: bool = True,
    reachability_matrix: list[list[bool]] | None = None,
    unreachable_threshold_m: int = 500_000_000,
) -> dict[str, Any]:
    """
    Construct a fair greedy Nearest-Neighbour baseline over the exact same road-distance
    matrix, reachability matrix, vehicle capacities, shift limits, and customer time windows.
    """
    if speed_kmh <= 0:
        raise ValueError("Average road speed must be greater than 0 km/h.")

    t0 = time.perf_counter()
    locations = [depot] + orders
    n = len(locations)
    reach = (
        reachability_matrix
        if reachability_matrix is not None
        else [
            [int(distance_matrix_m[i][j]) < unreachable_threshold_m for j in range(n)]
            for i in range(n)
        ]
    )

    unassigned_indices: set[int] = set(range(1, n))
    routes: list[dict[str, Any]] = []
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
            best_timing: dict[str, Any] | None = None

            for cand_idx in sorted(unassigned_indices):
                order = locations[cand_idx]
                leg_m = int(distance_matrix_m[current_idx][cand_idx])
                ret_m = int(distance_matrix_m[cand_idx][0]) if return_to_depot else 0

                feasible, timing = check_stop_feasibility(
                    current_time_min=current_time,
                    current_load=current_load,
                    max_capacity=cap,
                    shift_end_min=shift_end,
                    leg_distance_m=leg_m,
                    return_distance_m=ret_m,
                    order=order,
                    speed_kmh=speed_kmh,
                    return_to_depot=return_to_depot,
                    is_leg_reachable=bool(reach[current_idx][cand_idx]),
                    is_return_reachable=bool(reach[cand_idx][0]) if return_to_depot else True,
                )
                if not feasible or timing is None:
                    continue

                if leg_m < best_dist_m:
                    best_dist_m = leg_m
                    best_idx = cand_idx
                    best_timing = timing

            if best_idx is None or best_timing is None:
                break

            chosen = locations[best_idx]
            current_time = float(best_timing["departure_min"])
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
                reachability_matrix=reach,
            )
            routes.append(route_info)

    elapsed = round(time.perf_counter() - t0, 4)
    total_dist_km = round(sum(r["total_distance_km"] for r in routes), 3)
    assigned_count = sum(r["stop_count"] for r in routes)
    on_time_count = sum(r["on_time_count"] for r in routes)
    on_time_pct_assigned = round((on_time_count / assigned_count) * 100.0, 1) if assigned_count > 0 else 0.0
    on_time_pct_total = round((on_time_count / len(orders)) * 100.0, 1) if orders else 100.0
    assigned_order_ids = [s["order_id"] for r in routes for s in r["stops"]]
    unassigned_orders = [locations[i]["order_id"] for i in sorted(unassigned_indices)]

    return {
        "algorithm": "Nearest-Neighbour Baseline (Capacity + Time Windows)",
        "routes": routes,
        "total_distance_km": total_dist_km,
        "vehicles_used": len(routes),
        "total_orders": len(orders),
        "assigned_orders": assigned_count,
        "assigned_order_ids": assigned_order_ids,
        "unassigned_orders": unassigned_orders,
        "unassigned_count": len(unassigned_orders),
        "on_time_deliveries": on_time_count,
        "on_time_pct": on_time_pct_assigned,
        "on_time_pct_all_orders": on_time_pct_total,
        "total_travel_time_min": round(sum(r["total_travel_time_min"] for r in routes), 1),
        "execution_time_sec": elapsed,
    }
