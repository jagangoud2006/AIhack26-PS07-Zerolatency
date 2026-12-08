"""End-to-end route optimisation orchestration, fair comparison, SQLite persistence, and Folium maps."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

import folium

from database.db import DatabaseManager
from src.baseline import solve_nearest_neighbour_baseline
from src.config import DEFAULT_DEPOT, PALETTE, VEHICLE_COLORS
from src.distance_matrix import build_distance_and_time_matrix
from src.eta_calculator import evaluate_run_tracking_state
from src.fleet_manager import FleetManager
from src.optimizer import solve_cvrptw_ortools
from src.order_manager import OrderManager
from src.road_network import get_road_network, get_road_polyline_with_status, is_valid_coordinate
from src.time_utils import format_time_12h
from src.warehouse_manager import WarehouseManager


def validate_depot_payload(depot: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate depot identifier and coordinates."""
    errors: list[str] = []
    if not str(depot.get("id", "")).strip():
        errors.append("Depot identifier is required.")
    if not str(depot.get("name", "")).strip():
        errors.append("Depot name is required.")
    if not is_valid_coordinate(depot.get("latitude"), depot.get("longitude")):
        errors.append("Depot coordinates (latitude, longitude) are invalid.")
    return (len(errors) == 0), errors


def validate_optimisation_settings(
    orders: list[dict[str, Any]],
    vehicles: list[dict[str, Any]],
    depot: dict[str, Any],
    speed_kmh: float,
    time_limit_sec: int,
) -> tuple[bool, list[str]]:
    """Validate inputs before building matrices or invoking OR-Tools."""
    errors: list[str] = []
    ok_depot, depot_errs = validate_depot_payload(depot)
    if not ok_depot:
        errors.extend(depot_errs)
    if not orders:
        errors.append("At least one delivery order must be selected.")
    if not vehicles:
        errors.append("At least one enabled vehicle must be selected.")
    if speed_kmh <= 0 or speed_kmh > 120:
        errors.append("Average road speed must be between 1 and 120 km/h.")
    if time_limit_sec <= 0 or time_limit_sec > 300:
        errors.append("Solver time limit must be between 1 and 300 seconds.")
    for v in vehicles:
        if float(v.get("max_capacity", 0)) <= 0:
            errors.append(f"Vehicle {v.get('vehicle_id')} must have positive capacity.")
        if float(v.get("current_load", 0)) < 0:
            errors.append(f"Vehicle {v.get('vehicle_id')} cannot have negative current load.")
    return (len(errors) == 0), errors


