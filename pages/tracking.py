"""Live Route Tracking page with 12-hour clock, simulated telemetry disclosures, and Map Legend."""

from __future__ import annotations

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.config import PALETTE, VEHICLE_COLORS
from src.order_manager import parse_time_to_minutes
from src.road_network import get_road_network, get_road_polyline_with_status
from src.route_manager import RouteManager
from src.time_utils import format_time_12h, minutes_to_12h_str
from src.ui_components import render_kpi_card, render_map_legend, render_page_header, render_simulation_banner


def _interpolate_simulated_vehicle_position(
    depot: dict,
    route: dict,
    sim_time_min: int,
) -> tuple[float, float, str]:
    """Derive deterministic simulated vehicle position along its scheduled route for a given clock."""
    stops = route.get("stops", [])
    if not stops:
        return float(depot["latitude"]), float(depot["longitude"]), "At Depot (Idle)"

    shift_start = parse_time_to_minutes(route["shift_start"])
    if sim_time_min <= shift_start:
        return float(depot["latitude"]), float(depot["longitude"]), "Preparing at Depot"

    prev_lat, prev_lon = float(depot["latitude"]), float(depot["longitude"])
    prev_dep = shift_start

    for stop in stops:
        arr = parse_time_to_minutes(stop["arrival_time"])
        dep = parse_time_to_minutes(stop["departure_time"])
        s_lat, s_lon = float(stop["latitude"]), float(stop["longitude"])

        if sim_time_min < arr:
            span = max(1, arr - prev_dep)
            frac = max(0.0, min(1.0, (sim_time_min - prev_dep) / span))
            return (
                prev_lat + frac * (s_lat - prev_lat),
                prev_lon + frac * (s_lon - prev_lon),
                f"En route to {stop['order_id']} (ETA {format_time_12h(stop['arrival_time'])})",
            )
        if arr <= sim_time_min <= dep:
            return s_lat, s_lon, f"Serving {stop['order_id']} ({stop['customer_name']})"

        prev_lat, prev_lon = s_lat, s_lon
        prev_dep = dep

    return float(depot["latitude"]), float(depot["longitude"]), f"Completed ({route['stop_count']} stops)"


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
    latest_run = route_mgr.get_latest_run()
    if not latest_run or not latest_run.get("routes"):
        st.info("No active route plan found. Run optimisation in **Route Optimisation** first.")
        return

    cfg = db.get_config()
    routes = latest_run["routes"]
    assignments = route_mgr.get_run_assignments(latest_run["run_id"])
    status_by_order = {a["order_id"]: a["delivery_status"] for a in assignments}

    c1, c2, c3 = st.columns([2.2, 1.3, 0.9])
    with c1:
        sim_minutes = st.slider(
            "Simulated Dispatch Time",
            min_value=8 * 60,
            max_value=19 * 60,
            value=11 * 60 + 15,
            step=15,
        )
        st.caption(f"Simulated Clock: **{minutes_to_12h_str(sim_minutes)}** · Warehouse: **{latest_run['depot']['name']}**")
    with c2:
        st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)
        if st.button("Sync Stop Statuses to Clock", type="secondary", use_container_width=True):
            for r in routes:
                for s in r["stops"]:
                    dep_m = parse_time_to_minutes(s["departure_time"])
                    arr_m = parse_time_to_minutes(s["arrival_time"])
                    if sim_minutes >= dep_m:
                        route_mgr.update_assignment_status(latest_run["run_id"], s["order_id"], "Delivered")
                    elif sim_minutes >= arr_m - 15:
                        route_mgr.update_assignment_status(latest_run["run_id"], s["order_id"], "In Transit")
                    else:
                        route_mgr.update_assignment_status(latest_run["run_id"], s["order_id"], "Assigned")
            st.success(f"Synced stop statuses to {minutes_to_12h_str(sim_minutes)}.")
            st.rerun()
    with c3:
        st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)
        if st.button("Refresh View", type="primary", use_container_width=True):
            st.rerun()

    completed_cnt = sum(1 for v in status_by_order.values() if v == "Delivered")
    in_transit_cnt = sum(1 for v in status_by_order.values() if v == "In Transit")
    pending_cnt = len(status_by_order) - completed_cnt

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Active Vehicles", f"{len(routes)}", f"From {latest_run['depot']['name']}")
    with k2:
        render_kpi_card("Completed Stops", f"{completed_cnt}", f"of {len(status_by_order)} assigned stops", variant="success")
    with k3:
        render_kpi_card("Remaining Stops", f"{pending_cnt}", f"{in_transit_cnt} currently in transit", variant="warning")
    with k4:
        pct_done = (completed_cnt / len(status_by_order) * 100.0) if status_by_order else 0.0
        render_kpi_card("Overall Progress", f"{pct_done:.1f}%", f"Clock: {minutes_to_12h_str(sim_minutes)}")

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

    vehicle_telemetry_rows = []
    fallback_count = 0
    for idx, route in enumerate(routes):
        vid = route["vehicle_id"]
        color = VEHICLE_COLORS[idx % len(VEHICLE_COLORS)]
        stops = route["stops"]

        done_stops = [s for s in stops if status_by_order.get(s["order_id"], s.get("delivery_status")) == "Delivered"]
        rem_stops = [s for s in stops if status_by_order.get(s["order_id"], s.get("delivery_status")) != "Delivered"]

        pts = [(float(depot["latitude"]), float(depot["longitude"]))] + [
            (float(s["latitude"]), float(s["longitude"])) for s in stops
        ]
        if latest_run.get("return_to_depot", True):
            pts.append((float(depot["latitude"]), float(depot["longitude"])))

        for (a1, o1), (a2, o2) in zip(pts[:-1], pts[1:]):
            seg_info = get_road_polyline_with_status(graph, a1, o1, a2, o2)
            coords = seg_info["coords"]
            if not coords:
                continue
            if seg_info["is_road_geometry"]:
                folium.PolyLine(coords, color=color, weight=3.5, opacity=0.75).add_to(fmap)
            else:
                fallback_count += 1
                folium.PolyLine(
                    coords,
                    color=PALETTE["danger"],
                    weight=2.5,
                    opacity=0.7,
                    dash_array="6, 8",
                    tooltip=f"Fallback segment: {seg_info['reason']}",
                ).add_to(fmap)

        for s in stops:
            st_val = status_by_order.get(s["order_id"], "Assigned")
            fill = PALETTE["success"] if st_val == "Delivered" else color
            folium.CircleMarker(
                location=[float(s["latitude"]), float(s["longitude"])],
                radius=5.5,
                color="#FFFFFF",
                weight=1.5,
                fill=True,
                fill_color=fill,
                fill_opacity=0.95,
                tooltip=f"{vid} #{s['stop_sequence']} {s['order_id']} ({st_val}) • ETA {format_time_12h(s['arrival_time'])}",
            ).add_to(fmap)

        sim_lat, sim_lon, sim_state = _interpolate_simulated_vehicle_position(depot, route, sim_minutes)
        folium.Marker(
            location=[sim_lat, sim_lon],
            tooltip=f"SIMULATED {vid} ({route['driver_name']}): {sim_state}",
            icon=folium.Icon(color="orange", icon="truck", prefix="fa"),
        ).add_to(fmap)

        next_eta_raw = rem_stops[0]["arrival_time"] if rem_stops else route["estimated_finish_time"]
        vehicle_telemetry_rows.append(
            {
                "Vehicle ID": vid,
                "Driver": route["driver_name"],
                "Completed": len(done_stops),
                "Pending": len(rem_stops),
                "Next Stop / Finish ETA": format_time_12h(next_eta_raw),
                "Route Distance (km)": route["total_distance_km"],
                "Simulated Status": sim_state,
                "Progress": round(len(done_stops) / max(1, len(stops)) * 100.0, 1),
            }
        )

    map_col, list_col = st.columns([1.45, 1.05], gap="large")
    with map_col:
        st_folium(fmap, height=470, use_container_width=True, returned_objects=[])
        legend_items = [
            {"color": "#0038A8", "shape": "circle", "label": f"Warehouse ({depot['name']})"},
            {"color": "#FF8C00", "shape": "circle", "label": "Simulated Vehicle Position"},
            {"color": PALETTE["success"], "shape": "circle", "label": "Completed Stop (Delivered)"},
        ]
        if fallback_count > 0:
            legend_items.append({"color": PALETTE["danger"], "shape": "dashed", "label": "Fallback Line"})
        render_map_legend(items=legend_items, routes=routes, title="Tracking Map Legend")

    with list_col:
        st.markdown("#### Vehicle Progress (Simulated)")
        for row in vehicle_telemetry_rows:
            with st.container(border=True):
                st.markdown(f"**{row['Vehicle ID']}** · {row['Driver']} — `{row['Simulated Status']}`")
                st.caption(
                    f"Completed: {row['Completed']} | Pending: {row['Pending']} | "
                    f"Next ETA: {row['Next Stop / Finish ETA']} | {row['Route Distance (km)']:.2f} km"
                )
                st.progress(min(1.0, row["Progress"] / 100.0))

    st.subheader("Stop-Level Delivery Status Controls")
    chosen_vid = st.selectbox("Filter Stops by Vehicle", ["All"] + [r["vehicle_id"] for r in routes])
    filtered_assign = [
        a for a in assignments if chosen_vid == "All" or a["vehicle_id"] == chosen_vid
    ]
    if filtered_assign:
        assign_df = pd.DataFrame(filtered_assign).copy()
        for tcol in ["arrival_time", "earliest_time", "latest_time"]:
            if tcol in assign_df.columns:
                assign_df[tcol] = assign_df[tcol].apply(format_time_12h)
        st.dataframe(
            assign_df[
                [
                    "vehicle_id",
                    "stop_sequence",
                    "order_id",
                    "customer_name",
                    "arrival_time",
                    "earliest_time",
                    "latest_time",
                    "priority",
                    "delivery_status",
                ]
            ],
            use_container_width=True,
            hide_index=True,
            height=290,
        )

        sc1, sc2, sc3 = st.columns([2, 1.2, 1])
        with sc1:
            upd_oid = st.selectbox("Select Stop Order ID", [a["order_id"] for a in filtered_assign])
        with sc2:
            new_stat = st.selectbox("Set Delivery Status", ["Assigned", "In Transit", "Delivered", "Failed"])
        with sc3:
            st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
            if st.button("Update Stop Status", type="secondary", use_container_width=True):
                route_mgr.update_assignment_status(latest_run["run_id"], upd_oid, new_stat)
                st.success(f"Updated {upd_oid} -> {new_stat}")
                st.rerun()
