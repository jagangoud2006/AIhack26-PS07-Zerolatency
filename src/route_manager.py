"""End-to-end route optimisation orchestration, SQLite persistence, and Folium road maps."""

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
from src.eta_calculator import evaluate_route_schedule
from src.fleet_manager import FleetManager
from src.optimizer import solve_cvrptw_ortools
from src.order_manager import OrderManager
from src.road_network import get_road_network, get_road_polyline


class RouteManager:
    """Coordinates road-network matrix generation, baseline vs OR-Tools solving, persistence, and map rendering."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self.order_mgr = OrderManager(db)
        self.fleet_mgr = FleetManager(db)

    def get_default_depot(self) -> dict[str, Any]:
        """Return default warehouse/depot record from SQLite."""
        row = self.db.fetch_one("SELECT * FROM warehouses WHERE is_default = 1 LIMIT 1")
        return row if row else dict(DEFAULT_DEPOT)

    def list_warehouses(self) -> list[dict[str, Any]]:
        """Return all configured warehouses."""
        return self.db.fetch_all("SELECT * FROM warehouses ORDER BY is_default DESC, id ASC")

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

        matrix_bundle = build_distance_and_time_matrix(
            depot=depot_rec,
            orders=orders,
            speed_kmh=speed_kmh,
            graph_filename=graph_filename,
            use_disk_cache=True,
        )
        dist_m = matrix_bundle["distance_matrix_m"]
        time_m = matrix_bundle["time_matrix_min"]

        baseline_res = solve_nearest_neighbour_baseline(
            depot=depot_rec,
            orders=orders,
            vehicles=vehicles,
            distance_matrix_m=dist_m,
            speed_kmh=speed_kmh,
            return_to_depot=return_to_depot,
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
        )

        base_dist = float(baseline_res["total_distance_km"])
        opt_dist = float(opt_res["total_distance_km"])
        saved_km = round(base_dist - opt_dist, 3)
        saved_pct = round((saved_km / base_dist) * 100.0, 2) if base_dist > 0 else 0.0

        run_id = f"RUN-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"

        bundle = {
            "run_id": run_id,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "depot": depot_rec,
            "distance_mode": matrix_bundle["distance_mode"],
            "graph_meta": matrix_bundle["graph_meta"],
            "matrix_build_sec": matrix_bundle["matrix_build_sec"],
            "matrix_cache_hit": matrix_bundle.get("cache_hit", False),
            "unreachable_order_ids": matrix_bundle["unreachable_order_ids"],
            "speed_kmh": speed_kmh,
            "time_limit_sec": time_limit_sec,
            "return_to_depot": return_to_depot,
            "solver_status": opt_res["solver_status"],
            "solver_status_code": opt_res["solver_status_code"],
            "total_orders": len(orders),
            "assigned_orders": opt_res["assigned_orders"],
            "unassigned_orders": opt_res["unassigned_orders"],
            "unassigned_count": opt_res["unassigned_count"],
            "vehicles_used": opt_res["vehicles_used"],
            "baseline_distance_km": base_dist,
            "optimised_distance_km": opt_dist,
            "distance_saved_km": saved_km,
            "distance_saved_pct": saved_pct,
            "baseline_on_time_pct": baseline_res["on_time_pct"],
            "optimised_on_time_pct": opt_res["on_time_pct"],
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

    def save_run(self, bundle: dict[str, Any]) -> None:
        """Persist an optimisation run, route assignments, and updated loads/order statuses."""
        run_id = bundle["run_id"]
        self.db.execute(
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
                float(bundle["distance_saved_km"]),
                float(bundle["distance_saved_pct"]),
                float(bundle["baseline_on_time_pct"]),
                float(bundle["optimised_on_time_pct"]),
                float(bundle["baseline_exec_sec"]),
                float(bundle["solver_exec_sec"]),
                float(bundle["total_travel_time_min"]),
                bundle.get("notes", ""),
                json.dumps(bundle),
            ),
        )

        assign_rows = []
        assigned_ids: list[str] = []
        loads_by_vehicle: dict[str, float] = {}

        for route in bundle["routes"]:
            vid = route["vehicle_id"]
            loads_by_vehicle[vid] = float(route["total_load"])
            for stop in route["stops"]:
                status = stop.get("delivery_status", "Assigned")
                if status == "Pending":
                    status = "Assigned"
                assign_rows.append(
                    (
                        run_id,
                        vid,
                        int(stop["stop_sequence"]),
                        stop["order_id"],
                        stop["arrival_time"],
                        stop["departure_time"],
                        float(stop["leg_distance_km"]),
                        float(stop["cumulative_distance_km"]),
                        float(stop["leg_travel_min"]),
                        1 if stop.get("on_time", True) else 0,
                        status,
                    )
                )
                if status != "Delivered":
                    assigned_ids.append(stop["order_id"])

        self.db.execute_many(
            """
            INSERT INTO route_assignments (
                run_id, vehicle_id, stop_sequence, order_id, arrival_time,
                departure_time, leg_distance_km, cumulative_distance_km,
                leg_travel_min, on_time, delivery_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            assign_rows,
        )

        if assigned_ids:
            self.order_mgr.update_order_statuses(assigned_ids, "Assigned")
        if bundle.get("unassigned_orders"):
            self.order_mgr.update_order_statuses(bundle["unassigned_orders"], "Pending")

        self.fleet_mgr.update_vehicle_loads(loads_by_vehicle)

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

    def update_assignment_status(self, run_id: str, order_id: str, new_status: str) -> None:
        """Update delivery status for a stop in both route_assignments and orders."""
        completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if new_status == "Delivered" else None
        self.db.execute(
            """
            UPDATE route_assignments
            SET delivery_status = ?, completed_at = ?
            WHERE run_id = ? AND order_id = ?
            """,
            (new_status, completed_at, run_id, order_id),
        )
        self.order_mgr.update_order_statuses([order_id], new_status)

        # Keep latest run JSON synced for display consistency
        row = self.db.fetch_one("SELECT result_json FROM optimisation_runs WHERE run_id = ?", (run_id,))
        if row:
            data = json.loads(row["result_json"])
            for route in data.get("routes", []):
                for stop in route.get("stops", []):
                    if stop["order_id"] == order_id:
                        stop["delivery_status"] = new_status
            self.db.execute(
                "UPDATE optimisation_runs SET result_json = ? WHERE run_id = ?",
                (json.dumps(data), run_id),
            )


