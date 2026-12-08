"""Urgent Order dynamic re-optimisation with 12h pickers, preserved forms, and Map Legends."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.config import PALETTE
from src.order_manager import OrderManager, validate_order_fields
from src.route_manager import RouteManager, build_routes_folium_map_with_meta
from src.time_utils import format_time_12h, split_24h_to_12h_parts
from src.ui_components import (
    render_12h_time_input,
    render_field_error,
    render_kpi_card,
    render_map_legend,
    render_page_header,
    render_simulation_banner,
)
from src.urgent_orders import handle_urgent_order_reoptimisation

URGENT_PRESETS = {
    "Custom Entry": ("Emergency Pharmacy Express", "Rajvihar Circle, Kurnool, AP", 15.8292, 78.0365, 8.0, "11:00", "13:30"),
    "Kurnool Government Hospital (Medical Emergency)": ("Kurnool Govt General Hospital", "Budhawarpet Hospital Rd, Kurnool, AP", 15.8322, 78.0428, 12.0, "10:30", "13:00"),
    "Nandyal Checkpost Cold-Chain Clinic": ("Nandyal Road Diagnostics", "NH-40 Nandyal Checkpost, Kurnool, AP", 15.8065, 78.0598, 6.5, "11:30", "14:00"),
    "Kallur Industrial Park Priority Spare": ("Kallur Precision Engineering", "Kallur Estate Phase 2, Kurnool, AP", 15.8408, 78.0168, 18.0, "12:00", "15:00"),
}


def _apply_urgent_preset(order_mgr: OrderManager, preset_name: str, force_new_id: bool = False) -> None:
    p_name, p_addr, p_lat, p_lon, p_dem, p_e, p_l = URGENT_PRESETS[preset_name]
    if force_new_id or "urg_id" not in st.session_state:
        st.session_state["urg_id"] = order_mgr.next_order_id("ORD-URG")
    st.session_state["urg_name"] = p_name
    st.session_state["urg_addr"] = p_addr
    st.session_state["urg_lat"] = p_lat
    st.session_state["urg_lon"] = p_lon
    st.session_state["urg_dem"] = p_dem
    st.session_state["urg_srv"] = 5
    st.session_state["urg_phone"] = "+91-94401-99887"
    st.session_state["urg_errors"] = {}
    for prefix, t24 in [("urg_early", p_e), ("urg_late", p_l)]:
        h12, m, ap = split_24h_to_12h_parts(t24)
        st.session_state[f"{prefix}_h12"] = h12
        st.session_state[f"{prefix}_min"] = m
        st.session_state[f"{prefix}_ampm"] = ap


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Urgent Orders",
        "Dynamic Urgent Order Re-Optimisation",
        "Insert a last-minute urgent delivery into an active route plan without reassigning completed stops.",
    )
    render_simulation_banner(
        "SIMULATED IN-PROGRESS SCENARIO — Vehicles follow simulated schedules from the latest run. Already-delivered and committed stops remain locked."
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

    sim_col1, sim_col2 = st.columns([2.4, 1.2])
    with sim_col1:
        st.info(
            f"Active Plan: **{latest_run['run_id']}** · Depot: **{latest_run['depot']['name']}** · "
            f"**{delivered_cnt}** of **{len(assignments)}** assigned stops are currently marked `Delivered`."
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

    if st.session_state.pop("urg_pending_reset", False):
        _apply_urgent_preset(order_mgr, st.session_state.get("urg_loaded_preset", "Custom Entry"), force_new_id=True)
    if "urg_loaded_preset" not in st.session_state:
        st.session_state["urg_loaded_preset"] = "Custom Entry"
        _apply_urgent_preset(order_mgr, "Custom Entry", force_new_id=True)

    left_col, right_col = st.columns([1.08, 1.92], gap="large")

    with left_col:
        with st.container(border=True):
            st.markdown("#### New Urgent Delivery Order")
            preset = st.selectbox("Quick Kurnool Urgent Preset", list(URGENT_PRESETS.keys()))
            if preset != st.session_state.get("urg_loaded_preset"):
                st.session_state["urg_loaded_preset"] = preset
                _apply_urgent_preset(order_mgr, preset, force_new_id=False)

            u_errs: dict[str, str] = st.session_state.get("urg_errors", {})
            if u_errs:
                st.error("Fix the highlighted field(s). Your valid inputs were preserved.")

            u_id = st.text_input("Urgent Order ID", key="urg_id")
            render_field_error(u_errs, "order_id")
            u_name = st.text_input("Customer Name", key="urg_name")
            render_field_error(u_errs, "customer_name")
            u_addr = st.text_input("Delivery Address", key="urg_addr")
            render_field_error(u_errs, "customer_address")

            uc1, uc2 = st.columns(2)
            with uc1:
                u_lat = st.number_input("Latitude", format="%.6f", key="urg_lat")
                render_field_error(u_errs, "latitude")
                u_dem = st.number_input("Demand (kg)", step=0.5, key="urg_dem")
                render_field_error(u_errs, "demand")
            with uc2:
                u_lon = st.number_input("Longitude", format="%.6f", key="urg_lon")
                render_field_error(u_errs, "longitude")
                u_srv = st.number_input("Service (min)", step=1, key="urg_srv")
                render_field_error(u_errs, "service_duration_min")

            u_early_24h = render_12h_time_input("Earliest Delivery Time", "11:00", "urg_early")
            render_field_error(u_errs, "earliest_time")
            u_late_24h = render_12h_time_input("Latest Delivery Time", "13:30", "urg_late")
            render_field_error(u_errs, "latest_time")
            u_phone = st.text_input("Customer Contact", key="urg_phone")

            ub1, ub2 = st.columns([1.4, 0.8])
            with ub1:
                submit_urgent = st.button("Insert Urgent Order & Recalculate", type="primary", use_container_width=True)
            with ub2:
                reset_urgent = st.button("Reset Form", type="secondary", use_container_width=True, key="reset_urgent_btn")

            if reset_urgent:
                st.session_state["urg_pending_reset"] = True
                st.rerun()

            if submit_urgent:
                payload = {
                    "order_id": u_id,
                    "customer_name": u_name,
                    "customer_address": u_addr,
                    "customer_phone": u_phone,
                    "latitude": u_lat,
                    "longitude": u_lon,
                    "demand": u_dem,
                    "earliest_time": u_early_24h,
                    "latest_time": u_late_24h,
                    "service_duration_min": u_srv,
                    "priority": "Urgent",
                    "status": "Pending",
                    "is_demo": 0,
                }
                ok, f_errs, _ = validate_order_fields(payload)
                if ok and order_mgr.get_order(u_id.strip()) is not None:
                    ok = False
                    f_errs["order_id"] = f"Order ID '{u_id.strip()}' already exists."

                if not ok:
                    st.session_state["urg_errors"] = f_errs
                    st.rerun()
                else:
                    try:
                        with st.spinner("Evaluating vehicle states and recalculating affected Kurnool routes..."):
                            comparison = handle_urgent_order_reoptimisation(
                                db=db,
                                new_order_payload=payload,
                                base_run=latest_run,
                                graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
                            )
                        st.session_state["last_urgent_comparison"] = comparison
                        if comparison.get("assigned", True):
                            st.session_state["urg_errors"] = {}
                            st.session_state["urg_pending_reset"] = True
                            st.session_state["urg_last_success"] = (
                                f"Urgent order {u_id} assigned to {comparison['assigned_vehicle_id']} "
                                f"(ETA {format_time_12h(str(comparison['urgent_stop_eta']))})."
                            )
                            st.rerun()
                        else:
                            st.error(
                                comparison.get(
                                    "reason",
                                    "Urgent order could not be feasibly assigned; your entries are preserved so you can adjust them.",
                                )
                            )
                    except ValueError as exc:
                        st.error(f"Re-optimisation error: {exc}")

            if st.session_state.get("urg_last_success"):
                st.success(st.session_state.pop("urg_last_success"))

    comp = st.session_state.get("last_urgent_comparison")
    with right_col:
        if comp and not comp.get("assigned", True):
            st.error(comp.get("reason", "Urgent order infeasible; database unchanged."))
        elif comp:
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
                eta_12h = format_time_12h(str(comp["urgent_stop_eta"])) if comp.get("urgent_stop_eta") else "N/A"
                render_kpi_card(
                    "Assigned Vehicle",
                    str(comp["assigned_vehicle_id"] or "Unassigned"),
                    f"Urgent ETA: {eta_12h}",
                    variant="success",
                )

            st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
            new_bundle = comp["new_bundle"]
            fmap, map_meta = build_routes_folium_map_with_meta(
                depot=new_bundle["depot"],
                routes=new_bundle["routes"],
                selected_vehicle_id=comp["assigned_vehicle_id"] or "All",
                return_to_depot=bool(new_bundle.get("return_to_depot", True)),
                graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
                highlighted_order_id=comp["urgent_order"]["order_id"],
            )
            st_folium(fmap, height=390, use_container_width=True, returned_objects=[])
            legend_items = [
                {"color": "#0038A8", "shape": "circle", "label": f"Warehouse ({new_bundle['depot']['name']})"},
                {"color": PALETTE["accent_secondary"], "shape": "circle", "label": f"New Urgent Stop ({comp['urgent_order']['order_id']})"},
                {"color": PALETTE["danger"], "shape": "ring", "label": "Urgent Priority Stop"},
            ]
            if map_meta["fallback_segments_count"] > 0:
                legend_items.append({"color": PALETTE["danger"], "shape": "dashed", "label": "Fallback Line"})
            render_map_legend(
                items=legend_items,
                routes=new_bundle["routes"],
                selected_vehicle_id=comp["assigned_vehicle_id"] or "All",
                title="Updated Route Map Legend",
            )

            st.markdown("#### Affected Vehicles & Changed Sequences")
            if comp["sequence_changes"]:
                st.dataframe(pd.DataFrame(comp["sequence_changes"]), use_container_width=True, hide_index=True)
            else:
                st.info("No route sequence changes detected.")

            with st.expander("Vehicle States Used During Re-Optimisation", expanded=False):
                if comp.get("vehicle_states"):
                    st.dataframe(
                        pd.DataFrame(list(comp["vehicle_states"].values()))[
                            ["vehicle_id", "status", "committed_load", "available_capacity", "current_lat", "current_lon"]
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )
        else:
            st.markdown("#### Current Active Route Plan Map")
            fmap, map_meta = build_routes_folium_map_with_meta(
                depot=latest_run["depot"],
                routes=latest_run["routes"],
                return_to_depot=bool(latest_run.get("return_to_depot", True)),
                graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
            )
            st_folium(fmap, height=430, use_container_width=True, returned_objects=[])
            legend_items = [
                {"color": "#0038A8", "shape": "circle", "label": f"Warehouse ({latest_run['depot']['name']})"},
                {"color": PALETTE["danger"], "shape": "ring", "label": "Urgent Priority Stop"},
            ]
            if map_meta["fallback_segments_count"] > 0:
                legend_items.append({"color": PALETTE["danger"], "shape": "dashed", "label": "Fallback Line"})
            render_map_legend(items=legend_items, routes=latest_run["routes"], title="Active Routes Legend")

    events = db.fetch_all("SELECT * FROM urgent_events ORDER BY id DESC LIMIT 10")
    if events:
        st.subheader("Urgent Re-Optimisation History")
        ev_df = pd.DataFrame(events)[
            ["created_at", "order_id", "previous_run_id", "new_run_id", "affected_vehicles", "prev_distance_km", "new_distance_km", "delta_distance_km"]
        ]
        st.dataframe(ev_df, use_container_width=True, hide_index=True)
