"""Overview operations dashboard page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import DatabaseManager
from src.analytics import (
    build_distance_comparison_chart,
    build_status_distribution_chart,
    build_time_window_activity_chart,
    build_vehicle_utilisation_chart,
    compute_dashboard_kpis,
)
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager
from src.time_utils import format_time_12h
from src.ui_components import render_kpi_card, render_page_header, render_simulation_banner


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Operations Overview",
        "Last-Mile Delivery Control Tower",
        "Real-time operational metrics, fleet utilisation, and OR-Tools route savings for Kurnool Hub.",
    )
    render_simulation_banner(
        "DEMONSTRATION DATA — Displaying seeded Kurnool retail & pharmacy delivery records and SQLite optimisation runs."
    )

    route_mgr = RouteManager(db)
    order_mgr = OrderManager(db)
    fleet_mgr = FleetManager(db)

    runs = route_mgr.list_runs(limit=50)
    all_orders = order_mgr.list_orders()
    vehicles = fleet_mgr.list_vehicles()

    # Controls bar: run/date filter, refresh, quick optimise
    ctrl_col1, ctrl_col2, ctrl_col3, ctrl_col4 = st.columns([2.2, 1.4, 1.0, 1.4])
    with ctrl_col1:
        run_options = ["Latest Optimisation Run"] + [
            f"{r['run_id']} ({r['created_at']})" for r in runs
        ]
        selected_run_label = st.selectbox("Optimisation Run Scope", options=run_options, label_visibility="collapsed")
        selected_run_id = None
        if selected_run_label != "Latest Optimisation Run":
            selected_run_id = selected_run_label.split(" ")[0]

    with ctrl_col2:
        priority_filter = st.selectbox(
            "Priority Slice",
            ["All Priorities", "Urgent", "High", "Normal"],
            label_visibility="collapsed",
        )
    with ctrl_col3:
        if st.button("Refresh", type="secondary", use_container_width=True):
            st.rerun()
    with ctrl_col4:
        if st.button("Optimise Routes", type="primary", use_container_width=True):
            st.session_state["active_page"] = "Route Optimisation"
            st.rerun()

    kpis = compute_dashboard_kpis(db, run_id=selected_run_id)
    latest_run = kpis["latest_run"]
    latest_data = kpis["latest_run_data"]
    routes = latest_data.get("routes", []) if latest_data else []

    filtered_orders = (
        all_orders
        if priority_filter == "All Priorities"
        else [o for o in all_orders if o["priority"] == priority_filter]
    )

    # 8 KPI cards (2 clean rows of 4)
    r1 = st.columns(4)
    with r1[0]:
        render_kpi_card(
            "Total Orders",
            f"{len(filtered_orders)}",
            f"{kpis['delivered_count']} delivered • {kpis['assigned_in_run']} assigned • {kpis['unassigned_in_run']} unassigned",
        )
    with r1[1]:
        render_kpi_card(
            "Enabled Vehicles",
            f"{kpis['active_vehicles']} / {kpis['total_vehicles']}",
            f"{latest_run['vehicles_used'] if latest_run else 0} dispatched • {kpis['moving_vehicles']} in transit",
        )
    with r1[2]:
        render_kpi_card(
            "Baseline Distance",
            f"{kpis['baseline_distance_km']:.1f} km",
            "Nearest-Neighbour benchmark",
            variant="accent",
        )
    with r1[3]:
        render_kpi_card(
            "Optimised Distance",
            f"{kpis['optimised_distance_km']:.1f} km",
            "Google OR-Tools CVRPTW",
            variant="success",
        )

    st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)
    r2 = st.columns(4)
    with r2[0]:
        if kpis["comparison_valid"] and kpis["distance_saved_pct"] is not None:
            saved_val = f"{kpis['distance_saved_pct']:.1f}%"
            saved_delta = f"{(kpis['baseline_distance_km'] - kpis['optimised_distance_km']):.1f} km reduced (matched set)"
        else:
            saved_val = "N/A"
            saved_delta = "Baseline vs OR-Tools order sets differ"
        render_kpi_card(
            "Distance Saved",
            saved_val,
            saved_delta,
            variant="success" if kpis["comparison_valid"] else "warning",
        )
    with r2[1]:
        render_kpi_card(
            "On-Time Deliveries",
            f"{kpis['on_time_pct']:.1f}%",
            f"Of assigned ({kpis['on_time_all_pct']:.1f}% of all requested)",
        )
    with r2[2]:
        render_kpi_card(
            "Pending Deliveries",
            f"{kpis['pending_deliveries']}",
            "Pending, Assigned, or In Transit",
            variant="warning",
        )
    with r2[3]:
        render_kpi_card(
            "Solver Execution Time",
            f"{kpis['solver_exec_sec']:.2f} s",
            f"Status: {latest_run['solver_status'] if latest_run else 'Not run'}",
        )

    st.markdown("<div style='height:0.9rem'></div>", unsafe_allow_html=True)

    # Charts Row 1: Route Performance & Delivery Status Distribution
    c1, c2 = st.columns([1.35, 1.0])
    with c1:
        st.plotly_chart(build_distance_comparison_chart(runs), use_container_width=True)
    with c2:
        st.plotly_chart(build_status_distribution_chart(filtered_orders), use_container_width=True)

    # Charts Row 2: Vehicle Utilisation & Delivery Activity
    c3, c4 = st.columns([1.15, 1.2])
    with c3:
        st.plotly_chart(build_vehicle_utilisation_chart(routes, vehicles), use_container_width=True)
    with c4:
        st.plotly_chart(build_time_window_activity_chart(filtered_orders), use_container_width=True)

    # Bottom summaries: Latest optimisation results, Active Fleet, Recent Orders
    st.subheader("Latest Optimisation Results & Fleet Summary")
    s1, s2 = st.columns([1.0, 1.4])
    with s1:
        if latest_run:
            st.markdown(
                f"""
                <div class="ro-card">
                    <div style="font-weight:700;font-size:0.95rem;margin-bottom:0.5rem;">
                        Run {latest_run['run_id']}
                    </div>
                    <div style="font-size:0.84rem;line-height:1.7;color:#202B33;">
                        <b>Solver Status:</b> {latest_run['solver_status']}<br>
                        <b>Distance Source:</b> {latest_run['distance_mode']}<br>
                        <b>Assigned Orders:</b> {latest_run['assigned_orders']} / {latest_run['total_orders']}
                        (Unassigned: {latest_run['unassigned_orders']})<br>
                        <b>Vehicles Dispatched:</b> {latest_run['vehicles_used']}<br>
                        <b>Total Travel Time:</b> {latest_run['total_travel_time_min']:.1f} min @ {latest_run['speed_kmh']} km/h<br>
                        <b>Baseline vs Optimised:</b> {latest_run['baseline_distance_km']:.2f} km → {latest_run['optimised_distance_km']:.2f} km
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.info("No optimisation run executed yet. Click 'Optimise Routes' to generate your first Kurnool dispatch plan.")

    with s2:
        fleet_rows = [
            {
                "Vehicle ID": v["vehicle_id"],
                "Type": v["vehicle_type"],
                "Driver": v["driver_name"],
                "Load (kg)": f"{v['current_load']:.1f} / {v['max_capacity']:.0f}",
                "Shift": f"{format_time_12h(v['shift_start'])} – {format_time_12h(v['shift_end'])}",
                "Status": v["status"],
            }
            for v in vehicles
        ]
        st.dataframe(pd.DataFrame(fleet_rows), use_container_width=True, hide_index=True, height=250)

    st.subheader("Recent Orders")
    recent_df = pd.DataFrame(filtered_orders[:15])
    if not recent_df.empty:
        recent_df["earliest_time"] = recent_df["earliest_time"].apply(format_time_12h)
        recent_df["latest_time"] = recent_df["latest_time"].apply(format_time_12h)
        display_cols = [
            "order_id",
            "customer_name",
            "customer_address",
            "demand",
            "earliest_time",
            "latest_time",
            "priority",
            "status",
        ]
        st.dataframe(recent_df[display_cols], use_container_width=True, hide_index=True)
    else:
        st.info("No orders match the current filter.")