def validate_and_compare_solutions(
    baseline_res: dict[str, Any],
    opt_res: dict[str, Any],
    orders: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Fairly compare Nearest-Neighbour Baseline vs Google OR-Tools CVRPTW.
    Prevents misleading distance savings when the two algorithms serve different order sets
    or when baseline distance is zero.
    """
    all_order_ids = [o["order_id"] for o in orders]
    base_served = list(baseline_res.get("assigned_order_ids") or [
        s["order_id"] for r in baseline_res.get("routes", []) for s in r.get("stops", [])
    ])
    opt_served = list(opt_res.get("assigned_order_ids") or [
        s["order_id"] for r in opt_res.get("routes", []) for s in r.get("stops", [])
    ])

    base_set = set(base_served)
    opt_set = set(opt_served)
    common_served = [oid for oid in all_order_ids if oid in base_set and oid in opt_set]
    only_baseline = [oid for oid in all_order_ids if oid in base_set and oid not in opt_set]
    only_optimised = [oid for oid in all_order_ids if oid in opt_set and oid not in base_set]
    base_unassigned = [oid for oid in all_order_ids if oid not in base_set]
    opt_unassigned = [oid for oid in all_order_ids if oid not in opt_set]

    base_dist = float(baseline_res.get("total_distance_km", 0.0))
    opt_dist = float(opt_res.get("total_distance_km", 0.0))

    same_order_set = (base_set == opt_set) and (len(base_set) > 0)
    if not base_set and not opt_set:
        comparable = False
        reason = "Neither algorithm could serve any orders under the active constraints."
    elif not same_order_set:
        comparable = False
        reason = (
            f"Incomparable route totals: Baseline served {len(base_set)} order(s) while "
            f"OR-Tools served {len(opt_set)} order(s)."
        )
    elif base_dist <= 0.0:
        comparable = False
        reason = "Baseline total distance is 0.0 km; percentage savings cannot be computed."
    else:
        comparable = True
        reason = f"Valid apples-to-apples comparison across identical {len(common_served)} served orders."

    if comparable:
        saved_km: float | None = round(base_dist - opt_dist, 3)
        saved_pct: float | None = round((saved_km / base_dist) * 100.0, 2)
    else:
        saved_km = None
        saved_pct = None

    return {
        "comparable": comparable,
        "comparison_note": reason,
        "total_requested_orders": len(all_order_ids),
        "baseline_distance_km": round(base_dist, 3),
        "optimised_distance_km": round(opt_dist, 3),
        "distance_saved_km": saved_km,
        "distance_saved_pct": saved_pct,
        "baseline_assigned_count": len(base_set),
        "baseline_unassigned_count": len(base_unassigned),
        "optimised_assigned_count": len(opt_set),
        "optimised_unassigned_count": len(opt_unassigned),
        "common_served_orders": common_served,
        "common_served_count": len(common_served),
        "only_baseline_orders": only_baseline,
        "only_optimised_orders": only_optimised,
        "baseline_unassigned_orders": base_unassigned,
        "optimised_unassigned_orders": opt_unassigned,
        "baseline_on_time_assigned_pct": float(baseline_res.get("on_time_pct", 0.0)),
        "optimised_on_time_assigned_pct": float(opt_res.get("on_time_pct", 0.0)),
        "baseline_on_time_all_pct": float(baseline_res.get("on_time_pct_all_orders", 0.0)),
        "optimised_on_time_all_pct": float(opt_res.get("on_time_pct_all_orders", 0.0)),
    }


class RouteManager:
    """Coordinates road-network matrix generation, baseline vs OR-Tools solving, persistence, and map rendering."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.order_mgr = OrderManager(db)
        self.fleet_mgr = FleetManager(db)

    def get_default_depot(self) -> dict[str, Any]:
        """Return default warehouse/depot record from SQLite."""
        wh = WarehouseManager(self.db).get_default_warehouse()
        return wh if wh else dict(DEFAULT_DEPOT)

    def list_warehouses(self) -> list[dict[str, Any]]:
        """Return all configured warehouses."""
        return WarehouseManager(self.db).list_warehouses()

    def run_optimisation(
        self,
        orders: list[dict[str, Any]],
        vehicles: list[dict[str, Any]],
        depot: dict[str, Any] | None = None,
        speed_kmh: float = 28.0,
        time_limit_sec: int = 15,
        return_to_depot: bool = True,
        allow_order_dropping: bool = True,
        graph_filename: str = "kurnool_drive.graphml",
        persist: bool = True,
        notes: str = "",
    ) -> dict[str, Any]:
        """Run both Nearest-Neighbour Baseline and OR-Tools CVRPTW on identical road matrices."""
        depot_rec = depot or self.get_default_depot()

        ok_cfg, cfg_errors = validate_optimisation_settings(
            orders=orders,
            vehicles=vehicles,
            depot=depot_rec,
            speed_kmh=speed_kmh,
            time_limit_sec=time_limit_sec,
        )
        if not ok_cfg:
            raise ValueError("; ".join(cfg_errors))

        matrix_bundle = build_distance_and_time_matrix(
            depot=depot_rec,
            orders=orders,
            speed_kmh=speed_kmh,
            graph_filename=graph_filename,
            use_disk_cache=True,
        )
        dist_m = matrix_bundle["distance_matrix_m"]
        time_m = matrix_bundle["time_matrix_min"]
        reach_m = matrix_bundle["reachability_matrix"]

        baseline_res = solve_nearest_neighbour_baseline(
            depot=depot_rec,
            orders=orders,
            vehicles=vehicles,
            distance_matrix_m=dist_m,
            speed_kmh=speed_kmh,
            return_to_depot=return_to_depot,
            reachability_matrix=reach_m,
        )

        opt_res = solve_cvrptw_ortools(
            depot=depot_rec,
            orders=orders,
            vehicles=vehicles,
            distance_matrix_m=dist_m,
            time_matrix_min=time_m,
            speed_kmh=speed_kmh,
            time_limit_sec=time_limit_sec,
            return_to_depot=return_to_depot,
            allow_order_dropping=allow_order_dropping,
            reachability_matrix=reach_m,
        )

        comparison = validate_and_compare_solutions(baseline_res, opt_res, orders)
        run_id = f"RUN-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"

        bundle = {
            "run_id": run_id,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "depot": depot_rec,
            "distance_mode": matrix_bundle["distance_mode"],
            "distance_methodology": matrix_bundle["distance_methodology"],
            "graph_meta": matrix_bundle["graph_meta"],
            "matrix_build_sec": matrix_bundle["matrix_build_sec"],
            "matrix_cache_hit": matrix_bundle.get("cache_hit", False),
            "unreachable_order_ids": matrix_bundle["unreachable_order_ids"],
            "speed_kmh": speed_kmh,
            "time_limit_sec": time_limit_sec,
            "return_to_depot": return_to_depot,
            "solver_status": opt_res["solver_status"],
            "solver_status_code": opt_res["solver_status_code"],
            "verification_passed": opt_res.get("verification_passed", True),
            "verification_errors": opt_res.get("verification_errors", []),
            "total_orders": len(orders),
            "assigned_orders": opt_res["assigned_orders"],
            "unassigned_orders": opt_res["unassigned_orders"],
            "unassigned_count": opt_res["unassigned_count"],
            "vehicles_used": opt_res["vehicles_used"],
            "baseline_distance_km": comparison["baseline_distance_km"],
            "optimised_distance_km": comparison["optimised_distance_km"],
            "distance_saved_km": comparison["distance_saved_km"],
            "distance_saved_pct": comparison["distance_saved_pct"],
            "comparison_valid": comparison["comparable"],
            "comparison": comparison,
            "baseline_on_time_pct": baseline_res["on_time_pct"],
            "optimised_on_time_pct": opt_res["on_time_pct"],
            "optimised_on_time_all_pct": opt_res.get("on_time_pct_all_orders", opt_res["on_time_pct"]),
            "baseline_exec_sec": baseline_res["execution_time_sec"],
            "solver_exec_sec": opt_res["execution_time_sec"],
            "total_travel_time_min": opt_res["total_travel_time_min"],
            "constraint_warnings": opt_res["constraint_warnings"],
            "routes": opt_res["routes"],
            "baseline": baseline_res,
            "notes": notes,
        }

        if persist:
            self.save_run(bundle)

        return bundle

    def save_run(self, bundle: dict[str, Any], extra_sql_fn: Any = None) -> None:
        """Atomically persist an optimisation run, route assignments, order statuses, and fleet loads."""
        run_id = bundle["run_id"]
        saved_km_col = float(bundle["distance_saved_km"]) if bundle["distance_saved_km"] is not None else 0.0
        saved_pct_col = float(bundle["distance_saved_pct"]) if bundle["distance_saved_pct"] is not None else 0.0

        assign_rows: list[tuple[Any, ...]] = []
        assigned_ids: list[str] = []
        delivered_ids: list[str] = []
        loads_by_vehicle: dict[str, float] = {}

        for route in bundle["routes"]:
            vid = route["vehicle_id"]
            did = route.get("driver_id")
            loads_by_vehicle[vid] = float(route["total_load"])
            for stop in route["stops"]:
                status = stop.get("delivery_status", "Assigned")
                if status == "Pending":
                    status = "Assigned"
                completed_at = (
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S") if status == "Delivered" else None
                )
                assign_rows.append(
                    (
                        run_id,
                        vid,
                        did,
                        int(stop["stop_sequence"]),
                        stop["order_id"],
                        stop["arrival_time"],
                        stop["departure_time"],
                        float(stop["leg_distance_km"]),
                        float(stop["cumulative_distance_km"]),
                        float(stop["leg_travel_min"]),
                        1 if stop.get("is_on_time", stop.get("on_time", True)) else 0,
                        status,
                        completed_at,
                    )
                )
                if status == "Delivered":
                    delivered_ids.append(stop["order_id"])
                else:
                    assigned_ids.append(stop["order_id"])

        with self.db.connection() as conn:
            conn.execute(
                """
                INSERT INTO optimisation_runs (
                    run_id, warehouse_id, distance_mode, speed_kmh, solver_limit_sec,
                    solver_status, total_orders, assigned_orders, unassigned_orders,
                    vehicles_used, baseline_distance_km, optimised_distance_km,
                    distance_saved_km, distance_saved_pct, baseline_on_time_pct,
                    optimised_on_time_pct, baseline_exec_sec, solver_exec_sec,
                    total_travel_time_min, notes, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    bundle["depot"]["id"],
                    bundle["distance_mode"],
                    float(bundle["speed_kmh"]),
                    int(bundle["time_limit_sec"]),
                    bundle["solver_status"],
                    int(bundle["total_orders"]),
                    int(bundle["assigned_orders"]),
                    int(bundle["unassigned_count"]),
                    int(bundle["vehicles_used"]),
                    float(bundle["baseline_distance_km"]),
                    float(bundle["optimised_distance_km"]),
                    saved_km_col,
                    saved_pct_col,
                    float(bundle["baseline_on_time_pct"]),
                    float(bundle["optimised_on_time_pct"]),
                    float(bundle["baseline_exec_sec"]),
                    float(bundle["solver_exec_sec"]),
                    float(bundle["total_travel_time_min"]),
                    bundle.get("notes", ""),
                    json.dumps(bundle),
                ),
            )

            if assign_rows:
                conn.executemany(
                    """
                    INSERT INTO route_assignments (
                        run_id, vehicle_id, driver_id, stop_sequence, order_id, arrival_time,
                        departure_time, leg_distance_km, cumulative_distance_km,
                        leg_travel_min, on_time, delivery_status, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    assign_rows,
                )

            if assigned_ids:
                conn.executemany(
                    "UPDATE orders SET status = 'Assigned', updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
                    [(oid,) for oid in assigned_ids],
                )
            if delivered_ids:
                conn.executemany(
                    "UPDATE orders SET status = 'Delivered', updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
                    [(oid,) for oid in delivered_ids],
                )
            if bundle.get("unassigned_orders"):
                conn.executemany(
                    "UPDATE orders SET status = 'Pending', updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
                    [(oid,) for oid in bundle["unassigned_orders"]],
                )

            conn.execute("UPDATE vehicles SET current_load = 0")
            if loads_by_vehicle:
                conn.executemany(
                    "UPDATE vehicles SET current_load = ? WHERE vehicle_id = ?",
                    [(round(float(load), 2), vid) for vid, load in loads_by_vehicle.items()],
                )

            if extra_sql_fn is not None:
                extra_sql_fn(conn)

    def get_latest_run(self) -> dict[str, Any] | None:
        """Load the latest persisted optimisation run bundle."""
        row = self.db.fetch_one(
            "SELECT * FROM optimisation_runs ORDER BY created_at DESC, rowid DESC LIMIT 1"
        )
        if not row:
            return None
        return json.loads(row["result_json"])

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return historical optimisation run summaries."""
        return self.db.fetch_all(
            "SELECT * FROM optimisation_runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        )

    def get_run_assignments(self, run_id: str) -> list[dict[str, Any]]:
        """Fetch persisted stop assignments joined with order details for a run."""
        return self.db.fetch_all(
            """
            SELECT ra.*, o.customer_name, o.customer_address, o.latitude, o.longitude,
                   o.demand, o.earliest_time, o.latest_time, o.priority
            FROM route_assignments ra
            JOIN orders o ON o.order_id = ra.order_id
            WHERE ra.run_id = ?
            ORDER BY ra.vehicle_id ASC, ra.stop_sequence ASC
            """,
            (run_id,),
        )

    def update_assignment_status(
        self,
        run_id: str,
        order_id: str,
        new_status: str,
        status_source: str = "manual",
    ) -> None:
        """Update delivery status for a stop in route_assignments, orders, delivery_events, and result_json atomically."""
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT vehicle_id, driver_id, delivery_status, completed_at FROM route_assignments WHERE run_id = ? AND order_id = ?",
                (run_id, order_id),
            ).fetchone()
            completed_at = (
                (existing["completed_at"] or now_ts)
                if (new_status == "Delivered" and existing and existing["delivery_status"] == "Delivered")
                else (now_ts if new_status == "Delivered" else None)
            )
            conn.execute(
                """
                UPDATE route_assignments
                SET delivery_status = ?, status_source = ?, completed_at = ?
                WHERE run_id = ? AND order_id = ?
                """,
                (new_status, status_source, completed_at, run_id, order_id),
            )
            conn.execute(
                "UPDATE orders SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
                (new_status, order_id),
            )
            if existing:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO delivery_events (
                        run_id, order_id, vehicle_id, driver_id, event_status, sim_time_min, event_source
                    ) VALUES (?, ?, ?, ?, ?, -1, ?)
                    """,
                    (run_id, order_id, existing["vehicle_id"], existing["driver_id"], new_status, status_source),
                )
            row = conn.execute(
                "SELECT result_json FROM optimisation_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row:
                data = json.loads(row["result_json"])
                for route in data.get("routes", []):
                    for stop in route.get("stops", []):
                        if stop["order_id"] == order_id:
                            stop["delivery_status"] = new_status
                conn.execute(
                    "UPDATE optimisation_runs SET result_json = ? WHERE run_id = ?",
                    (json.dumps(data), run_id),
                )

    def sync_run_statuses_to_clock(self, run_id: str, sim_time_min: int) -> dict[str, Any]:
        """
        Idempotently synchronise stop statuses, vehicle operational statuses, delivery events,
        and saved clock time in SQLite to `sim_time_min` using one atomic transaction.
        """
        row = self.db.fetch_one("SELECT result_json FROM optimisation_runs WHERE run_id = ?", (run_id,))
        if not row:
            raise ValueError(f"Optimisation run '{run_id}' not found.")
        run_bundle = json.loads(row["result_json"])
        vehicles = self.fleet_mgr.list_vehicles()
        drivers = self.db.fetch_all("SELECT * FROM drivers ORDER BY driver_id ASC")
        assignments = self.get_run_assignments(run_id)
        existing_by_order = {a["order_id"]: a for a in assignments}

        tracking_state = evaluate_run_tracking_state(
            run_bundle=run_bundle,
            vehicles=vehicles,
            drivers=drivers,
            assignments=assignments,
            sim_time_min=int(sim_time_min),
            preserve_db_completed=True,
        )

        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ra_updates: list[tuple[Any, ...]] = []
        order_updates: list[tuple[str, str]] = []
        event_rows: list[tuple[Any, ...]] = []
        veh_status_updates: list[tuple[str, str]] = []
        did_by_vid: dict[str, str | None] = {}
        new_status_by_order: dict[str, str] = {}

        for vs in tracking_state["vehicle_states"]:
            vid = vs["vehicle_id"]
            did_by_vid[vid] = vs["driver_id"]
            veh_row = next((v for v in vehicles if v["vehicle_id"] == vid), None)
            if veh_row and veh_row.get("is_enabled", 1) == 1 and veh_row.get("status") in ("Active", "In Transit"):
                veh_status_updates.append(("In Transit" if vs["is_in_transit"] else "Active", vid))

            for stop in vs["stops"]:
                oid = stop["order_id"]
                target_status = stop["computed_status"]
                src = stop["status_source"]
                prev = existing_by_order.get(oid, {})
                prev_status = prev.get("delivery_status")
                prev_completed = prev.get("completed_at")

                if target_status == "Delivered":
                    completed_at = prev_completed if (prev_status == "Delivered" and prev_completed) else now_ts
                else:
                    completed_at = None

                ra_updates.append((target_status, src, completed_at, vs["driver_id"], run_id, oid))
                order_updates.append((target_status, oid))
                new_status_by_order[oid] = target_status

                if target_status in ("In Transit", "Delivered") and prev_status != target_status:
                    event_rows.append(
                        (run_id, oid, vid, vs["driver_id"], target_status, int(sim_time_min), src)
                    )

        for route in run_bundle.get("routes", []):
            vid = route["vehicle_id"]
            if not route.get("driver_id") and did_by_vid.get(vid):
                route["driver_id"] = did_by_vid[vid]
            for stop in route.get("stops", []):
                if stop["order_id"] in new_status_by_order:
                    stop["delivery_status"] = new_status_by_order[stop["order_id"]]

        with self.db.connection() as conn:
            if ra_updates:
                conn.executemany(
                    """
                    UPDATE route_assignments
                    SET delivery_status = ?, status_source = ?, completed_at = ?, driver_id = COALESCE(driver_id, ?)
                    WHERE run_id = ? AND order_id = ?
                    """,
                    ra_updates,
                )
            if order_updates:
                conn.executemany(
                    "UPDATE orders SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
                    order_updates,
                )
            if veh_status_updates:
                conn.executemany(
                    "UPDATE vehicles SET status = ? WHERE vehicle_id = ?",
                    veh_status_updates,
                )
            if event_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO delivery_events (
                        run_id, order_id, vehicle_id, driver_id, event_status, sim_time_min, event_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    event_rows,
                )
            conn.execute(
                "UPDATE optimisation_runs SET result_json = ? WHERE run_id = ?",
                (json.dumps(run_bundle), run_id),
            )
            conn.execute(
                """
                INSERT INTO app_config (key, value, updated_at)
                VALUES ('sim_clock_minutes', ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                """,
                (str(int(sim_time_min)),),
            )

        return tracking_state


def build_routes_folium_map_with_meta(
    depot: dict[str, Any],
    routes: list[dict[str, Any]],
    unassigned_orders: list[dict[str, Any]] | None = None,
    selected_vehicle_id: str = "All",
    return_to_depot: bool = True,
    graph_filename: str = "kurnool_drive.graphml",
    highlighted_order_id: str | None = None,
) -> tuple[folium.Map, dict[str, Any]]:
    """
    Build an interactive Folium OpenStreetMap map distinguishing verified road-following segments
    (solid polylines) from fallback straight segments (dashed warning polylines).
    """
    center = [float(depot["latitude"]), float(depot["longitude"])]
    fmap = folium.Map(location=center, zoom_start=13, tiles="OpenStreetMap", control_scale=True)

    graph, _ = get_road_network(filename=graph_filename, download_if_missing=False)
    fallback_segments: list[str] = []
    road_segments_count = 0

    folium.Marker(
        location=center,
        tooltip=f"Depot: {depot['name']}",
        popup=folium.Popup(
            f"<b>{depot['name']}</b><br>{depot['address']}<br>"
            f"Coords: {depot['latitude']:.4f}, {depot['longitude']:.4f}",
            max_width=280,
        ),
        icon=folium.Icon(color="darkblue", icon="warehouse", prefix="fa"),
    ).add_to(fmap)

    for r_idx, route in enumerate(routes):
        vid = route["vehicle_id"]
        if selected_vehicle_id != "All" and vid != selected_vehicle_id:
            continue

        color = VEHICLE_COLORS[r_idx % len(VEHICLE_COLORS)]
        layer = folium.FeatureGroup(name=f"{vid} ({route['driver_name']}) — {route['stop_count']} stops")

        stops = route.get("stops", [])
        waypoints = [(float(depot["latitude"]), float(depot["longitude"]))] + [
            (float(s["latitude"]), float(s["longitude"])) for s in stops
        ]
        if return_to_depot and stops:
            waypoints.append((float(depot["latitude"]), float(depot["longitude"])))

        for seg_idx, ((lat1, lon1), (lat2, lon2)) in enumerate(zip(waypoints[:-1], waypoints[1:])):
            seg_info = get_road_polyline_with_status(graph, lat1, lon1, lat2, lon2)
            coords = seg_info["coords"]
            if not coords:
                continue
            if seg_info["is_road_geometry"]:
                road_segments_count += 1
                folium.PolyLine(
                    locations=coords,
                    color=color,
                    weight=4.5,
                    opacity=0.88,
                    tooltip=f"{vid} • OSM Road Leg #{seg_idx + 1} • {route['total_distance_km']:.2f} km total",
                ).add_to(layer)
            else:
                fallback_segments.append(f"{vid} leg #{seg_idx + 1}: {seg_info['reason']}")
                folium.PolyLine(
                    locations=coords,
                    color=PALETTE["danger"],
                    weight=3.0,
                    opacity=0.75,
                    dash_array="6, 8",
                    tooltip=f"FALLBACK LINE (Not road path): {seg_info['reason']}",
                ).add_to(layer)

        for stop in stops:
            is_urgent = stop.get("priority") == "Urgent" or stop["order_id"] == highlighted_order_id
            border_color = PALETTE["danger"] if is_urgent else "#FFFFFF"
            badge_bg = PALETTE["accent_secondary"] if stop["order_id"] == highlighted_order_id else color
            seq = stop["stop_sequence"]
            svc_start = format_time_12h(stop.get("service_start_time", stop["arrival_time"]))
            arr_disp = format_time_12h(stop["arrival_time"])
            dep_disp = format_time_12h(stop["departure_time"])
            win_disp = f"{format_time_12h(stop['earliest_time'])} - {format_time_12h(stop['latest_time'])}"
            wait_min = stop.get("waiting_minutes", 0.0)

            icon_html = (
                f'<div style="background:{badge_bg};color:#FFFFFF;border:2px solid {border_color};'
                f'border-radius:50%;width:24px;height:24px;line-height:20px;text-align:center;'
                f'font-size:11px;font-weight:700;font-family:Inter,sans-serif;'
                f'box-shadow:0 1px 3px rgba(0,0,0,0.3);">{seq}</div>'
            )
            popup_html = (
                f"<div style='font-family:Inter,sans-serif;font-size:12px;line-height:1.45;'>"
                f"<b>{stop['order_id']}</b> ({stop['priority']})<br>"
                f"<b>{stop['customer_name']}</b><br>"
                f"{stop['customer_address']}<br>"
                f"<b>Vehicle:</b> {vid} ({route['driver_name']})<br>"
                f"<b>Demand:</b> {stop['demand']} kg | <b>Window:</b> {win_disp}<br>"
                f"<b>Arrival:</b> {arr_disp} | <b>Wait:</b> {wait_min} min | <b>Service Start:</b> {svc_start}<br>"
                f"<b>Departure:</b> {dep_disp} | <b>Leg:</b> {stop['leg_distance_km']} km<br>"
                f"<b>Status:</b> {stop.get('delivery_status', 'Assigned')}"
                f"</div>"
            )
            folium.Marker(
                location=[float(stop["latitude"]), float(stop["longitude"])],
                tooltip=f"#{seq} {stop['order_id']} — {stop['customer_name']} (Arr {arr_disp} / Svc {svc_start})",
                popup=folium.Popup(popup_html, max_width=310),
                icon=folium.DivIcon(html=icon_html, icon_size=(24, 24), icon_anchor=(12, 12)),
            ).add_to(layer)

        layer.add_to(fmap)

    if unassigned_orders:
        un_layer = folium.FeatureGroup(name=f"Unassigned Orders ({len(unassigned_orders)})")
        for uo in unassigned_orders:
            folium.CircleMarker(
                location=[float(uo["latitude"]), float(uo["longitude"])],
                radius=7,
                color=PALETTE["danger"],
                fill=True,
                fill_color=PALETTE["danger"],
                fill_opacity=0.85,
                tooltip=f"Unassigned: {uo['order_id']} — {uo['customer_name']}",
            ).add_to(un_layer)
        un_layer.add_to(fmap)

    folium.LayerControl(collapsed=True).add_to(fmap)
    return fmap, {
        "road_segments_count": road_segments_count,
        "fallback_segments_count": len(fallback_segments),
        "fallback_reasons": fallback_segments,
        "graph_available": graph is not None,
    }


def build_routes_folium_map(
    depot: dict[str, Any],
    routes: list[dict[str, Any]],
    unassigned_orders: list[dict[str, Any]] | None = None,
    selected_vehicle_id: str = "All",
    return_to_depot: bool = True,
    graph_filename: str = "kurnool_drive.graphml",
    highlighted_order_id: str | None = None,
) -> folium.Map:
    """Backward-compatible map builder returning only the Folium map object."""
    fmap, _ = build_routes_folium_map_with_meta(
        depot=depot,
        routes=routes,
        unassigned_orders=unassigned_orders,
        selected_vehicle_id=selected_vehicle_id,
        return_to_depot=return_to_depot,
        graph_filename=graph_filename,
        highlighted_order_id=highlighted_order_id,
    )
    return fmap
