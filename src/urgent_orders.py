"""Dynamic urgent order insertion and in-progress route re-optimisation."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from database.db import DatabaseManager
from src.distance_matrix import build_distance_and_time_matrix
from src.eta_calculator import compute_travel_minutes, evaluate_route_schedule
from src.fleet_manager import FleetManager
from src.optimizer import solve_cvrptw_ortools
from src.order_manager import OrderManager, minutes_to_time_str, parse_time_to_minutes
from src.route_manager import RouteManager


def handle_urgent_order_reoptimisation(
    db: DatabaseManager,
    new_order_payload: dict[str, Any],
    base_run: dict[str, Any] | None = None,
    graph_filename: str = "kurnool_drive.graphml",
) -> dict[str, Any]:
    """
    Validate and insert a new Urgent order, preserve any already-completed stops
    on active routes, re-optimise remaining deliveries with OR-Tools CVRPTW,
    and return a structured before-and-after comparison.
    """
    order_mgr = OrderManager(db)
    fleet_mgr = FleetManager(db)
    route_mgr = RouteManager(db)

    payload = dict(new_order_payload)
    payload["priority"] = "Urgent"
    payload["status"] = "Pending"
    created_order = order_mgr.create_order(payload)

    if base_run is None:
        base_run = route_mgr.get_latest_run()

    depot = base_run["depot"] if base_run else route_mgr.get_default_depot()
    speed_kmh = float(base_run["speed_kmh"]) if base_run else 28.0
    time_limit_sec = int(base_run["time_limit_sec"]) if base_run else 15
    return_to_depot = bool(base_run.get("return_to_depot", True)) if base_run else True

    enabled_vehicles = fleet_mgr.list_vehicles(enabled_only=True)
    if not enabled_vehicles:
        raise ValueError("No enabled vehicles available to absorb urgent order.")

    # Separate completed (Delivered) stops per vehicle from active/pending orders
    completed_by_vehicle: dict[str, list[dict[str, Any]]] = {v["vehicle_id"]: [] for v in enabled_vehicles}
    prev_routes_by_vid: dict[str, dict[str, Any]] = {}
    completed_order_ids: set[str] = set()

    if base_run:
        assignments = route_mgr.get_run_assignments(base_run["run_id"])
        delivered_ids = {a["order_id"] for a in assignments if a["delivery_status"] == "Delivered"}
        for r in base_run.get("routes", []):
            vid = r["vehicle_id"]
            prev_routes_by_vid[vid] = r
            for s in r.get("stops", []):
                if s["order_id"] in delivered_ids or s.get("delivery_status") == "Delivered":
                    s_copy = dict(s)
                    s_copy["delivery_status"] = "Delivered"
                    completed_by_vehicle.setdefault(vid, []).append(s_copy)
                    completed_order_ids.add(s["order_id"])

    # Candidate orders to route: all non-delivered, non-failed orders (including newly created urgent order)
    all_orders = order_mgr.list_orders()
    remaining_orders = [
        o
        for o in all_orders
        if o["order_id"] not in completed_order_ids and o["status"] not in ("Delivered", "Failed")
    ]

    # Build matrix over [depot] + remaining_orders + virtual current vehicle positions (if any completed stops)
    # To keep OR-Tools starts cleanly anchored at the vehicle's last completed stop without modifying matrix indices,
    # include last completed stop locations in the locations list if needed.
    virtual_start_orders: list[dict[str, Any]] = []
    vehicle_start_indices: list[int] = []
    vehicle_start_times: list[int] = []
    vehicle_init_loads: list[float] = []

    for v in enabled_vehicles:
        vid = v["vehicle_id"]
        done_stops = completed_by_vehicle.get(vid, [])
        if done_stops:
            last_stop = done_stops[-1]
            v_loc_idx = 1 + len(remaining_orders) + len(virtual_start_orders)
            virtual_start_orders.append(
                {
                    "order_id": f"__START_{vid}",
                    "customer_name": f"Current Position ({vid})",
                    "customer_address": last_stop["customer_address"],
                    "latitude": float(last_stop["latitude"]),
                    "longitude": float(last_stop["longitude"]),
                    "demand": 0.0,
                    "earliest_time": "00:00",
                    "latest_time": "23:59",
                    "service_duration_min": 0,
                    "priority": "Normal",
                }
            )
            vehicle_start_indices.append(v_loc_idx)
            vehicle_start_times.append(parse_time_to_minutes(last_stop["departure_time"]))
            vehicle_init_loads.append(sum(float(s["demand"]) for s in done_stops))
        else:
            vehicle_start_indices.append(0)
            vehicle_start_times.append(parse_time_to_minutes(v["shift_start"]))
            vehicle_init_loads.append(0.0)

    combined_locations_tail = remaining_orders + virtual_start_orders
    matrix_bundle = build_distance_and_time_matrix(
        depot=depot,
        orders=combined_locations_tail,
        speed_kmh=speed_kmh,
        graph_filename=graph_filename,
        use_disk_cache=True,
    )
    dist_m = matrix_bundle["distance_matrix_m"]
    time_m = matrix_bundle["time_matrix_min"]

    # Note: virtual start nodes have demand 0 and wide time windows so they act purely as current positions,
    # and we only want OR-Tools to visit real remaining_orders (indices 1..len(remaining_orders)).
    # Using solve_cvrptw_ortools directly on remaining_orders when no virtual start nodes exist is exact;
    # when virtual start nodes exist, run OR-Tools directly on combined_locations_tail with starts!
    # Wait: virtual start nodes are ALREADY starts in RoutingIndexManager, so OR-Tools will never visit them twice!
    opt_raw = solve_cvrptw_ortools(
        depot=depot,
        orders=combined_locations_tail,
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
    )

    # Reconstruct full combined routes (preserved completed stops + newly optimised pending stops)
    locations = [depot] + combined_locations_tail
    new_routes: list[dict[str, Any]] = []
    routes_by_vid = {r["vehicle_id"]: r for r in opt_raw["routes"]}

    for v_idx, v in enumerate(enabled_vehicles):
        vid = v["vehicle_id"]
        done_stops = completed_by_vehicle.get(vid, [])
        opt_route = routes_by_vid.get(vid)
        pending_stop_indices = [
            idx
            for idx in (opt_route["stop_indices"] if opt_route else [])
            if 1 <= idx <= len(remaining_orders)
        ]

        if not done_stops and not pending_stop_indices:
            continue

        if not done_stops:
            # Standard depot-to-depot route evaluation
            full_route = evaluate_route_schedule(
                vehicle=v,
                stop_indices=pending_stop_indices,
                locations=locations,
                distance_matrix_m=dist_m,
                speed_kmh=speed_kmh,
                return_to_depot=return_to_depot,
            )
            new_routes.append(full_route)
            continue

        # Merge preserved completed stops + newly scheduled pending stops from last completed stop
        merged_stops: list[dict[str, Any]] = []
        cum_dist_km = 0.0
        total_travel_min = 0.0
        total_load = 0.0
        on_time_count = 0

        for seq, ds in enumerate(done_stops, start=1):
            s_copy = dict(ds)
            s_copy["stop_sequence"] = seq
            cum_dist_km = round(cum_dist_km + float(s_copy["leg_distance_km"]), 3)
            s_copy["cumulative_distance_km"] = cum_dist_km
            total_travel_min += float(s_copy["leg_travel_min"])
            total_load += float(s_copy["demand"])
            if s_copy.get("on_time", True):
                on_time_count += 1
            merged_stops.append(s_copy)

        prev_loc_idx = vehicle_start_indices[v_idx]
        curr_time_min = float(vehicle_start_times[v_idx])

        for offset, loc_idx in enumerate(pending_stop_indices, start=len(done_stops) + 1):
            order = locations[loc_idx]
            leg_m = int(dist_m[prev_loc_idx][loc_idx])
            leg_km = round(leg_m / 1000.0, 3)
            travel_min = compute_travel_minutes(leg_km, speed_kmh)
            arrival_min = curr_time_min + travel_min
            earliest_min = float(parse_time_to_minutes(order["earliest_time"]))
            latest_min = float(parse_time_to_minutes(order["latest_time"]))
            service_start = max(arrival_min, earliest_min)
            on_time = service_start <= latest_min + 1e-6
            if on_time:
                on_time_count += 1
            service_dur = int(order.get("service_duration_min", 5))
            dep_min = service_start + service_dur

            cum_dist_km = round(cum_dist_km + leg_km, 3)
            total_travel_min += travel_min
            total_load += float(order["demand"])

            merged_stops.append(
                {
                    "stop_sequence": offset,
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
                    "arrival_min": round(service_start, 1),
                    "arrival_time": minutes_to_time_str(round(service_start)),
                    "departure_time": minutes_to_time_str(round(dep_min)),
                    "leg_distance_km": leg_km,
                    "cumulative_distance_km": cum_dist_km,
                    "leg_travel_min": round(travel_min, 1),
                    "on_time": bool(on_time),
                    "delivery_status": "Assigned",
                }
            )
            curr_time_min = dep_min
            prev_loc_idx = loc_idx

        return_leg_km = 0.0
        if return_to_depot:
            ret_m = int(dist_m[prev_loc_idx][0])
            return_leg_km = round(ret_m / 1000.0, 3)
            ret_min = compute_travel_minutes(return_leg_km, speed_kmh)
            cum_dist_km = round(cum_dist_km + return_leg_km, 3)
            total_travel_min += ret_min
            curr_time_min += ret_min

        cap = float(v["max_capacity"])
        new_routes.append(
            {
                "vehicle_id": vid,
                "registration_number": v["registration_number"],
                "vehicle_type": v["vehicle_type"],
                "driver_name": v["driver_name"],
                "driver_contact": v["driver_contact"],
                "max_capacity": cap,
                "total_load": round(total_load, 2),
                "capacity_utilisation_pct": round((total_load / cap) * 100.0, 1) if cap > 0 else 0.0,
                "total_distance_km": round(cum_dist_km, 3),
                "return_leg_km": return_leg_km,
                "total_travel_time_min": round(total_travel_min, 1),
                "shift_start": v["shift_start"],
                "shift_end": v["shift_end"],
                "estimated_finish_time": minutes_to_time_str(round(curr_time_min)),
                "within_shift": curr_time_min <= parse_time_to_minutes(v["shift_end"]) + 1e-6,
                "stop_count": len(merged_stops),
                "on_time_count": on_time_count,
                "stops": merged_stops,
                "stop_indices": pending_stop_indices,
            }
        )

    # Filter out any virtual start IDs from unassigned list
    real_unassigned = [
        oid for oid in opt_raw["unassigned_orders"] if not str(oid).startswith("__START_")
    ]

    new_total_dist = round(sum(r["total_distance_km"] for r in new_routes), 3)
    prev_total_dist = float(base_run["optimised_distance_km"]) if base_run else new_total_dist
    delta_dist = round(new_total_dist - prev_total_dist, 3)

    assigned_total = sum(r["stop_count"] for r in new_routes)
    on_time_total = sum(r["on_time_count"] for r in new_routes)
    on_time_pct = round((on_time_total / assigned_total) * 100.0, 1) if assigned_total > 0 else 0.0

    # Identify which vehicle picked up the urgent order and which routes changed sequence
    assigned_vehicle_id = None
    urgent_stop_eta = None
    affected_vehicles: list[str] = []
    sequence_changes: list[dict[str, Any]] = []

    for r in new_routes:
        vid = r["vehicle_id"]
        new_seq = [s["order_id"] for s in r["stops"]]
        prev_r = prev_routes_by_vid.get(vid)
        prev_seq = [s["order_id"] for s in prev_r["stops"]] if prev_r else []
        prev_dist = float(prev_r["total_distance_km"]) if prev_r else 0.0

        for s in r["stops"]:
            if s["order_id"] == created_order["order_id"]:
                assigned_vehicle_id = vid
                urgent_stop_eta = s["arrival_time"]

        if new_seq != prev_seq:
            affected_vehicles.append(vid)
            sequence_changes.append(
                {
                    "vehicle_id": vid,
                    "driver_name": r["driver_name"],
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
    saved_km = round(baseline_dist - new_total_dist, 3)
    saved_pct = round((saved_km / baseline_dist) * 100.0, 2) if baseline_dist > 0 else 0.0

    new_bundle = {
        "run_id": new_run_id,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "depot": depot,
        "distance_mode": matrix_bundle["distance_mode"],
        "graph_meta": matrix_bundle["graph_meta"],
        "matrix_build_sec": matrix_bundle["matrix_build_sec"],
        "speed_kmh": speed_kmh,
        "time_limit_sec": time_limit_sec,
        "return_to_depot": return_to_depot,
        "solver_status": opt_raw["solver_status"],
        "solver_status_code": opt_raw["solver_status_code"],
        "total_orders": len(remaining_orders) + len(completed_order_ids),
        "assigned_orders": assigned_total,
        "unassigned_orders": real_unassigned,
        "unassigned_count": len(real_unassigned),
        "vehicles_used": len(new_routes),
        "baseline_distance_km": baseline_dist,
        "optimised_distance_km": new_total_dist,
        "distance_saved_km": saved_km,
        "distance_saved_pct": saved_pct,
        "baseline_on_time_pct": float(base_run["baseline_on_time_pct"]) if base_run else on_time_pct,
        "optimised_on_time_pct": on_time_pct,
        "baseline_exec_sec": float(base_run["baseline_exec_sec"]) if base_run else 0.0,
        "solver_exec_sec": opt_raw["execution_time_sec"],
        "total_travel_time_min": round(sum(r["total_travel_time_min"] for r in new_routes), 1),
        "constraint_warnings": opt_raw["constraint_warnings"],
        "routes": new_routes,
        "notes": f"Urgent re-optimisation for {created_order['order_id']}",
    }
    route_mgr.save_run(new_bundle)

    # Restore Delivered statuses for preserved completed orders
    if completed_order_ids:
        for oid in completed_order_ids:
            route_mgr.update_assignment_status(new_run_id, oid, "Delivered")

    comparison = {
        "urgent_order": created_order,
        "assigned_vehicle_id": assigned_vehicle_id,
        "urgent_stop_eta": urgent_stop_eta,
        "previous_run_id": base_run["run_id"] if base_run else None,
        "new_run_id": new_run_id,
        "previous_distance_km": prev_total_dist,
        "new_distance_km": new_total_dist,
        "additional_distance_km": delta_dist,
        "preserved_completed_count": len(completed_order_ids),
        "affected_vehicles": affected_vehicles,
        "sequence_changes": sequence_changes,
        "new_bundle": new_bundle,
    }

    db.execute(
        """
        INSERT INTO urgent_events (
            order_id, previous_run_id, new_run_id, affected_vehicles,
            prev_distance_km, new_distance_km, delta_distance_km, summary_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            created_order["order_id"],
            comparison["previous_run_id"],
            new_run_id,
            ", ".join(affected_vehicles) if affected_vehicles else "None",
            prev_total_dist,
            new_total_dist,
            delta_dist,
            json.dumps({k: v for k, v in comparison.items() if k != "new_bundle"}),
        ),
    )

    return comparison

