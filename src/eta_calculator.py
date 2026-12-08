"""Shared travel-time, physical arrival, waiting duration, service start, and schedule evaluation service."""

from __future__ import annotations

from typing import Any

from src.order_manager import minutes_to_time_str, parse_time_to_minutes
from src.time_utils import minutes_to_12h_str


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
    service_completion_min = service_start_min + float(service_duration_min)
    departure_min = service_completion_min
    is_on_time = service_start_min <= latest_min + 1e-6

    return {
        "leg_travel_min": round(travel_min, 1),
        "arrival_min": round(arrival_min, 2),
        "arrival_time": minutes_to_time_str(round(arrival_min)),
        "waiting_minutes": round(waiting_min, 1),
        "service_start_min": round(service_start_min, 2),
        "service_start_time": minutes_to_time_str(round(service_start_min)),
        "service_duration_minutes": int(service_duration_min),
        "service_completion_min": round(service_completion_min, 2),
        "service_completion_time": minutes_to_time_str(round(service_completion_min)),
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
                "service_completion_min": timing["service_completion_min"],
                "service_completion_time": timing["service_completion_time"],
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


def _resolve_driver_validity(
    driver_id: str | None,
    driver_name: str,
    drivers_by_id: dict[str, dict[str, Any]],
) -> tuple[bool, dict[str, Any] | None, str]:
    """Validate whether a vehicle or route has an active, available assigned driver."""
    clean_name = str(driver_name or "").strip()
    if driver_id and driver_id in drivers_by_id:
        drv = drivers_by_id[driver_id]
        if drv.get("status") != "Active":
            return False, drv, f"Assigned driver {drv['name']} ({driver_id}) is {drv.get('status')}"
        if int(drv.get("is_available", 1)) != 1:
            return False, drv, f"Assigned driver {drv['name']} ({driver_id}) is marked unavailable"
        return True, drv, ""

    if drivers_by_id:
        if not driver_id:
            if not clean_name or clean_name.lower() in ("unassigned", "none", "n/a", "-"):
                return False, None, "No driver assigned"
            return False, None, f"Driver '{clean_name}' is not registered with a valid active Driver ID"
        return False, None, f"Assigned Driver ID '{driver_id}' not found in active driver registry"

    if not clean_name or clean_name.lower() in ("unassigned", "none", "n/a", "-"):
        return False, None, "No driver assigned"
    return True, None, ""


def evaluate_run_tracking_state(
    run_bundle: dict[str, Any],
    vehicles: list[dict[str, Any]],
    drivers: list[dict[str, Any]],
    assignments: list[dict[str, Any]],
    sim_time_min: int,
    all_orders: list[dict[str, Any]] | None = None,
    preserve_db_completed: bool = False,
) -> dict[str, Any]:
    """
    Centralised simulation engine computing stop statuses, simulated vehicle positions,
    remaining distances, ETAs, driver metrics, fleet/driver warnings, and outstanding delivery reasons
    for a given simulated time (minutes since midnight).
    """
    depot = run_bundle.get("depot", {})
    depot_id = depot.get("id")
    depot_lat = float(depot.get("latitude", 0.0))
    depot_lon = float(depot.get("longitude", 0.0))
    return_to_depot = bool(run_bundle.get("return_to_depot", True))

    vehicles_by_id = {v["vehicle_id"]: v for v in vehicles}
    drivers_by_id = {d["driver_id"]: d for d in drivers}
    assign_by_order = {a["order_id"]: a for a in assignments}
    assign_driver_by_vid = {a["vehicle_id"]: a.get("driver_id") for a in assignments if a.get("driver_id")}
    orders_by_id = {o["order_id"]: o for o in (all_orders or [])}

    warnings: list[str] = []

    # Active vehicles in fleet at the run's warehouse (must be enabled, active status, AND have valid active driver)
    active_vehicles_count = 0
    for v in vehicles:
        if v.get("is_enabled", 1) != 1 or v.get("status") not in ("Active", "In Transit"):
            continue
        if depot_id and v.get("warehouse_id") and v["warehouse_id"] != depot_id:
            continue
        drv_ok, _, drv_err = _resolve_driver_validity(v.get("driver_id"), v.get("driver_name", ""), drivers_by_id)
        if drv_ok:
            active_vehicles_count += 1
        else:
            warnings.append(
                f"Vehicle {v['vehicle_id']} ({v.get('registration_number', 'N/A')}): {drv_err} — excluded from active delivery vehicles."
            )

    seen_route_vehicles: set[str] = set()
    seen_route_drivers: dict[str, str] = {}
    vehicle_states: list[dict[str, Any]] = []
    driver_summary_map: dict[str, dict[str, Any]] = {}
    outstanding_stops: list[dict[str, Any]] = []
    computed_by_order: dict[str, dict[str, Any]] = {}

    dispatched_vehicles_count = 0
    vehicles_in_transit_count = 0
    total_assigned_stops = 0
    completed_stops_total = 0
    in_transit_stops_total = 0
    pending_stops_total = 0
    failed_stops_total = 0
    delayed_stops_total = 0
    dispatched_vehicle_ids: set[str] = set()

    for route in run_bundle.get("routes", []):
        vid = route["vehicle_id"]
        veh = vehicles_by_id.get(vid)
        reg = route.get("registration_number") or (veh["registration_number"] if veh else "N/A")
        resolved_did = route.get("driver_id") or assign_driver_by_vid.get(vid) or (veh.get("driver_id") if veh else None)

        raw_d_name = route.get("driver_name") or (veh.get("driver_name") if veh else "")
        drv_ok, drv_row, drv_err = _resolve_driver_validity(resolved_did, raw_d_name, drivers_by_id)
        driver_name = (drv_row["name"] if drv_row else None) or raw_d_name or "Unassigned"

        dispatch_issue = ""
        is_dispatchable = True
        if vid in seen_route_vehicles:
            is_dispatchable = False
            dispatch_issue = f"Duplicate active route assignment for vehicle {vid}"
        elif veh is not None and (veh.get("is_enabled", 1) != 1 or veh.get("status") in ("Disabled", "Maintenance")):
            is_dispatchable = False
            dispatch_issue = f"Vehicle {vid} is {veh.get('status', 'Disabled')}"
        elif depot_id and veh is not None and veh.get("warehouse_id") and veh["warehouse_id"] != depot_id:
            is_dispatchable = False
            dispatch_issue = f"Warehouse mismatch (vehicle assigned to {veh['warehouse_id']}, route from {depot_id})"
        elif not drv_ok:
            is_dispatchable = False
            dispatch_issue = drv_err
        elif resolved_did and resolved_did in seen_route_drivers:
            is_dispatchable = False
            dispatch_issue = (
                f"Driver {driver_name} ({resolved_did}) is already operating {seen_route_drivers[resolved_did]}"
            )

        if is_dispatchable:
            seen_route_vehicles.add(vid)
            if resolved_did:
                seen_route_drivers[resolved_did] = vid
        else:
            warnings.append(f"Route {vid} ({reg}): {dispatch_issue}.")

        stops = route.get("stops", [])
        if is_dispatchable and stops:
            dispatched_vehicles_count += 1
            dispatched_vehicle_ids.add(vid)

        shift_start_min = float(parse_time_to_minutes(route["shift_start"]))
        shift_end_min = float(parse_time_to_minutes(route["shift_end"]))
        return_leg_km = float(route.get("return_leg_km", 0.0))

        prev_lat, prev_lon = depot_lat, depot_lon
        prev_dep_min = shift_start_min
        sequence_blocked = not is_dispatchable

        evaluated_stops: list[dict[str, Any]] = []
        v_done = 0
        v_transit = 0
        v_pending = 0
        v_failed = 0

        for stop in stops:
            oid = stop["order_id"]
            db_row = assign_by_order.get(oid, {})
            db_status = db_row.get("delivery_status", stop.get("delivery_status", "Assigned"))
            db_source = db_row.get("status_source", "clock_sync")

            arr_min = (
                float(stop["arrival_min"])
                if stop.get("arrival_min") is not None
                else float(parse_time_to_minutes(stop["arrival_time"]))
            )
            svc_start_min = (
                float(stop["service_start_min"])
                if stop.get("service_start_min") is not None
                else float(parse_time_to_minutes(stop.get("service_start_time", stop["arrival_time"])))
            )
            dep_min = (
                float(stop["departure_min"])
                if stop.get("departure_min") is not None
                else float(parse_time_to_minutes(stop["departure_time"]))
            )
            earliest_min = float(parse_time_to_minutes(stop["earliest_time"]))
            latest_min = float(parse_time_to_minutes(stop["latest_time"]))
            leg_dist_km = float(stop.get("leg_distance_km", 0.0))
            waiting_min = float(stop.get("waiting_minutes", max(0.0, earliest_min - arr_min)))

            if db_status == "Failed":
                comp_status = "Failed"
                v_failed += 1
            elif db_status == "Delivered" and (db_source == "manual" or preserve_db_completed):
                comp_status = "Delivered"
                v_done += 1
            elif sequence_blocked:
                comp_status = "Assigned"
                v_pending += 1
            elif dep_min > shift_end_min + 1e-6:
                if sim_time_min > prev_dep_min + 1e-6 and sim_time_min <= shift_end_min + 1e-6:
                    comp_status = "In Transit"
                    v_transit += 1
                else:
                    comp_status = "Assigned"
                    v_pending += 1
                sequence_blocked = True
            elif sim_time_min >= dep_min - 1e-6:
                comp_status = "Delivered"
                v_done += 1
            elif sim_time_min > prev_dep_min + 1e-6:
                comp_status = "In Transit"
                v_transit += 1
                sequence_blocked = True
            else:
                comp_status = "Assigned"
                v_pending += 1
                sequence_blocked = True

            svc_comp_min = float(stop.get("service_completion_min", dep_min))
            if comp_status == "Delivered":
                op_stage = "Delivered"
            elif comp_status == "Failed":
                op_stage = "Failed"
            elif not is_dispatchable:
                op_stage = "Blocked"
            elif comp_status == "In Transit":
                if sim_time_min < arr_min:
                    op_stage = "In Transit"
                elif sim_time_min < svc_start_min:
                    op_stage = "Arrived (Waiting)"
                elif sim_time_min < svc_comp_min:
                    op_stage = "Service In Progress"
                else:
                    op_stage = "Service Completed"
            else:
                op_stage = "Assigned"

            is_delayed = (svc_start_min > latest_min + 1e-6) or (
                comp_status != "Delivered" and comp_status != "Failed" and sim_time_min > latest_min + 1e-6
            )
            if is_delayed:
                delayed_stops_total += 1

            reason = ""
            if comp_status != "Delivered":
                if not is_dispatchable:
                    reason = dispatch_issue
                elif comp_status == "Failed":
                    reason = "Marked Failed manually"
                elif dep_min > shift_end_min + 1e-6:
                    reason = (
                        f"Insufficient vehicle shift duration (finishes {minutes_to_12h_str(round(dep_min))}, "
                        f"shift ends {minutes_to_12h_str(round(shift_end_min))})"
                    )
                elif svc_start_min > latest_min + 1e-6:
                    reason = (
                        f"Delivery time window exceeded (service starts {minutes_to_12h_str(round(svc_start_min))}, "
                        f"window closes {minutes_to_12h_str(round(latest_min))})"
                    )
                elif earliest_min > sim_time_min:
                    reason = f"Delivery time window opens at {minutes_to_12h_str(round(earliest_min))}"
                elif comp_status == "In Transit":
                    if sim_time_min < arr_min:
                        reason = f"Vehicle in transit (ETA {minutes_to_12h_str(round(arr_min))})"
                    elif sim_time_min < svc_start_min:
                        reason = f"Waiting at stop for delivery window ({minutes_to_12h_str(round(earliest_min))})"
                    else:
                        reason = f"Service in progress (completes {minutes_to_12h_str(round(dep_min))})"
                elif sim_time_min <= shift_start_min:
                    reason = f"Vehicle shift starts at {minutes_to_12h_str(round(shift_start_min))}"
                elif waiting_min > 0.5:
                    reason = (
                        f"Scheduled after time-window wait (arrives {minutes_to_12h_str(round(arr_min))}, "
                        f"completes {minutes_to_12h_str(round(dep_min))})"
                    )
                else:
                    reason = (
                        f"Scheduled later in route sequence (ETA {minutes_to_12h_str(round(arr_min))}, "
                        f"completes {minutes_to_12h_str(round(dep_min))})"
                    )

            display_status = "Pending" if comp_status in ("Pending", "Assigned") else comp_status
            stop_eval = {
                **stop,
                "vehicle_id": vid,
                "driver_id": resolved_did,
                "driver_name": driver_name,
                "computed_status": comp_status,
                "display_status": display_status,
                "operational_stage": op_stage,
                "is_delayed": is_delayed,
                "status_source": "manual" if (db_source == "manual" and db_status in ("Delivered", "Failed")) else "clock_sync",
                "arr_min": arr_min,
                "svc_start_min": svc_start_min,
                "service_completion_min": svc_comp_min,
                "service_completion_time": minutes_to_time_str(round(svc_comp_min)),
                "dep_min": dep_min,
                "earliest_min": earliest_min,
                "latest_min": latest_min,
                "prev_dep_min": prev_dep_min,
                "prev_lat": prev_lat,
                "prev_lon": prev_lon,
                "pending_reason": reason,
            }
            evaluated_stops.append(stop_eval)
            computed_by_order[oid] = stop_eval
            if comp_status != "Delivered":
                outstanding_stops.append(stop_eval)

            prev_lat = float(stop["latitude"])
            prev_lon = float(stop["longitude"])
            prev_dep_min = dep_min

        total_assigned_stops += len(stops)
        completed_stops_total += v_done
        in_transit_stops_total += v_transit
        pending_stops_total += v_pending
        failed_stops_total += v_failed

        # Vehicle simulated position, next ETA, and remaining route distance
        active_or_next_idx = next(
            (idx for idx, s in enumerate(evaluated_stops) if s["computed_status"] not in ("Delivered", "Failed")),
            None,
        )
        finish_min = float(parse_time_to_minutes(route["estimated_finish_time"]))

        if not is_dispatchable:
            sim_lat, sim_lon = depot_lat, depot_lon
            op_state = f"Blocked: {dispatch_issue}"
            is_in_transit = False
            rem_dist_km = round(float(route.get("total_distance_km", 0.0)), 2)
            next_eta_str = "Blocked"
        elif active_or_next_idx is None:
            if return_to_depot and evaluated_stops and sim_time_min < finish_min - 1e-6:
                last_s = evaluated_stops[-1]
                span = max(1.0, finish_min - last_s["dep_min"])
                frac = max(0.0, min(1.0, (sim_time_min - last_s["dep_min"]) / span))
                sim_lat = float(last_s["latitude"]) + frac * (depot_lat - float(last_s["latitude"]))
                sim_lon = float(last_s["longitude"]) + frac * (depot_lon - float(last_s["longitude"]))
                op_state = f"Returning to Depot (ETA {minutes_to_12h_str(round(finish_min))})"
                is_in_transit = True
                rem_dist_km = round(return_leg_km * (1.0 - frac), 2)
                next_eta_str = minutes_to_12h_str(round(finish_min))
            else:
                sim_lat, sim_lon = depot_lat, depot_lon
                op_state = f"Completed ({len(stops)} stops)"
                is_in_transit = False
                rem_dist_km = 0.0
                next_eta_str = f"Done ({minutes_to_12h_str(round(finish_min))})"
        else:
            nxt = evaluated_stops[active_or_next_idx]
            tail_dist_km = sum(float(s.get("leg_distance_km", 0.0)) for s in evaluated_stops[active_or_next_idx + 1 :])
            ret_km = return_leg_km if return_to_depot else 0.0

            if nxt["computed_status"] == "In Transit":
                is_in_transit = True
                if sim_time_min < nxt["arr_min"]:
                    span = max(1.0, nxt["arr_min"] - nxt["prev_dep_min"])
                    frac = max(0.0, min(1.0, (sim_time_min - nxt["prev_dep_min"]) / span))
                    sim_lat = nxt["prev_lat"] + frac * (float(nxt["latitude"]) - nxt["prev_lat"])
                    sim_lon = nxt["prev_lon"] + frac * (float(nxt["longitude"]) - nxt["prev_lon"])
                    op_state = f"Travelling to {nxt['order_id']} (ETA {minutes_to_12h_str(round(nxt['arr_min']))})"
                    rem_curr = float(nxt.get("leg_distance_km", 0.0)) * (1.0 - frac)
                    next_eta_str = minutes_to_12h_str(round(nxt["arr_min"]))
                elif sim_time_min < nxt["svc_start_min"]:
                    sim_lat, sim_lon = float(nxt["latitude"]), float(nxt["longitude"])
                    op_state = (
                        f"Waiting at {nxt['order_id']} (Window opens {minutes_to_12h_str(round(nxt['earliest_min']))})"
                    )
                    rem_curr = 0.0
                    next_eta_str = f"Window {minutes_to_12h_str(round(nxt['earliest_min']))}"
                else:
                    sim_lat, sim_lon = float(nxt["latitude"]), float(nxt["longitude"])
                    op_state = f"Serving {nxt['order_id']} (Done {minutes_to_12h_str(round(nxt['dep_min']))})"
                    rem_curr = 0.0
                    if active_or_next_idx + 1 < len(evaluated_stops):
                        following = evaluated_stops[active_or_next_idx + 1]
                        next_eta_str = f"Next {minutes_to_12h_str(round(following['arr_min']))}"
                    else:
                        next_eta_str = f"Finish {minutes_to_12h_str(round(nxt['dep_min']))}"
            else:
                is_in_transit = False
                sim_lat, sim_lon = nxt["prev_lat"], nxt["prev_lon"]
                rem_curr = float(nxt.get("leg_distance_km", 0.0))
                next_eta_str = minutes_to_12h_str(round(nxt["arr_min"]))
                if nxt["stop_sequence"] == 1 and sim_time_min <= shift_start_min:
                    op_state = f"At Depot (Departs {minutes_to_12h_str(round(shift_start_min))})"
                else:
                    op_state = f"Pending ({nxt['pending_reason']})"

            rem_dist_km = round(max(0.0, rem_curr + tail_dist_km + ret_km), 2)

        if is_in_transit:
            vehicles_in_transit_count += 1

        total_stops_v = len(stops)
        v_remaining = v_pending + v_transit
        v_progress_pct = round((v_done / total_stops_v) * 100.0, 1) if total_stops_v > 0 else 0.0

        vehicle_states.append(
            {
                "vehicle_id": vid,
                "registration_number": reg,
                "driver_id": resolved_did,
                "driver_name": driver_name,
                "driver_valid": is_dispatchable,
                "dispatch_issue": dispatch_issue,
                "is_in_transit": is_in_transit,
                "sim_lat": round(sim_lat, 6),
                "sim_lon": round(sim_lon, 6),
                "op_state": op_state,
                "completed_stops": v_done,
                "in_transit_stops": v_transit,
                "pending_stops": v_pending,
                "failed_stops": v_failed,
                "remaining_stops": v_remaining,
                "total_stops": total_stops_v,
                "progress_pct": v_progress_pct,
                "next_eta": next_eta_str,
                "remaining_distance_km": rem_dist_km,
                "total_distance_km": round(float(route.get("total_distance_km", 0.0)), 2),
                "shift_window": f"{minutes_to_12h_str(round(shift_start_min))} – {minutes_to_12h_str(round(shift_end_min))}",
                "stops": evaluated_stops,
            }
        )

        drv_key = resolved_did or f"UNASSIGNED-{vid}"
        if drv_key not in driver_summary_map:
            driver_summary_map[drv_key] = {
                "driver_id": resolved_did or "-",
                "driver_name": driver_name,
                "vehicle_ids": [],
                "completed_stops": 0,
                "in_transit_stops": 0,
                "pending_stops": 0,
                "total_stops": 0,
            }
        ds = driver_summary_map[drv_key]
        ds["vehicle_ids"].append(f"{vid} ({reg})")
        ds["completed_stops"] += v_done
        ds["in_transit_stops"] += v_transit
        ds["pending_stops"] += v_pending
        ds["total_stops"] += total_stops_v

    # Explain any run-level unassigned orders as well
    unassigned_reasons: list[dict[str, Any]] = []
    for u_oid in run_bundle.get("unassigned_orders", []):
        o = orders_by_id.get(u_oid)
        if o and o.get("status") == "Delivered":
            why = "Already delivered prior to this run"
        elif u_oid in set(run_bundle.get("unreachable_order_ids", [])):
            why = "Unreachable location on cached road network"
        elif o:
            why = (
                f"Capacity, vehicle shift, or time-window constraint "
                f"(window {minutes_to_12h_str(parse_time_to_minutes(o['earliest_time']))}–"
                f"{minutes_to_12h_str(parse_time_to_minutes(o['latest_time']))}, demand {o['demand']} kg)"
            )
        else:
            why = "Unassigned due to capacity, time-window, or shift constraints"
        unassigned_reasons.append({"order_id": u_oid, "reason": why})

    remaining_stops_total = pending_stops_total + in_transit_stops_total
    overall_progress_pct = (
        round((completed_stops_total / total_assigned_stops) * 100.0, 1) if total_assigned_stops > 0 else 0.0
    )

    available_vehicles_count = max(
        0,
        active_vehicles_count - sum(1 for vs in vehicle_states if vs["driver_valid"] and vs["remaining_stops"] > 0),
    )
    active_drivers_count = sum(
        1
        for d in drivers
        if d.get("status") == "Active"
        and int(d.get("is_available", 1)) == 1
        and (not depot_id or not d.get("warehouse_id") or d["warehouse_id"] == depot_id)
    )

    return {
        "sim_time_min": int(sim_time_min),
        "sim_time_12h": minutes_to_12h_str(sim_time_min),
        "active_vehicles": active_vehicles_count,
        "available_vehicles": available_vehicles_count,
        "active_drivers": active_drivers_count,
        "dispatched_vehicles": dispatched_vehicles_count,
        "vehicles_in_transit": vehicles_in_transit_count,
        "total_assigned_stops": total_assigned_stops,
        "completed_stops": completed_stops_total,
        "in_transit_stops": in_transit_stops_total,
        "pending_stops": pending_stops_total,
        "delayed_stops": delayed_stops_total,
        "failed_stops": failed_stops_total,
        "remaining_stops": remaining_stops_total,
        "overall_progress_pct": overall_progress_pct,
        "vehicle_states": vehicle_states,
        "computed_by_order": computed_by_order,
        "completed_by_driver": sorted(
            driver_summary_map.values(),
            key=lambda x: (-x["completed_stops"], x["driver_name"]),
        ),
        "outstanding_stops": outstanding_stops,
        "unassigned_reasons": unassigned_reasons,
        "warnings": list(dict.fromkeys(warnings)),
    }
