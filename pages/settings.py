"""Simplified Admin Settings & Advanced Road-Network Cache Management page."""

from __future__ import annotations

import streamlit as st

from database.db import DatabaseManager
from src.config import KURNOOL_BOUNDS, ROAD_NETWORK_DIR
from src.data_loader import reset_demo_dataset
from src.road_network import download_and_cache_road_network, get_road_network
from src.ui_components import render_page_header
from src.warehouse_manager import WarehouseManager


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Settings",
        "Operational Preferences & System Settings",
        "Configure default road speeds, routing rules, and view cached road-network status.",
    )

    cfg = db.get_config()
    wh_mgr = WarehouseManager(db)
    default_wh = wh_mgr.get_default_warehouse()
    graph_file = cfg.get("osm_cache_filename", "kurnool_drive.graphml")
    _, meta = get_road_network(filename=graph_file, download_if_missing=False)

    col_left, col_right = st.columns(2, gap="large")

    with col_left:
        with st.container(border=True):
            st.markdown("#### General Routing Preferences")
            with st.form("settings_form"):
                speed_val = st.number_input(
                    "Default City Driving Speed (km/h)",
                    min_value=10.0,
                    max_value=60.0,
                    value=float(cfg.get("default_speed_kmh", 28.0)),
                    step=1.0,
                    help="Used to estimate road travel times and delivery ETAs.",
                )
                ret_depot = st.checkbox(
                    "Require Vehicles to Return to Starting Warehouse",
                    value=cfg.get("return_to_depot", "true").lower() == "true",
                )
                limit_val = st.number_input(
                    "Default Route Calculation Limit (seconds)",
                    min_value=2,
                    max_value=60,
                    value=int(cfg.get("solver_time_limit_sec", 15)),
                    step=1,
                )
                allow_drop = st.checkbox(
                    "Allow Skipping Unreachable or Over-Capacity Orders",
                    value=cfg.get("allow_order_dropping", "true").lower() == "true",
                )

                if st.form_submit_button("Save Preferences", type="primary"):
                    db.set_config("default_speed_kmh", str(speed_val))
                    db.set_config("solver_time_limit_sec", str(int(limit_val)))
                    db.set_config("return_to_depot", "true" if ret_depot else "false")
                    db.set_config("allow_order_dropping", "true" if allow_drop else "false")
                    st.success("Preferences saved.")

    with col_right:
        with st.container(border=True):
            st.markdown("#### Default Starting Warehouse")
            if default_wh:
                st.markdown(f"**{default_wh['name']}** (`{default_wh['id']}`)")
                st.caption(
                    f"{default_wh['address']} · Coordinates: {default_wh['latitude']:.4f}, {default_wh['longitude']:.4f}"
                )
            if st.button("Manage All Warehouses", type="secondary", use_container_width=True):
                st.session_state["active_page"] = "Fleet Management"
                st.rerun()

        with st.container(border=True):
            st.markdown("#### Kurnool Road Map Status")
            if meta["available"]:
                st.success(
                    f"Offline Road Network Ready ({meta['nodes']:,} intersections, {meta['edges']:,} road segments)"
                )
            else:
                st.warning("Road map cache not found locally. Using straight-line distance fallback.")

    with st.expander("Advanced Technical Settings & Demo Data Reset", expanded=False):
        adv1, adv2 = st.columns(2, gap="large")
        with adv1:
            st.markdown("**OpenStreetMap Graph & Distance Matrix Cache**")
            radius_m = st.slider("OSMnx Download Radius around Kurnool (meters)", 5000, 15000, 8000, step=1000)
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Download / Refresh OSM Graph", type="primary", use_container_width=True):
                    try:
                        with st.spinner("Downloading Kurnool drive network from OpenStreetMap..."):
                            g = download_and_cache_road_network(
                                center_lat=KURNOOL_BOUNDS["center_lat"],
                                center_lon=KURNOOL_BOUNDS["center_lon"],
                                radius_m=radius_m,
                                filename=graph_file,
                            )
                        st.success(f"Cached {g.number_of_nodes():,} nodes and {g.number_of_edges():,} edges.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"OSM download failed: {exc}")
            with b2:
                if st.button("Clear Distance Matrix Cache", type="secondary", use_container_width=True):
                    removed = 0
                    for f in ROAD_NETWORK_DIR.glob("matrix_*.json"):
                        f.unlink(missing_ok=True)
                        removed += 1
                    st.info(f"Cleared {removed} cached distance matrix file(s).")

        with adv2:
            st.markdown("**Demonstration Dataset Reset**")
            st.caption(
                "Restore the initial 100 Kurnool demo orders and 8 fleet vehicles (clears prior run history)."
            )
            if st.button("Reset Demo Dataset (100 Orders + 8 Vehicles)", type="secondary", use_container_width=True):
                res = reset_demo_dataset(db, order_count=100)
                st.session_state.pop("active_opt_bundle", None)
                st.session_state.pop("last_urgent_comparison", None)
                st.success(f"Restored {res['orders_seeded']} orders and {res['vehicles_seeded']} vehicles.")
                st.rerun()
            st.caption(
                "Storage notice: Edits are saved to local SQLite (`database/routeopt.db`). "
                "Data persists with Docker volumes locally, but on Streamlit Community Cloud ephemeral storage "
                "resets to the seeded demo dataset when the app restarts or redeploys."
            )
