"""Live Route Tracking page with synchronised simulated clock, driver validation, and Map Legend."""

from __future__ import annotations

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.config import PALETTE, VEHICLE_COLORS
from src.driver_manager import DriverManager
from src.eta_calculator import evaluate_run_tracking_state
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.road_network import get_road_network, get_road_polyline_with_status
from src.route_manager import RouteManager
from src.time_utils import format_time_12h, minutes_to_12h_str
from src.ui_components import render_kpi_card, render_map_legend, render_page_header, render_simulation_banner


def _draw_polyline_segment(
    fmap: folium.Map,
    graph: object,
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    color: str,
    weight: float,
    opacity: float,
) -> int:
    """Render a road-following polyline segment (or dashed fallback) and return fallback count."""
    seg_info = get_road_polyline_with_status(graph, lat1, lon1, lat2, lon2)
    coords = seg_info["coords"]
    if not coords:
        return 0
    if seg_info["is_road_geometry"]:
        folium.PolyLine(coords, color=color, weight=weight, opacity=opacity).add_to(fmap)
        return 0
    folium.PolyLine(
        coords,
        color=PALETTE["danger"],
        weight=2.5,
        opacity=0.7,
        dash_array="6, 8",
        tooltip=f"Fallback segment: {seg_info['reason']}",
    ).add_to(fmap)
    return 1


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Live Route Tracking",
        "Route Monitoring & Delivery Progress",
        "Monitor active vehicle progress, completed vs pending stops, and estimated arrival times.",
    )
    render_simulation_banner(
        "SIMULATED LIVE DATA — Real GPS hardware telemetry is not connected. Vehicle positions and ETAs are simulated from cached OpenStreetMap routes and configured speeds."
    )

    route_mgr = RouteManager(db)
    fleet_mgr = FleetManager(db)
    drv_mgr = DriverManager(db)
    order_mgr = OrderManager(db)

    latest_run = route_mgr.get_latest_run()
    if not latest_run or not latest_run.get("routes"):
        st.info("No active route plan found. Run optimisation in **Route Optimisation** first.")
        return

    cfg = db.get_config()
    vehicles = fleet_mgr.list_vehicles()
    drivers = drv_mgr.list_drivers()
    all_orders = order_mgr.list_orders()
    assignments = route_mgr.get_run_assignments(latest_run["run_id"])

    min_clock = 8 * 60   # 480 = 8:00 AM
    max_clock = 19 * 60  # 1140 = 7:00 PM
    try:
        saved_clock = int(cfg.get("sim_clock_minutes", 11 * 60 + 15))
    except (TypeError, ValueError):
        saved_clock = 11 * 60 + 15
    default_clock = max(min_clock, min(max_clock, saved_clock))
    if "tracking_sim_clock_min" not in st.session_state:
        st.session_state["tracking_sim_clock_min"] = default_clock

    persisted_delivered_cnt = sum(1 for a in assignments if a["delivery_status"] == "Delivered")

    c1, c2, c3 = st.columns([2.2, 1.3, 0.9])
    with c1:
        sim_minutes = st.slider(
            "Simulated Dispatch Time",
            min_value=min_clock,
            max_value=max_clock,
            step=15,
            key="tracking_sim_clock_min",
        )
        view_mode = st.radio(
            "Tracking Mode",
            ["Chronological Clock Replay", "Persisted Delivery State (Monotonic)"],
            horizontal=True,
            key="tracking_view_mode",
            help="Replay evaluates the route schedule cleanly at the selected clock without modifying database records; Sync commits monotonically without erasing prior completed deliveries.",
        )
        st.caption(
            f"Simulated Clock: **{minutes_to_12h_str(sim_minutes)}** ({sim_minutes} min) · "
            f"Warehouse: **{latest_run['depot']['name']}** · "
            f"Persisted Completed in DB: **{persisted_delivered_cnt} / {len(assignments)}**"
        )
    with c2:
        st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)
        if st.button("Sync Stop Statuses to Clock", type="secondary", use_container_width=True):
            route_mgr.sync_run_statuses_to_clock(latest_run["run_id"], sim_minutes)
            st.session_state["tracking_sync_notice"] = (
                f"Synchronised stop statuses and vehicle telemetry to {minutes_to_12h_str(sim_minutes)} (completed history preserved)."
            )
            st.rerun()
    with c3:
        st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)
        if st.button("Refresh View", type="primary", use_container_width=True):
            st.rerun()

    if st.session_state.get("tracking_sync_notice"):
        st.success(st.session_state.pop("tracking_sync_notice"))

    tracking = evaluate_run_tracking_state(
        run_bundle=latest_run,
        vehicles=vehicles,
        drivers=drivers,
        assignments=assignments,
        sim_time_min=sim_minutes,
        all_orders=all_orders,
        preserve_db_completed=(view_mode == "Persisted Delivery State (Monotonic)"),
    )

    for warn_msg in tracking["warnings"]:
        st.warning(warn_msg)

    # Row 1 KPIs (Primary Operational Counts)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Active Vehicles",
            f"{tracking['active_vehicles']}",
            f"Available: {tracking['available_vehicles']} · Active Drivers: {tracking['active_drivers']}",
        )
    with k2:
        render_kpi_card(
            "Completed Stops",
            f"{tracking['completed_stops']}",
            f"of {tracking['total_assigned_stops']} assigned stops",
            variant="success",
        )
    with k3:
        render_kpi_card(
            "Remaining Stops",
            f"{tracking['remaining_stops']}",
            f"Pending: {tracking['pending_stops']} · In Transit: {tracking['in_transit_stops']}",
            variant="warning",
        )
    with k4:
        render_kpi_card(
            "Overall Progress",
            f"{tracking['overall_progress_pct']:.1f}%",
            f"Clock: {tracking['sim_time_12h']} ({tracking['completed_stops']}/{tracking['total_assigned_stops']})",
        )

    st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)

    # Row 2 KPIs (Reconciled Breakdown: Dispatched, In-Transit Vehicles, Pending Stops, In-Transit / Delayed)
    r2c1, r2c2, r2c3, r2c4 = st.columns(4)
    with r2c1:
        render_kpi_card(
            "Dispatched / Available",
            f"{tracking['dispatched_vehicles']} / {tracking['available_vehicles']}",
            f"{tracking['active_drivers']} active drivers at {latest_run['depot']['name']}",
        )
    with r2c2:
        render_kpi_card(
            "Vehicles In Transit",
            f"{tracking['vehicles_in_transit']}",
            f"Travelling or serving at {tracking['sim_time_12h']}",
            variant="accent",
        )
    with r2c3:
        render_kpi_card(
            "Pending / In-Transit Stops",
            f"{tracking['pending_stops']} / {tracking['in_transit_stops']}",
            f"Pending: {tracking['pending_stops']} · En route/serving: {tracking['in_transit_stops']}",
        )
    with r2c4:
        render_kpi_card(
            "Delayed Stops",
            f"{tracking['delayed_stops']}",
            f"Past window by {tracking['sim_time_12h']} ({tracking['failed_stops']} failed)",
            variant="warning" if tracking["delayed_stops"] > 0 else "neutral",
        )

    st.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)

    depot = latest_run["depot"]
    fmap = folium.Map(
        location=[float(depot["latitude"]), float(depot["longitude"])],
        zoom_start=13,
        tiles="OpenStreetMap",
    )
    graph, _ = get_road_network(filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"))
    folium.Marker(
        [float(depot["latitude"]), float(depot["longitude"])],
        tooltip=f"Warehouse: {depot['name']}",
        icon=folium.Icon(color="darkblue", icon="warehouse", prefix="fa"),
    ).add_to(fmap)

    fallback_count = 0
    return_to_depot = bool(latest_run.get("return_to_depot", True))
    v_states = tracking["vehicle_states"]

    for idx, vs in enumerate(v_states):
        vid = vs["vehicle_id"]
        color = VEHICLE_COLORS[idx % len(VEHICLE_COLORS)]
        stops = vs["stops"]
        if not stops:
            continue

        # Completed legs (faded) vs Remaining legs from simulated position (bright)
        first_pending_idx = next(
            (i for i, s in enumerate(stops) if s["computed_status"] not in ("Delivered", "Failed")),
            None,
        )
        depot_pt = (float(depot["latitude"]), float(depot["longitude"]))
        stop_pts = [(float(s["latitude"]), float(s["longitude"])) for s in stops]

        if first_pending_idx is None:
            completed_pts = [depot_pt] + stop_pts
            for (a1, o1), (a2, o2) in zip(completed_pts[:-1], completed_pts[1:]):
                fallback_count += _draw_polyline_segment(fmap, graph, a1, o1, a2, o2, color, 2.5, 0.35)
            if return_to_depot and vs["is_in_transit"]:
                fallback_count += _draw_polyline_segment(
                    fmap, graph, vs["sim_lat"], vs["sim_lon"], depot_pt[0], depot_pt[1], color, 4.0, 0.85
                )
            elif return_to_depot:
                fallback_count += _draw_polyline_segment(
                    fmap, graph, stop_pts[-1][0], stop_pts[-1][1], depot_pt[0], depot_pt[1], color, 2.5, 0.35
                )
        else:
            if first_pending_idx > 0:
                completed_pts = [depot_pt] + stop_pts[:first_pending_idx]
                for (a1, o1), (a2, o2) in zip(completed_pts[:-1], completed_pts[1:]):
                    fallback_count += _draw_polyline_segment(fmap, graph, a1, o1, a2, o2, color, 2.5, 0.35)
            rem_pts = [(vs["sim_lat"], vs["sim_lon"])] + stop_pts[first_pending_idx:]
            if return_to_depot:
                rem_pts.append(depot_pt)
            for (a1, o1), (a2, o2) in zip(rem_pts[:-1], rem_pts[1:]):
                fallback_count += _draw_polyline_segment(fmap, graph, a1, o1, a2, o2, color, 4.0, 0.85)

        for s in stops:
            disp_st = s["display_status"]
            if disp_st == "Delivered":
                fill = PALETTE["success"]
                border = "#FFFFFF"
                rad = 5.5
            elif disp_st == "In Transit":
                fill = "#FF8C00"
                border = "#202B33"
                rad = 7.0
            elif disp_st == "Failed":
                fill = PALETTE["danger"]
                border = "#FFFFFF"
                rad = 6.0
            else:
                fill = color
                border = "#FFFFFF"
                rad = 5.5

            folium.CircleMarker(
                location=[float(s["latitude"]), float(s["longitude"])],
                radius=rad,
                color=border,
                weight=1.8,
                fill=True,
                fill_color=fill,
                fill_opacity=0.95,
                tooltip=(
                    f"{vid} ({vs['registration_number']}) #{s['stop_sequence']} {s['order_id']} "
                    f"[{disp_st}] · ETA {format_time_12h(s['arrival_time'])} · Done {format_time_12h(s['departure_time'])}"
                ),
            ).add_to(fmap)

        marker_color = "red" if not vs["driver_valid"] else ("orange" if vs["is_in_transit"] else "blue")
        folium.Marker(
            location=[vs["sim_lat"], vs["sim_lon"]],
            tooltip=(
                f"SIMULATED {vid} ({vs['registration_number']}) · {vs['driver_name']}: "
                f"{vs['op_state']} | Rem: {vs['remaining_distance_km']:.2f} km"
            ),
            icon=folium.Icon(color=marker_color, icon="truck", prefix="fa"),
        ).add_to(fmap)

    map_col, list_col = st.columns([1.45, 1.05], gap="large")
    with map_col:
        st_folium(fmap, height=470, use_container_width=True, returned_objects=[])
        legend_items = [
            {"color": "#0038A8", "shape": "circle", "label": f"Warehouse ({depot['name']})"},
            {"color": "#FF8C00", "shape": "circle", "label": "Simulated Vehicle / In-Transit Stop"},
            {"color": PALETTE["success"], "shape": "circle", "label": "Completed Stop (Delivered)"},
            {"color": PALETTE["brand_primary"], "shape": "circle", "label": "Pending Stop (Scheduled)"},
        ]
        if fallback_count > 0:
            legend_items.append({"color": PALETTE["danger"], "shape": "dashed", "label": "Fallback Line"})
        render_map_legend(
            items=legend_items,
            routes=latest_run["routes"],
            title="Tracking Map Legend",
        )

    with list_col:
        st.markdown("#### Vehicle Progress (Simulated)")
        for vs in v_states:
            drv_tag = f"{vs['driver_name']} ({vs['driver_id']})" if vs["driver_id"] else vs["driver_name"]
            with st.container(border=True):
                st.markdown(
                    f"**{vs['vehicle_id']}** · `{vs['registration_number']}` · Driver: **{drv_tag}**"
                )
                if not vs["driver_valid"]:
                    st.warning(f"Dispatch Blocked: {vs['dispatch_issue']}")
                else:
                    st.caption(f"State: `{vs['op_state']}` · Shift: {vs['shift_window']}")
                st.caption(
                    f"Completed: **{vs['completed_stops']}** | In Transit: **{vs['in_transit_stops']}** | "
                    f"Pending: **{vs['pending_stops']}** | Next ETA: **{vs['next_eta']}** | "
                    f"Remaining: **{vs['remaining_distance_km']:.2f} km** (of {vs['total_distance_km']:.2f} km)"
                )
                st.progress(min(1.0, vs["progress_pct"] / 100.0))

    # Completed Deliveries by Driver
    st.subheader("Completed Deliveries by Driver")
    if tracking["completed_by_driver"]:
        drv_rows = [
            {
                "Driver ID": d["driver_id"],
                "Driver": d["driver_name"],
                "Assigned Vehicle(s)": ", ".join(d["vehicle_ids"]),
                "Completed": d["completed_stops"],
                "In Transit": d["in_transit_stops"],
                "Pending": d["pending_stops"],
                "Total Assigned": d["total_stops"],
            }
            for d in tracking["completed_by_driver"]
        ]
        st.dataframe(pd.DataFrame(drv_rows), use_container_width=True, hide_index=True)

    # Outstanding / Post-7 PM Reasons
    if tracking["outstanding_stops"] or tracking["unassigned_reasons"]:
        with st.expander(
            f"Remaining & Unassigned Deliveries Reason Breakdown "
            f"({len(tracking['outstanding_stops'])} scheduled remaining · "
            f"{len(tracking['unassigned_reasons'])} unassigned in run)",
            expanded=(sim_minutes >= max_clock and len(tracking["outstanding_stops"]) > 0),
        ):
            if tracking["outstanding_stops"]:
                out_df = pd.DataFrame(
                    [
                        {
                            "Order ID": s["order_id"],
                            "Vehicle": s["vehicle_id"],
                            "Driver": s["driver_name"],
                            "Seq": s["stop_sequence"],
                            "Window": f"{format_time_12h(s['earliest_time'])} – {format_time_12h(s['latest_time'])}",
                            "ETA / Finish": f"{format_time_12h(s['arrival_time'])} / {format_time_12h(s['departure_time'])}",
                            "Status": s["display_status"],
                            "Reason": s["pending_reason"],
                        }
                        for s in tracking["outstanding_stops"]
                    ]
                )
                st.dataframe(out_df, use_container_width=True, hide_index=True)
            if tracking["unassigned_reasons"]:
                st.markdown("**Unassigned Orders in Optimisation Run**")
                st.dataframe(pd.DataFrame(tracking["unassigned_reasons"]), use_container_width=True, hide_index=True)

    st.subheader("Stop-Level Delivery Status Controls")
    chosen_vid = st.selectbox("Filter Stops by Vehicle", ["All"] + [vs["vehicle_id"] for vs in v_states])
    evaluated_rows = [
        {
            "vehicle_id": vs["vehicle_id"],
            "driver_name": vs["driver_name"],
            "stop_sequence": s["stop_sequence"],
            "order_id": s["order_id"],
            "customer_name": s["customer_name"],
            "arrival_time": format_time_12h(s["arrival_time"]),
            "waiting_min": round(float(s.get("waiting_minutes", 0.0)), 1),
            "service_start": format_time_12h(s.get("service_start_time", s["arrival_time"])),
            "service_complete": format_time_12h(s.get("service_completion_time", s["departure_time"])),
            "departure_time": format_time_12h(s["departure_time"]),
            "earliest_time": format_time_12h(s["earliest_time"]),
            "latest_time": format_time_12h(s["latest_time"]),
            "stage": s.get("operational_stage", s["display_status"]),
            "delivery_status": s["display_status"],
            "reason": s["pending_reason"] or "Completed",
        }
        for vs in v_states
        if chosen_vid == "All" or vs["vehicle_id"] == chosen_vid
        for s in vs["stops"]
    ]
    if evaluated_rows:
        st.dataframe(pd.DataFrame(evaluated_rows), use_container_width=True, hide_index=True, height=290)

        sc1, sc2, sc3 = st.columns([2, 1.2, 1])
        with sc1:
            upd_oid = st.selectbox("Select Stop Order ID", [r["order_id"] for r in evaluated_rows])
        with sc2:
            new_stat = st.selectbox("Set Delivery Status", ["Assigned", "In Transit", "Delivered", "Failed"])
        with sc3:
            st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
            if st.button("Update Stop Status", type="secondary", use_container_width=True):
                route_mgr.update_assignment_status(latest_run["run_id"], upd_oid, new_stat, status_source="manual")
                st.success(f"Updated {upd_oid} -> {new_stat}")
                st.rerun()
