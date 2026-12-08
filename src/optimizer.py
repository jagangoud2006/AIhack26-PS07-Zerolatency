"""Google OR-Tools Capacitated Vehicle Routing Problem with Time Windows (CVRPTW) solver."""

from __future__ import annotations

import time
from typing import Any

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from src.eta_calculator import evaluate_route_schedule
from src.order_manager import parse_time_to_minutes

STATUS_LABELS = {
    0: "NOT_SOLVED",
    1: "FEASIBLE (ROUTING_SUCCESS)",
    2: "FEASIBLE (LOCAL_OPTIMUM_NOT_REACHED)",
    3: "FAIL",
    4: "FAIL_TIMEOUT",
    5: "INVALID",
    6: "INFEASIBLE",
    7: "OPTIMAL",
}


def solve_cvrptw_ortools(
    depot: dict[str, Any],
    orders: list[dict[str, Any]],
    vehicles: list[dict[str, Any]],
    distance_matrix_m: list[list[int]],
    time_matrix_min: list[list[int]],
    speed_kmh: float = 28.0,
    time_limit_sec: int = 15,
    return_to_depot: bool = True,
    allow_order_dropping: bool = True,
    unassigned_penalty_base: int = 500_000,
    vehicle_starts: list[int] | None = None,
    vehicle_start_times_min: list[int] | None = None,
    vehicle_initial_loads: list[float] | None = None,
    unreachable_threshold_m: int = 500_000,
) -> dict[str, Any]:
    """
    Solve CVRPTW using Google OR-Tools RoutingModel.
    Supports heterogeneous fleet capacities, customer time windows, service durations,
    vehicle shift limits, priority penalties, and optional in-progress vehicle start nodes.
    """
    t0 = time.perf_counter()

    if not orders:
        return {
            "solver": "Google OR-Tools CVRPTW",
            "solver_status_code": 7,
            "solver_status": "OPTIMAL",
            "routes": [],
            "total_distance_km": 0.0,
            "vehicles_used": 0,
            "assigned_orders": 0,
            "unassigned_orders": [],
            "unassigned_count": 0,
            "on_time_deliveries": 0,
            "on_time_pct": 100.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": [],
        }

    if not vehicles:
        return {
            "solver": "Google OR-Tools CVRPTW",
            "solver_status_code": 6,
            "solver_status": "INFEASIBLE",
            "routes": [],
            "total_distance_km": 0.0,
            "vehicles_used": 0,
            "assigned_orders": 0,
            "unassigned_orders": [o["order_id"] for o in orders],
            "unassigned_count": len(orders),
            "on_time_deliveries": 0,
            "on_time_pct": 0.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": ["No active/enabled vehicles available in fleet."],
        }

    locations = [depot] + orders
    num_locations = len(locations)
    num_vehicles = len(vehicles)

    starts = vehicle_starts if vehicle_starts is not None else [0] * num_vehicles
    ends = [0] * num_vehicles

    manager = pywrapcp.RoutingIndexManager(num_locations, num_vehicles, starts, ends)
    routing = pywrapcp.RoutingModel(manager)

    # 1. Distance callback (meters) — if return_to_depot is False, arc back to depot costs 0
    def distance_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        if not return_to_depot and to_node == 0 and from_node != 0:
            return 0
        return int(distance_matrix_m[from_node][to_node])

    transit_cb_idx = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    # 2. Capacity dimension (scaled by 10 to preserve 0.1 kg precision)
    scale = 10
    demands = [0] + [max(0, int(round(float(o["demand"]) * scale))) for o in orders]

    def demand_callback(from_index: int) -> int:
        return demands[manager.IndexToNode(from_index)]

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    vehicle_capacities = []
    for v_idx, v in enumerate(vehicles):
        init_load = float(vehicle_initial_loads[v_idx]) if vehicle_initial_loads else 0.0
        rem_cap = max(0.0, float(v["max_capacity"]) - init_load)
        vehicle_capacities.append(int(round(rem_cap * scale)))

    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        vehicle_capacities,
        True,
        "Capacity",
    )

    # 3. Time dimension (minutes since midnight) including service durations
    service_times = [0] + [max(0, int(o.get("service_duration_min", 5))) for o in orders]

    def time_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        if not return_to_depot and to_node == 0 and from_node != 0:
            return service_times[from_node]
        return service_times[from_node] + int(time_matrix_min[from_node][to_node])

    time_cb_idx = routing.RegisterTransitCallback(time_callback)
    horizon_min = 24 * 60
    routing.AddDimension(
        time_cb_idx,
        horizon_min,  # allow waiting before earliest delivery window
        horizon_min,
        False,
        "Time",
    )
    time_dimension = routing.GetDimensionOrDie("Time")

    # Customer delivery time windows
    constraint_warnings: list[str] = []
    for loc_idx in range(1, num_locations):
        order = locations[loc_idx]
        index = manager.NodeToIndex(loc_idx)
        e_min = parse_time_to_minutes(order["earliest_time"])
        l_min = parse_time_to_minutes(order["latest_time"])
        time_dimension.CumulVar(index).SetRange(e_min, l_min)

    # Vehicle shift start/end constraints
    for v_idx, v in enumerate(vehicles):
        s_start = (
            int(vehicle_start_times_min[v_idx])
            if vehicle_start_times_min is not None
            else parse_time_to_minutes(v["shift_start"])
        )
        s_end = parse_time_to_minutes(v["shift_end"])
        if s_start > s_end:
            s_start = s_end
        start_idx = routing.Start(v_idx)
        end_idx = routing.End(v_idx)
        time_dimension.CumulVar(start_idx).SetRange(s_start, s_end)
        time_dimension.CumulVar(end_idx).SetRange(s_start, s_end)
        routing.AddVariableMinimizedByFinalizer(time_dimension.CumulVar(start_idx))
        routing.AddVariableMinimizedByFinalizer(time_dimension.CumulVar(end_idx))

    # 4. Priority-weighted disjunctions so infeasible/unreachable stops are flagged cleanly
    priority_mult = {"Urgent": 5, "High": 2, "Normal": 1}
    if allow_order_dropping:
        for loc_idx in range(1, num_locations):
            order = locations[loc_idx]
            mult = priority_mult.get(order.get("priority", "Normal"), 1)
            penalty = int(unassigned_penalty_base * mult)
            routing.AddDisjunction([manager.NodeToIndex(loc_idx)], penalty)

    # 5. Search parameters
    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    search_params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search_params.time_limit.FromSeconds(max(1, int(time_limit_sec)))

    solution = routing.SolveWithParameters(search_params)
    status_code = int(routing.status())
    status_label = STATUS_LABELS.get(status_code, f"UNKNOWN ({status_code})")

    if solution is None:
        return {
            "solver": "Google OR-Tools CVRPTW",
            "solver_status_code": status_code,
            "solver_status": status_label,
            "routes": [],
            "total_distance_km": 0.0,
            "vehicles_used": 0,
            "assigned_orders": 0,
            "unassigned_orders": [o["order_id"] for o in orders],
            "unassigned_count": len(orders),
            "on_time_deliveries": 0,
            "on_time_pct": 0.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": [
                "Solver could not find a feasible solution under current capacity, shift, and time-window constraints."
            ],
        }

    # Extract assigned and unassigned orders
    assigned_node_set: set[int] = set()
    routes: list[dict[str, Any]] = []

    for v_idx, vehicle in enumerate(vehicles):
        index = routing.Start(v_idx)
        stop_indices: list[int] = []
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node != 0 and node not in starts:
                stop_indices.append(node)
                assigned_node_set.add(node)
            elif node != 0 and node in starts and index != routing.Start(v_idx):
                stop_indices.append(node)
                assigned_node_set.add(node)
            index = solution.Value(routing.NextVar(index))

        if stop_indices:
            # Check for any unreachable road legs
            has_unreachable = any(
                distance_matrix_m[a][b] >= unreachable_threshold_m
                for a, b in zip([0] + stop_indices, stop_indices + ([0] if return_to_depot else []))
            )
            if has_unreachable:
                constraint_warnings.append(
                    f"Route for {vehicle['vehicle_id']} contains an unreachable road-network leg."
                )

            route_info = evaluate_route_schedule(
                vehicle=vehicle,
                stop_indices=stop_indices,
                locations=locations,
                distance_matrix_m=distance_matrix_m,
                speed_kmh=speed_kmh,
                return_to_depot=return_to_depot,
            )
            routes.append(route_info)

    unassigned_orders = [
        locations[i]["order_id"] for i in range(1, num_locations) if i not in assigned_node_set
    ]
    if unassigned_orders:
        constraint_warnings.append(
            f"{len(unassigned_orders)} order(s) could not be assigned due to capacity, time-window, or shift limits."
        )

    total_dist_km = round(sum(r["total_distance_km"] for r in routes), 3)
    assigned_count = sum(r["stop_count"] for r in routes)
    on_time_count = sum(r["on_time_count"] for r in routes)
    on_time_pct = round((on_time_count / assigned_count) * 100.0, 1) if assigned_count > 0 else 0.0

    return {
        "solver": "Google OR-Tools CVRPTW",
        "solver_status_code": status_code,
        "solver_status": status_label,
        "routes": routes,
        "total_distance_km": total_dist_km,
        "vehicles_used": len(routes),
        "assigned_orders": assigned_count,
        "unassigned_orders": unassigned_orders,
        "unassigned_count": len(unassigned_orders),
        "on_time_deliveries": on_time_count,
        "on_time_pct": on_time_pct,
        "total_travel_time_min": round(sum(r["total_travel_time_min"] for r in routes), 1),
        "execution_time_sec": round(time.perf_counter() - t0, 4),
        "constraint_warnings": constraint_warnings,
    }

