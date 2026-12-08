"""Dynamic urgent order insertion with explicit vehicle-state tracking and atomic DB transactions."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from database.db import DatabaseManager
from src.distance_matrix import build_distance_and_time_matrix
from src.eta_calculator import evaluate_route_schedule
from src.fleet_manager import FleetManager
from src.optimizer import solve_cvrptw_ortools
from src.order_manager import (
    OrderManager,
    minutes_to_time_str,
    parse_time_to_minutes,
    validate_order_payload,
)
from src.route_manager import RouteManager

VEHICLE_OPERATIONAL_STATES = (
    "At depot",
    "Travelling",
    "At delivery location",
    "Waiting",
    "Completed",
    "Unavailable",
)


@dataclass
class VehicleState:
    """Explicit mid-shift state of a delivery vehicle for dynamic re-optimisation."""

    vehicle_id: str
    status: str  # One of VEHICLE_OPERATIONAL_STATES
    current_lat: float
    current_lon: float
    current_time_min: int
    shift_end_min: int
    completed_stops: list[dict[str, Any]]
    current_target_stop: dict[str, Any] | None
    remaining_stops: list[dict[str, Any]]
    committed_load: float
    available_capacity: float
    reopt_start_lat: float
    reopt_start_lon: float
    reopt_start_time_min: int
    is_simulated: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_vehicle_states(
    depot: dict[str, Any],
    vehicles: list[dict[str, Any]],
    base_run: dict[str, Any] | None,
    assignments: list[dict[str, Any]],
    sim_time_min: int | None = None,
) -> dict[str, VehicleState]:
    """
    Construct explicit VehicleState objects from persisted route assignments and
    a simulated dispatch clock (or inferred from completed stops if clock is omitted).
    """
    status_by_order = {a["order_id"]: a["delivery_status"] for a in assignments}
    routes_by_vid = {r["vehicle_id"]: r for r in (base_run.get("routes", []) if base_run else [])}
    states: dict[str, VehicleState] = {}

    for v in vehicles:
        vid = v["vehicle_id"]
        max_cap = float(v["max_capacity"])
        shift_start_min = parse_time_to_minutes(v["shift_start"])
        shift_end_min = parse_time_to_minutes(v["shift_end"])

        if v.get("is_enabled", 1) == 0 or v.get("status") in ("Disabled", "Maintenance"):
            states[vid] = VehicleState(
                vehicle_id=vid,
                status="Unavailable",
                current_lat=float(v.get("start_lat", depot["latitude"])),
                current_lon=float(v.get("start_lon", depot["longitude"])),
                current_time_min=shift_start_min,
                shift_end_min=shift_end_min,
                completed_stops=[],
                current_target_stop=None,
                remaining_stops=[],
                committed_load=0.0,
                available_capacity=0.0,
                reopt_start_lat=float(depot["latitude"]),
                reopt_start_lon=float(depot["longitude"]),
                reopt_start_time_min=shift_end_min,
            )
            continue

        route = routes_by_vid.get(vid)
        if not route or not route.get("stops"):
            cur_t = max(shift_start_min, sim_time_min) if sim_time_min is not None else shift_start_min
            states[vid] = VehicleState(
                vehicle_id=vid,
                status="At depot",
                current_lat=float(depot["latitude"]),
                current_lon=float(depot["longitude"]),
                current_time_min=cur_t,
                shift_end_min=shift_end_min,
                completed_stops=[],
                current_target_stop=None,
                remaining_stops=[],
                committed_load=0.0,
                available_capacity=max_cap,
                reopt_start_lat=float(depot["latitude"]),
                reopt_start_lon=float(depot["longitude"]),
                reopt_start_time_min=cur_t,
            )
            continue

        stops = route["stops"]
        completed: list[dict[str, Any]] = []
        non_completed: list[dict[str, Any]] = []

        for s in stops:
            st_val = status_by_order.get(s["order_id"], s.get("delivery_status", "Assigned"))
            if st_val == "Delivered":
                sc = dict(s)
                sc["delivery_status"] = "Delivered"
                completed.append(sc)
            else:
                non_completed.append(dict(s))

        if not non_completed:
            last_s = completed[-1]
            dep_m = parse_time_to_minutes(last_s["departure_time"])
            cur_t = max(dep_m, sim_time_min) if sim_time_min is not None else dep_m
            done_load = sum(float(s["demand"]) for s in completed)
            states[vid] = VehicleState(
                vehicle_id=vid,
                status="Completed",
                current_lat=float(depot["latitude"]),
                current_lon=float(depot["longitude"]),
                current_time_min=cur_t,
                shift_end_min=shift_end_min,
                completed_stops=completed,
                current_target_stop=None,
                remaining_stops=[],
                committed_load=done_load,
                available_capacity=max(0.0, max_cap - done_load),
                reopt_start_lat=float(last_s["latitude"]),
                reopt_start_lon=float(last_s["longitude"]),
                reopt_start_time_min=cur_t,
            )
            continue

        # Determine if vehicle is currently Travelling / At delivery location / Waiting on first non-completed stop
        next_stop = non_completed[0]
        next_status_db = status_by_order.get(next_stop["order_id"], next_stop.get("delivery_status", "Assigned"))
        arr_m = parse_time_to_minutes(next_stop["arrival_time"])
        svc_m = parse_time_to_minutes(next_stop.get("service_start_time", next_stop["arrival_time"]))
        dep_m = parse_time_to_minutes(next_stop["departure_time"])

        prev_lat = float(completed[-1]["latitude"]) if completed else float(depot["latitude"])
        prev_lon = float(completed[-1]["longitude"]) if completed else float(depot["longitude"])
        prev_dep = parse_time_to_minutes(completed[-1]["departure_time"]) if completed else shift_start_min

        # Vehicle is committed to next_stop if DB marks it In Transit OR sim_time is past prev_dep
        effective_clock = sim_time_min if sim_time_min is not None else (
            max(prev_dep, arr_m - 5) if next_status_db == "In Transit" else prev_dep
        )
        is_travelling_or_serving = (next_status_db == "In Transit") or (
            sim_time_min is not None and sim_time_min > prev_dep
        )

        if is_travelling_or_serving:
            if effective_clock < arr_m:
                op_state = "Travelling"
                span = max(1, arr_m - prev_dep)
                frac = max(0.0, min(1.0, (effective_clock - prev_dep) / span))
                cur_lat = prev_lat + frac * (float(next_stop["latitude"]) - prev_lat)
                cur_lon = prev_lon + frac * (float(next_stop["longitude"]) - prev_lon)
            elif effective_clock < svc_m:
                op_state = "Waiting"
                cur_lat = float(next_stop["latitude"])
                cur_lon = float(next_stop["longitude"])
            else:
                op_state = "At delivery location"
                cur_lat = float(next_stop["latitude"])
                cur_lon = float(next_stop["longitude"])

            committed_target = dict(next_stop)
            committed_target["delivery_status"] = "In Transit" if op_state == "Travelling" else "Assigned"
            remaining = non_completed[1:]
            committed_load = sum(float(s["demand"]) for s in completed) + float(committed_target["demand"])
            reopt_lat = float(committed_target["latitude"])
            reopt_lon = float(committed_target["longitude"])
            reopt_time = max(dep_m, effective_clock)
        else:
            op_state = "At depot" if not completed else "Waiting"
            cur_lat = prev_lat
            cur_lon = prev_lon
            committed_target = None
            remaining = non_completed
            committed_load = sum(float(s["demand"]) for s in completed)
            reopt_lat = prev_lat
            reopt_lon = prev_lon
            reopt_time = max(prev_dep, effective_clock)

        states[vid] = VehicleState(
            vehicle_id=vid,
            status=op_state,
            current_lat=round(cur_lat, 6),
            current_lon=round(cur_lon, 6),
            current_time_min=int(effective_clock),
            shift_end_min=shift_end_min,
            completed_stops=completed,
            current_target_stop=committed_target,
            remaining_stops=remaining,
            committed_load=round(committed_load, 2),
            available_capacity=round(max(0.0, max_cap - committed_load), 2),
            reopt_start_lat=reopt_lat,
            reopt_start_lon=reopt_lon,
            reopt_start_time_min=int(reopt_time),
        )

    return states


def handle_urgent_order_reoptimisation(
    db: DatabaseManager,
    new_order_payload: dict[str, Any],
    base_run: dict[str, Any] | None = None,
    graph_filename: str = "kurnool_drive.graphml",
    sim_time_str: str | None = None,
) -> dict[str, Any]:
    """
    Validate a new Urgent order, compute current vehicle states, preserve completed
    and currently committed in-transit stops, re-optimise remaining deliveries in memory,
    and atomically commit to SQLite ONLY if the urgent order is feasibly assigned.
    """
    order_mgr = OrderManager(db)
    fleet_mgr = FleetManager(db)
    route_mgr = RouteManager(db)

    payload = dict(new_order_payload)
    payload["priority"] = "Urgent"
    payload["status"] = "Pending"
    ok, errs, cleaned_order = validate_order_payload(payload)
    if not ok:
        raise ValueError("; ".join(errs))

    if order_mgr.get_order(cleaned_order["order_id"]) is not None:
        raise ValueError(f"Duplicate Order ID '{cleaned_order['order_id']}' already exists.")

    if base_run is None:
        base_run = route_mgr.get_latest_run()

    depot = base_run["depot"] if base_run else route_mgr.get_default_depot()
    speed_kmh = float(base_run["speed_kmh"]) if base_run else 28.0
    time_limit_sec = int(base_run["time_limit_sec"]) if base_run else 15
    return_to_depot = bool(base_run.get("return_to_depot", True)) if base_run else True

    enabled_vehicles = fleet_mgr.list_vehicles(enabled_only=True)
    if not enabled_vehicles:
        raise ValueError("No enabled vehicles available to absorb urgent order.")

    assignments = route_mgr.get_run_assignments(base_run["run_id"]) if base_run else []
    sim_time_min = parse_time_to_minutes(sim_time_str) if sim_time_str else None
    vehicle_states = build_vehicle_states(
        depot=depot,
        vehicles=enabled_vehicles,
        base_run=base_run,
        assignments=assignments,
        sim_time_min=sim_time_min,
    )

    locked_order_ids: set[str] = set()
    preserved_by_vehicle: dict[str, list[dict[str, Any]]] = {}
    prev_routes_by_vid: dict[str, dict[str, Any]] = {
        r["vehicle_id"]: r for r in (base_run.get("routes", []) if base_run else [])
    }

    for vid, vs in vehicle_states.items():
        locked = list(vs.completed_stops)
        if vs.current_target_stop is not None:
            locked.append(vs.current_target_stop)
        preserved_by_vehicle[vid] = locked
        for s in locked:
            locked_order_ids.add(s["order_id"])

    all_orders = order_mgr.list_orders()
    remaining_orders = [
        o
        for o in all_orders
        if o["order_id"] not in locked_order_ids and o["status"] not in ("Delivered", "Failed")
    ] + [cleaned_order]

    # Build virtual start nodes for vehicles whose re-opt origin is not the depot
    virtual_start_orders: list[dict[str, Any]] = []
    vehicle_start_indices: list[int] = []
    vehicle_start_times: list[int] = []
    vehicle_init_loads: list[float] = []

    for v in enabled_vehicles:
        vid = v["vehicle_id"]
        vs = vehicle_states[vid]
        if preserved_by_vehicle[vid]:
            v_loc_idx = 1 + len(remaining_orders) + len(virtual_start_orders)
            virtual_start_orders.append(
                {
                    "order_id": f"__START_{vid}",
                    "customer_name": f"Vehicle State Anchor ({vid})",
                    "customer_address": "In-route position",
                    "latitude": vs.reopt_start_lat,
                    "longitude": vs.reopt_start_lon,
                    "demand": 0.0,
                    "earliest_time": "00:00",
                    "latest_time": "23:59",
                    "service_duration_min": 0,
                    "priority": "Normal",
                }
            )
            vehicle_start_indices.append(v_loc_idx)
        else:
            vehicle_start_indices.append(0)
        vehicle_start_times.append(vs.reopt_start_time_min)
        vehicle_init_loads.append(vs.committed_load)

    combined_tail = remaining_orders + virtual_start_orders
    matrix_bundle = build_distance_and_time_matrix(
        depot=depot,
        orders=combined_tail,
        speed_kmh=speed_kmh,
        graph_filename=graph_filename,
        use_disk_cache=True,
    )
    dist_m = matrix_bundle["distance_matrix_m"]
    time_m = matrix_bundle["time_matrix_min"]
    reach_m = matrix_bundle["reachability_matrix"]

    opt_raw = solve_cvrptw_ortools(
        depot=depot,
        orders=combined_tail,
        vehicles=enabled_vehicles,
        distance_matrix_m=dist_m,
        time_matrix_min=time_m,
        speed_kmh=speed_kmh,
        time_limit_sec=time_limit_sec,
        return_to_depot=return_to_depot,
        allow_order_dropping=True,
        vehicle_starts=vehicle_start_indices if virtual_start_orders else None,
        vehicle_start_times_min=vehicle_start_times if virtual_start_orders else None,
        vehicle_initial_loads=vehicle_init_loads if virtual_start_orders else None,
        reachability_matrix=reach_m,
    )

    locations = [depot] + combined_tail
    routes_by_vid = {r["vehicle_id"]: r for r in opt_raw["routes"]}
    new_routes: list[dict[str, Any]] = []

    for v_idx, v in enumerate(enabled_vehicles):
        vid = v["vehicle_id"]
        locked_stops = preserved_by_vehicle[vid]
        opt_route = routes_by_vid.get(vid)
        pending_stop_indices = [
            idx
            for idx in (opt_route["stop_indices"] if opt_route else [])
            if 1 <= idx <= len(remaining_orders)
        ]

        if not locked_stops and not pending_stop_indices:
            continue

        full_route = evaluate_route_schedule(
            vehicle=v,
            stop_indices=pending_stop_indices,
            locations=locations,
            distance_matrix_m=dist_m,
            speed_kmh=speed_kmh,
            return_to_depot=return_to_depot,
            start_loc_idx=vehicle_start_indices[v_idx],
            start_time_min=float(vehicle_start_times[v_idx]),
            initial_load=float(vehicle_init_loads[v_idx]),
            preserved_completed_stops=locked_stops,
            reachability_matrix=reach_m,
        )
        new_routes.append(full_route)

    # Check if the urgent order itself was feasibly assigned
    assigned_vehicle_id = None
    urgent_stop_eta = None
    for r in new_routes:
        for s in r["stops"]:
            if s["order_id"] == cleaned_order["order_id"]:
                assigned_vehicle_id = r["vehicle_id"]
                urgent_stop_eta = s["arrival_time"]
                break

    if assigned_vehicle_id is None:
        # Feasibility gate: do NOT mutate DB when urgent order cannot be feasibly served!
        return {
            "assigned": False,
            "database_rolled_back": True,
            "reason": (
                f"Urgent order {cleaned_order['order_id']} could not be feasibly assigned under current "
                "vehicle capacities, reachability, shift limits, or delivery time windows."
            ),
            "urgent_order": cleaned_order,
            "assigned_vehicle_id": None,
            "urgent_stop_eta": None,
            "previous_run_id": base_run["run_id"] if base_run else None,
            "new_run_id": None,
            "previous_distance_km": float(base_run["optimised_distance_km"]) if base_run else 0.0,
            "new_distance_km": float(base_run["optimised_distance_km"]) if base_run else 0.0,
            "additional_distance_km": 0.0,
            "preserved_completed_count": sum(len(vs.completed_stops) for vs in vehicle_states.values()),
            "committed_in_transit_count": sum(
                1 for vs in vehicle_states.values() if vs.current_target_stop is not None
            ),
            "affected_vehicles": [],
            "sequence_changes": [],
            "vehicle_states": {vid: vs.to_dict() for vid, vs in vehicle_states.items()},
        }

    real_unassigned = [
        oid for oid in opt_raw["unassigned_orders"] if not str(oid).startswith("__START_")
    ]
    new_total_dist = round(sum(r["total_distance_km"] for r in new_routes), 3)
    prev_total_dist = float(base_run["optimised_distance_km"]) if base_run else new_total_dist
    delta_dist = round(new_total_dist - prev_total_dist, 3)

    assigned_total = sum(r["stop_count"] for r in new_routes)
    on_time_total = sum(r["on_time_count"] for r in new_routes)
    on_time_pct = round((on_time_total / assigned_total) * 100.0, 1) if assigned_total > 0 else 0.0

    affected_vehicles: list[str] = []
    sequence_changes: list[dict[str, Any]] = []
    for r in new_routes:
        vid = r["vehicle_id"]
        new_seq = [s["order_id"] for s in r["stops"]]
        prev_r = prev_routes_by_vid.get(vid)
        prev_seq = [s["order_id"] for s in prev_r["stops"]] if prev_r else []
        prev_dist = float(prev_r["total_distance_km"]) if prev_r else 0.0
        if new_seq != prev_seq:
            affected_vehicles.append(vid)
            sequence_changes.append(
                {
                    "vehicle_id": vid,
                    "driver_name": r["driver_name"],
                    "vehicle_state": vehicle_states[vid].status,
                    "prev_stops": len(prev_seq),
                    "new_stops": len(new_seq),
                    "prev_distance_km": prev_dist,
                    "new_distance_km": r["total_distance_km"],
                    "delta_distance_km": round(r["total_distance_km"] - prev_dist, 3),
                    "prev_sequence": " -> ".join(prev_seq) if prev_seq else "(idle)",
                    "new_sequence": " -> ".join(new_seq),
                }
            )

    new_run_id = f"RUN-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    baseline_dist = float(base_run["baseline_distance_km"]) if base_run else new_total_dist
    saved_km = round(baseline_dist - new_total_dist, 3) if baseline_dist > 0 else 0.0
    saved_pct = round((saved_km / baseline_dist) * 100.0, 2) if baseline_dist > 0 else 0.0

    new_bundle = {
        "run_id": new_run_id,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "depot": depot,
        "distance_mode": matrix_bundle["distance_mode"],
        "distance_methodology": matrix_bundle["distance_methodology"],
        "graph_meta": matrix_bundle["graph_meta"],
        "matrix_build_sec": matrix_bundle["matrix_build_sec"],
        "speed_kmh": speed_kmh,
        "time_limit_sec": time_limit_sec,
        "return_to_depot": return_to_depot,
        "solver_status": opt_raw["solver_status"],
        "solver_status_code": opt_raw["solver_status_code"],
        "total_orders": len(remaining_orders) + len(locked_order_ids),
        "assigned_orders": assigned_total,
        "unassigned_orders": real_unassigned,
        "unassigned_count": len(real_unassigned),
        "vehicles_used": len(new_routes),
        "baseline_distance_km": baseline_dist,
        "optimised_distance_km": new_total_dist,
        "distance_saved_km": saved_km,
        "distance_saved_pct": saved_pct,
        "comparison_valid": bool(base_run.get("comparison_valid", True)) if base_run else False,
        "baseline_on_time_pct": float(base_run["baseline_on_time_pct"]) if base_run else on_time_pct,
        "optimised_on_time_pct": on_time_pct,
        "baseline_exec_sec": float(base_run["baseline_exec_sec"]) if base_run else 0.0,
        "solver_exec_sec": opt_raw["execution_time_sec"],
        "total_travel_time_min": round(sum(r["total_travel_time_min"] for r in new_routes), 1),
        "constraint_warnings": opt_raw["constraint_warnings"],
        "routes": new_routes,
        "notes": f"Urgent re-optimisation for {cleaned_order['order_id']}",
    }

    comparison = {
        "assigned": True,
        "database_rolled_back": False,
        "urgent_order": cleaned_order,
        "assigned_vehicle_id": assigned_vehicle_id,
        "urgent_stop_eta": urgent_stop_eta,
        "previous_run_id": base_run["run_id"] if base_run else None,
        "new_run_id": new_run_id,
        "previous_distance_km": prev_total_dist,
        "new_distance_km": new_total_dist,
        "additional_distance_km": delta_dist,
        "preserved_completed_count": sum(len(vs.completed_stops) for vs in vehicle_states.values()),
        "committed_in_transit_count": sum(
            1 for vs in vehicle_states.values() if vs.current_target_stop is not None
        ),
        "affected_vehicles": affected_vehicles,
        "sequence_changes": sequence_changes,
        "vehicle_states": {vid: vs.to_dict() for vid, vs in vehicle_states.items()},
        "new_bundle": new_bundle,
    }

    def _insert_order_and_event(conn: Any) -> None:
        conn.execute(
            """
            INSERT INTO orders (
                order_id, customer_name, customer_address, latitude, longitude,
                demand, earliest_time, latest_time, service_duration_min,
                priority, status, customer_phone, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned_order["order_id"],
                cleaned_order["customer_name"],
                cleaned_order["customer_address"],
                cleaned_order["latitude"],
                cleaned_order["longitude"],
                cleaned_order["demand"],
                cleaned_order["earliest_time"],
                cleaned_order["latest_time"],
                cleaned_order["service_duration_min"],
                cleaned_order["priority"],
                "Assigned",
                cleaned_order["customer_phone"],
                cleaned_order["is_demo"],
            ),
        )
        conn.execute(
            """
            INSERT INTO urgent_events (
                order_id, previous_run_id, new_run_id, affected_vehicles,
                prev_distance_km, new_distance_km, delta_distance_km, summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned_order["order_id"],
                comparison["previous_run_id"],
                new_run_id,
                ", ".join(affected_vehicles) if affected_vehicles else "None",
                prev_total_dist,
                new_total_dist,
                delta_dist,
                json.dumps({k: v for k, v in comparison.items() if k != "new_bundle"}),
            ),
        )

    # Single atomic transaction: if anything fails, SQLite rolls back order + run + assignments + urgent_event!
    route_mgr.save_run(new_bundle, extra_sql_fn=_insert_order_and_event)

    return comparison
