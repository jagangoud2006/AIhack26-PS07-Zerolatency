"""Urgent Order dynamic re-optimisation workflow and before/after comparison."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.order_manager import OrderManager
from src.route_manager import RouteManager, build_routes_folium_map
from src.ui_components import render_kpi_card, render_page_header, render_simulation_banner
from src.urgent_orders import handle_urgent_order_reoptimisation


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Urgent Orders",
        "Dynamic Urgent Order Re-Optimisation",
        "Insert a high-priority urgent delivery into an active dispatch plan while preserving completed stops.",
    )
    render_simulation_banner(
        "SIMULATED IN-PROGRESS SCENARIO — Vehicles follow simulated schedules from the latest run. Already-delivered stops remain locked while remaining routes are recalculated via OR-Tools."
    )

    route_mgr = RouteManager(db)
    order_mgr = OrderManager(db)
    cfg = db.get_config()

    latest_run = route_mgr.get_latest_run()
    if not latest_run or not latest_run.get("routes"):
        st.warning("No active optimised route plan found. Run **Route Optimisation** first before inserting an urgent order.")
        return

    assignments = route_mgr.get_run_assignments(latest_run["run_id"])
    delivered_cnt = sum(1 for a in assignments if a["delivery_status"] == "Delivered")

    # Quick simulation helper if no deliveries are marked completed yet
    sim_col1, sim_col2 = st.columns([2.5, 1.2])
    with sim_col1:
        st.info(
            f"Active Plan: **{latest_run['run_id']}** · "
            f"**{delivered_cnt}** of **{len(assignments)}** assigned stops are currently marked `Delivered` (preserved during re-optimisation)."
        )
    with sim_col2:
        if st.button("Simulate First 15 Stops Completed", type="secondary", use_container_width=True):
            count = 0
            for r in latest_run["routes"]:
                for s in r["stops"][:2]:
                    route_mgr.update_assignment_status(latest_run["run_id"], s["order_id"], "Delivered")
                    count += 1
                    if count >= 15:
                        break
                if count >= 15:
                    break
            st.success(f"Marked {count} early stops as Delivered to simulate in-progress routes.")
            st.rerun()

    left_col, right_col = st.columns([1.05, 1.95], gap="large")

    with left_col:
        with st.container(border=True):
            st.markdown("#### New Urgent Delivery Order")
            preset = st.selectbox(
                "Quick Kurnool Urgent Preset",
                [
                    "Custom Entry",
                    "Kurnool Government Hospital (Medical Emergency)",
                    "Nandyal Checkpost Cold-Chain Clinic",
                    "Kallur Industrial Park Priority Spare",
                ],
            )
            presets = {
                "Custom Entry": ("Emergency Pharmacy Express", "Rajvihar Circle, Kurnool, AP", 15.8292, 78.0365, 8.0, "11:00", "13:30"),
                "Kurnool Government Hospital (Medical Emergency)": ("Kurnool Govt General Hospital", "Budhawarpet Hospital Rd, Kurnool, AP", 15.8322, 78.0428, 12.0, "10:30", "13:00"),
                "Nandyal Checkpost Cold-Chain Clinic": ("Nandyal Road Diagnostics", "NH-40 Nandyal Checkpost, Kurnool, AP", 15.8065, 78.0598, 6.5, "11:30", "14:00"),
                "Kallur Industrial Park Priority Spare": ("Kallur Precision Engineering", "Kallur Estate Phase 2, Kurnool, AP", 15.8408, 78.0168, 18.0, "12:00", "15:00"),
            }
            p_name, p_addr, p_lat, p_lon, p_dem, p_e, p_l = presets[preset]

            with st.form("urgent_order_form"):
                u_id = st.text_input("Urgent Order ID", value=order_mgr.next_order_id("ORD-URG"))
                u_name = st.text_input("Customer Name", value=p_name)
                u_addr = st.text_input("Delivery Address", value=p_addr)
                uc1, uc2 = st.columns(2)
                with uc1:
                    u_lat = st.number_input("Latitude", value=p_lat, format="%.6f")
                    u_dem = st.number_input("Demand (kg)", min_value=0.5, value=p_dem, step=0.5)
                    u_early = st.text_input("Earliest (HH:MM)", value=p_e)
                with uc2:
                    u_lon = st.number_input("Longitude", value=p_lon, format="%.6f")
                    u_srv = st.number_input("Service (min)", min_value=1, max_value=60, value=5)
                    u_late = st.text_input("Latest (HH:MM)", value=p_l)
                u_phone = st.text_input("Customer Contact", value="+91-94401-99887")

                submit_urgent = st.form_submit_button("Insert Urgent Order & Recalculate Routes", type="primary", use_container_width=True)

            if submit_urgent:
                try:
                    with st.spinner("Validating urgent order and recalculating affected Kurnool routes..."):
                        comparison = handle_urgent_order_reoptimisation(
                            db=db,
                            new_order_payload={
                                "order_id": u_id,
                                "customer_name": u_name,
                                "customer_address": u_addr,
                                "customer_phone": u_phone,
                                "latitude": u_lat,
                                "longitude": u_lon,
                                "demand": u_dem,
                                "earliest_time": u_early,
                                "latest_time": u_late,
                                "service_duration_min": u_srv,
                                "is_demo": 0,
                            },
                            base_run=latest_run,
                            graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
                        )
                        st.session_state["last_urgent_comparison"] = comparison
                    st.success(
                        f"Urgent order {u_id} assigned to {comparison['assigned_vehicle_id']} "
                        f"(ETA {comparison['urgent_stop_eta']})."
                    )
                    st.rerun()
                except ValueError as exc:
                    st.error(f"Validation / Re-optimisation Error: {exc}")

    comp = st.session_state.get("last_urgent_comparison")
    with right_col:
        if comp:
            st.markdown("#### Before vs After Re-Optimisation Impact")
            k1, k2, k3, k4 = st.columns(4)
            with k1:
                render_kpi_card("Previous Distance", f"{comp['previous_distance_km']:.2f} km", comp["previous_run_id"] or "")
            with k2:
                render_kpi_card("Updated Distance", f"{comp['new_distance_km']:.2f} km", comp["new_run_id"], variant="accent")
            with k3:
                delta_val = comp["additional_distance_km"]
                render_kpi_card(
                    "Additional Distance",
                    f"{delta_val:+.2f} km",
                    f"{comp['preserved_completed_count']} completed stops locked",
                    variant="warning" if delta_val > 0 else "success",
                )
            with k4:
                render_kpi_card(
                    "Assigned Vehicle",
                    str(comp["assigned_vehicle_id"] or "Unassigned"),
                    f"Urgent ETA: {comp['urgent_stop_eta'] or 'N/A'}",
                    variant="success",
                )

            st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
            new_bundle = comp["new_bundle"]
            fmap = build_routes_folium_map(
                depot=new_bundle["depot"],
                routes=new_bundle["routes"],
                selected_vehicle_id=comp["assigned_vehicle_id"] or "All",
                return_to_depot=bool(new_bundle.get("return_to_depot", True)),
                graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
                highlighted_order_id=comp["urgent_order"]["order_id"],
            )
            st_folium(fmap, height=400, use_container_width=True, returned_objects=[])

            st.markdown("#### Affected Vehicles & Changed Stop Sequences")
            if comp["sequence_changes"]:
                st.dataframe(pd.DataFrame(comp["sequence_changes"]), use_container_width=True, hide_index=True)
            else:
                st.info("No route sequence changes detected.")
        else:
            st.markdown("#### Current Active Route Plan Map")
            fmap = build_routes_folium_map(
                depot=latest_run["depot"],
                routes=latest_run["routes"],
                return_to_depot=bool(latest_run.get("return_to_depot", True)),
                graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
            )
            st_folium(fmap, height=440, use_container_width=True, returned_objects=[])

    events = db.fetch_all("SELECT * FROM urgent_events ORDER BY id DESC LIMIT 10")
    if events:
        st.subheader("Urgent Re-Optimisation History")
        ev_df = pd.DataFrame(events)[
            ["created_at", "order_id", "previous_run_id", "new_run_id", "affected_vehicles", "prev_distance_km", "new_distance_km", "delta_distance_km"]
        ]
        st.dataframe(ev_df, use_container_width=True, hide_index=True)