def build_routes_folium_map(
    depot: dict[str, Any],
    routes: list[dict[str, Any]],
    unassigned_orders: list[dict[str, Any]] | None = None,
    selected_vehicle_id: str = "All",
    return_to_depot: bool = True,
    graph_filename: str = "kurnool_drive.graphml",
    highlighted_order_id: str | None = None,
) -> folium.Map:
    """Build an interactive Folium OpenStreetMap map with actual road-following route polylines."""
    center = [float(depot["latitude"]), float(depot["longitude"])]
    fmap = folium.Map(location=center, zoom_start=13, tiles="OpenStreetMap", control_scale=True)

    graph, _ = get_road_network(filename=graph_filename, download_if_missing=False)

    # Depot marker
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

        full_polyline: list[tuple[float, float]] = []
        for (lat1, lon1), (lat2, lon2) in zip(waypoints[:-1], waypoints[1:]):
            seg = get_road_polyline(graph, lat1, lon1, lat2, lon2)
            if full_polyline and seg:
                full_polyline.extend(seg[1:])
            else:
                full_polyline.extend(seg)

        if full_polyline:
            folium.PolyLine(
                locations=full_polyline,
                color=color,
                weight=4.5,
                opacity=0.88,
                tooltip=f"{vid} • {route['total_distance_km']:.2f} km • {route['stop_count']} stops",
            ).add_to(layer)

        for stop in stops:
            is_urgent = stop.get("priority") == "Urgent" or stop["order_id"] == highlighted_order_id
            border_color = PALETTE["danger"] if is_urgent else "#FFFFFF"
            badge_bg = PALETTE["accent_secondary"] if stop["order_id"] == highlighted_order_id else color
            seq = stop["stop_sequence"]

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
                f"<b>Demand:</b> {stop['demand']} kg | <b>Window:</b> {stop['earliest_time']}-{stop['latest_time']}<br>"
                f"<b>Est. Arrival:</b> {stop['arrival_time']} | <b>Leg:</b> {stop['leg_distance_km']} km<br>"
                f"<b>Status:</b> {stop.get('delivery_status', 'Assigned')}"
                f"</div>"
            )
            folium.Marker(
                location=[float(stop["latitude"]), float(stop["longitude"])],
                tooltip=f"#{seq} {stop['order_id']} — {stop['customer_name']} (ETA {stop['arrival_time']})",
                popup=folium.Popup(popup_html, max_width=300),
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
    return fmap

