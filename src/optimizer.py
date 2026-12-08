"""Google OR-Tools Capacitated Vehicle Routing Problem with Time Windows (CVRPTW) solver."""

from __future__ import annotations

import math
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


def verify_solution_feasibility(
    routes: list[dict[str, Any]],
    total_orders: int,
    assigned_order_ids: list[str],
    unassigned_order_ids: list[str],
) -> tuple[bool, list[str]]:
    """Independently verify route capacity, reachability, time-windows, shifts, and uniqueness."""
    errors: list[str] = []
    seen_orders: set[str] = set()

    for r in routes:
        vid = r["vehicle_id"]
        if not r.get("capacity_feasible", True):
            errors.append(f"Capacity violation on {vid}: {r['total_load']} kg > {r['max_capacity']} kg.")
        if r.get("has_unreachable_leg", False):
            errors.append(f"Unreachable road leg detected on {vid}.")
        if not r.get("within_shift", True):
            errors.append(f"Shift window exceeded on {vid}: finish {r['estimated_finish_time']} > {r['shift_end']}.")

        for s in r.get("stops", []):
            oid = s["order_id"]
            if oid in seen_orders:
                errors.append(f"Duplicate assignment detected for order {oid}.")
            seen_orders.add(oid)
            if not s.get("is_on_time", s.get("on_time", True)):
                errors.append(
                    f"Time-window violation on {oid} ({vid}): service start {s.get('service_start_time')} > {s['latest_time']}."
                )

    if len(assigned_order_ids) != len(seen_orders):
        errors.append("Assigned order count mismatch against route stop details.")
    if len(seen_orders) + len(unassigned_order_ids) != total_orders:
        errors.append("Partition mismatch: assigned + unassigned does not equal total orders.")

    return (len(errors) == 0), errors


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
    reachability_matrix: list[list[bool]] | None = None,
    unreachable_threshold_m: int = 500_000_000,
) -> dict[str, Any]:
    """
    Solve CVRPTW using Google OR-Tools RoutingModel with explicit reachability enforcement,
    capacity & time-window constraints, and independent post-solve verification.
    """
    if speed_kmh <= 0:
        raise ValueError("Average road speed must be greater than 0 km/h.")
    if time_limit_sec <= 0:
        raise ValueError("Solver time limit must be greater than 0 seconds.")

    t0 = time.perf_counter()

    if not orders:
        return {
            "solver": "Google OR-Tools CVRPTW",
            "solver_status_code": 7,
            "solver_status": "OPTIMAL",
            "routes": [],
            "total_distance_km": 0.0,
            "vehicles_used": 0,
            "total_orders": 0,
            "assigned_orders": 0,
            "assigned_order_ids": [],
            "unassigned_orders": [],
            "unreachable_orders": [],
            "unassigned_count": 0,
            "on_time_deliveries": 0,
            "on_time_pct": 100.0,
            "on_time_pct_all_orders": 100.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": [],
            "verification_passed": True,
            "verification_errors": [],
        }

    if not vehicles:
        return {
            "solver": "Google OR-Tools CVRPTW",
            "solver_status_code": 6,
            "solver_status": "INFEASIBLE",
            "routes": [],
            "total_distance_km": 0.0,
            "vehicles_used": 0,
            "total_orders": len(orders),
            "assigned_orders": 0,
            "assigned_order_ids": [],
            "unassigned_orders": [o["order_id"] for o in orders],
            "unreachable_orders": [],
            "unassigned_count": len(orders),
            "on_time_deliveries": 0,
            "on_time_pct": 0.0,
            "on_time_pct_all_orders": 0.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": ["No active/enabled vehicles available in fleet."],
            "verification_passed": True,
            "verification_errors": [],
        }

    locations = [depot] + orders
    num_locations = len(locations)
    num_vehicles = len(vehicles)

    reach = (
        reachability_matrix
        if reachability_matrix is not None
        else [
            [int(distance_matrix_m[i][j]) < unreachable_threshold_m for j in range(num_locations)]
            for i in range(num_locations)
        ]
    )

    starts = vehicle_starts if vehicle_starts is not None else [0] * num_vehicles
    ends = [0] * num_vehicles

    # Identify orders unreachable from all active vehicle starts or unable to return to depot
    start_node_set = set(starts)
    unreachable_node_indices: set[int] = set()
    for loc_idx in range(1, num_locations):
        if loc_idx in start_node_set:
            continue
        reachable_from_any_start = any(reach[s][loc_idx] for s in starts)
        can_finish = reach[loc_idx][0] if return_to_depot else True
        if not (reachable_from_any_start and can_finish):
            unreachable_node_indices.add(loc_idx)

    unreachable_order_ids = [locations[i]["order_id"] for i in sorted(unreachable_node_indices)]

    if unreachable_node_indices and not allow_order_dropping:
        return {
            "solver": "Google OR-Tools CVRPTW",
            "solver_status_code": 6,
            "solver_status": "INFEASIBLE",
            "routes": [],
            "total_distance_km": 0.0,
            "vehicles_used": 0,
            "total_orders": len(orders),
            "assigned_orders": 0,
            "assigned_order_ids": [],
            "unassigned_orders": [o["order_id"] for o in orders],
            "unreachable_orders": unreachable_order_ids,
            "unassigned_count": len(orders),
            "on_time_deliveries": 0,
            "on_time_pct": 0.0,
            "on_time_pct_all_orders": 0.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": [
                f"Infeasible: {len(unreachable_order_ids)} unreachable location(s) ({', '.join(unreachable_order_ids[:5])}) and order dropping is disabled."
            ],
            "verification_passed": True,
            "verification_errors": [],
        }

    manager = pywrapcp.RoutingIndexManager(num_locations, num_vehicles, starts, ends)
    routing = pywrapcp.RoutingModel(manager)

    # 1. Distance callback (meters)
    def distance_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        if not return_to_depot and to_node == 0 and from_node != 0:
            return 0
        return int(distance_matrix_m[from_node][to_node])

    transit_cb_idx = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    # 2. Capacity dimension (scaled by 10 for 0.1 kg precision)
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

    # 3. Time dimension (scaled to tenths of a minute = 6s resolution, using ceil to match float ETA conservatively)
    time_scale = 10
    service_times = [0] + [max(0, int(o.get("service_duration_min", 5))) * time_scale for o in orders]

    def time_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        if not return_to_depot and to_node == 0 and from_node != 0:
            return service_times[from_node]
        if from_node == to_node:
            return service_times[from_node]
        # Compute conservative 0.1-minute ceiling directly from distance_matrix_m when reachable
        if reach[from_node][to_node]:
            leg_km = round(int(distance_matrix_m[from_node][to_node]) / 1000.0, 3)
            exact_decimin = int(math.ceil((leg_km / speed_kmh) * 60.0 * time_scale))
            return service_times[from_node] + max(1, exact_decimin)
        return service_times[from_node] + int(time_matrix_min[from_node][to_node]) * time_scale

    time_cb_idx = routing.RegisterTransitCallback(time_callback)
    horizon_min = 24 * 60 * time_scale
    routing.AddDimension(
        time_cb_idx,
        horizon_min,
        horizon_min,
        False,
        "Time",
    )
    time_dimension = routing.GetDimensionOrDie("Time")

    constraint_warnings: list[str] = []
    if unreachable_order_ids:
        constraint_warnings.append(
            f"{len(unreachable_order_ids)} unreachable order(s) excluded from routing: {', '.join(unreachable_order_ids[:8])}"
        )

    for loc_idx in range(1, num_locations):
        if loc_idx in start_node_set:
            continue
        order = locations[loc_idx]
        index = manager.NodeToIndex(loc_idx)
        e_min = parse_time_to_minutes(order["earliest_time"]) * time_scale
        l_min = parse_time_to_minutes(order["latest_time"]) * time_scale
        if e_min > l_min:
            raise ValueError(f"Order {order['order_id']} has invalid time window ({order['earliest_time']} > {order['latest_time']}).")
        time_dimension.CumulVar(index).SetRange(e_min, l_min)

    for v_idx, v in enumerate(vehicles):
        s_start = (
            int(vehicle_start_times_min[v_idx])
            if vehicle_start_times_min is not None
            else parse_time_to_minutes(v["shift_start"])
        ) * time_scale
        s_end = parse_time_to_minutes(v["shift_end"]) * time_scale
        if s_start > s_end:
            s_start = s_end
        start_idx = routing.Start(v_idx)
        end_idx = routing.End(v_idx)
        time_dimension.CumulVar(start_idx).SetRange(s_start, s_end)
        time_dimension.CumulVar(end_idx).SetRange(s_start, s_end)
        routing.AddVariableMinimizedByFinalizer(time_dimension.CumulVar(start_idx))
        routing.AddVariableMinimizedByFinalizer(time_dimension.CumulVar(end_idx))

    # 4. Explicitly forbid unreachable arcs at CP domain level (never rely on large penalty alone!)
    visit_candidates = [i for i in range(1, num_locations) if i not in start_node_set]
    for v_idx in range(num_vehicles):
        s_node = starts[v_idx]
        s_idx = routing.Start(v_idx)
        e_idx = routing.End(v_idx)
        for j in visit_candidates:
            j_idx = manager.NodeToIndex(j)
            if not reach[s_node][j]:
                routing.NextVar(s_idx).RemoveValue(j_idx)
            if return_to_depot and not reach[j][0]:
                routing.NextVar(j_idx).RemoveValue(e_idx)

    for i in visit_candidates:
        i_idx = manager.NodeToIndex(i)
        for j in visit_candidates:
            if i == j:
                continue
            if not reach[i][j]:
                routing.NextVar(i_idx).RemoveValue(manager.NodeToIndex(j))

    # 5. Priority-weighted disjunctions & hard exclusion of unreachable stops
    priority_mult = {"Urgent": 5, "High": 2, "Normal": 1}
    for loc_idx in visit_candidates:
        idx = manager.NodeToIndex(loc_idx)
        if loc_idx in unreachable_node_indices:
            routing.AddDisjunction([idx], 0)
            routing.ActiveVar(idx).SetValue(0)
        elif allow_order_dropping:
            order = locations[loc_idx]
            mult = priority_mult.get(order.get("priority", "Normal"), 1)
            penalty = int(unassigned_penalty_base * mult)
            routing.AddDisjunction([idx], penalty)

    # 6. Search parameters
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
            "total_orders": len(orders),
            "assigned_orders": 0,
            "assigned_order_ids": [],
            "unassigned_orders": [o["order_id"] for o in orders],
            "unreachable_orders": unreachable_order_ids,
            "unassigned_count": len(orders),
            "on_time_deliveries": 0,
            "on_time_pct": 0.0,
            "on_time_pct_all_orders": 0.0,
            "total_travel_time_min": 0.0,
            "execution_time_sec": round(time.perf_counter() - t0, 4),
            "constraint_warnings": constraint_warnings
            + ["Solver could not find a feasible solution under current capacity, shift, and time-window constraints."],
            "verification_passed": True,
            "verification_errors": [],
        }

    # Extract routes & evaluate via shared ETA service
    assigned_node_set: set[int] = set()
    routes: list[dict[str, Any]] = []

    for v_idx, vehicle in enumerate(vehicles):
        index = routing.Start(v_idx)
        stop_indices: list[int] = []
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            if node != 0 and node not in start_node_set:
                stop_indices.append(node)
                assigned_node_set.add(node)
            index = solution.Value(routing.NextVar(index))

        if stop_indices:
            start_node = starts[v_idx]
            start_t = (
                float(vehicle_start_times_min[v_idx])
                if vehicle_start_times_min is not None
                else float(parse_time_to_minutes(vehicle["shift_start"]))
            )
            init_load = float(vehicle_initial_loads[v_idx]) if vehicle_initial_loads else 0.0
            route_info = evaluate_route_schedule(
                vehicle=vehicle,
                stop_indices=stop_indices,
                locations=locations,
                distance_matrix_m=distance_matrix_m,
                speed_kmh=speed_kmh,
                return_to_depot=return_to_depot,
                start_loc_idx=start_node,
                start_time_min=start_t,
                initial_load=init_load,
                reachability_matrix=reach,
            )
            routes.append(route_info)

    assigned_order_ids = [s["order_id"] for r in routes for s in r["stops"]]
    unassigned_orders = [
        locations[i]["order_id"] for i in range(1, num_locations) if i not in assigned_node_set and i not in start_node_set
    ]
    if unassigned_orders:
        constraint_warnings.append(
            f"{len(unassigned_orders)} order(s) could not be assigned due to reachability, capacity, time-window, or shift limits."
        )

    ver_ok, ver_errors = verify_solution_feasibility(
        routes=routes,
        total_orders=len(visit_candidates),
        assigned_order_ids=assigned_order_ids,
        unassigned_order_ids=unassigned_orders,
    )
    if not ver_ok:
        constraint_warnings.extend(ver_errors)

    total_dist_km = round(sum(r["total_distance_km"] for r in routes), 3)
    assigned_count = sum(r["stop_count"] for r in routes)
    on_time_count = sum(r["on_time_count"] for r in routes)
    on_time_pct_assigned = round((on_time_count / assigned_count) * 100.0, 1) if assigned_count > 0 else 0.0
    on_time_pct_all = round((on_time_count / len(visit_candidates)) * 100.0, 1) if visit_candidates else 100.0

    return {
        "solver": "Google OR-Tools CVRPTW",
        "solver_status_code": status_code,
        "solver_status": status_label,
        "routes": routes,
        "total_distance_km": total_dist_km,
        "vehicles_used": len(routes),
        "total_orders": len(visit_candidates),
        "assigned_orders": assigned_count,
        "assigned_order_ids": assigned_order_ids,
        "unassigned_orders": unassigned_orders,
        "unreachable_orders": unreachable_order_ids,
        "unassigned_count": len(unassigned_orders),
        "on_time_deliveries": on_time_count,
        "on_time_pct": on_time_pct_assigned,
        "on_time_pct_all_orders": on_time_pct_all,
        "total_travel_time_min": round(sum(r["total_travel_time_min"] for r in routes), 1),
        "execution_time_sec": round(time.perf_counter() - t0, 4),
        "constraint_warnings": constraint_warnings,
        "verification_passed": ver_ok,
        "verification_errors": ver_errors,
    }
