"""Settings & Road Network Cache Management page."""

from __future__ import annotations

import streamlit as st

from database.db import DatabaseManager
from src.config import KURNOOL_BOUNDS, ROAD_NETWORK_DIR
from src.data_loader import reset_demo_dataset
from src.road_network import download_and_cache_road_network, get_road_network
from src.ui_components import render_page_header


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Settings",
        "System Configuration & Road-Network Cache",
        "Manage OpenStreetMap Kurnool graph caching, solver defaults, depot coordinates, and demonstration data.",
    )

    cfg = db.get_config()
    graph_file = cfg.get("osm_cache_filename", "kurnool_drive.graphml")
    _, meta = get_road_network(filename=graph_file, download_if_missing=False)

    col_left, col_right = st.columns(2, gap="large")

    with col_left:
        with st.container(border=True):
            st.markdown("#### Routing & Solver Defaults")
            with st.form("settings_form"):
                speed_val = st.number_input(
                    "Default Urban Speed (km/h)",
                    min_value=10.0,
                    max_value=60.0,
                    value=float(cfg.get("default_speed_kmh", 28.0)),
                    step=1.0,
                )
                limit_val = st.number_input(
                    "Default OR-Tools Solver Time Limit (seconds)",
                    min_value=2,
                    max_value=60,
                    value=int(cfg.get("solver_time_limit_sec", 15)),
                    step=1,
                )
                ret_depot = st.checkbox(
                    "Require Return to Depot",
                    value=cfg.get("return_to_depot", "true").lower() == "true",
                )
                allow_drop = st.checkbox(
                    "Allow Disjunctions for Infeasible Orders",
                    value=cfg.get("allow_order_dropping", "true").lower() == "true",
                )

                if st.form_submit_button("Save Configuration", type="primary"):
                    db.set_config("default_speed_kmh", str(speed_val))
                    db.set_config("solver_time_limit_sec", str(int(limit_val)))
                    db.set_config("return_to_depot", "true" if ret_depot else "false")
                    db.set_config("allow_order_dropping", "true" if allow_drop else "false")
                    st.success("Configuration saved to SQLite.")

        with st.container(border=True):
            st.markdown("#### Primary Warehouse / Depot")
            depot = db.fetch_one("SELECT * FROM warehouses WHERE is_default = 1 LIMIT 1")
            if depot:
                with st.form("depot_form"):
                    d_name = st.text_input("Depot Name", value=depot["name"])
                    d_addr = st.text_input("Depot Address", value=depot["address"])
                    dc1, dc2 = st.columns(2)
                    with dc1:
                        d_lat = st.number_input("Latitude", value=float(depot["latitude"]), format="%.6f")
                    with dc2:
                        d_lon = st.number_input("Longitude", value=float(depot["longitude"]), format="%.6f")
                    if st.form_submit_button("Update Depot Location", type="secondary"):
                        db.execute(
                            "UPDATE warehouses SET name = ?, address = ?, latitude = ?, longitude = ? WHERE id = ?",
                            (d_name, d_addr, d_lat, d_lon, depot["id"]),
                        )
                        st.success("Depot details updated.")

    with col_right:
        with st.container(border=True):
            st.markdown("#### OpenStreetMap Kurnool Road Network Cache")
            if meta["available"]:
                st.success(
                    f"Road Graph Cached Locally ({meta['nodes']:,} nodes, {meta['edges']:,} edges, {meta['cache_size_mb']} MB)"
                )
                st.caption(f"Path: `{meta['cache_path']}`")
            else:
                st.warning("Road network cache not found locally. Optimisation will use Haversine fallback until downloaded.")

            radius_m = st.slider("OSMnx Download Radius around Kurnool (meters)", 5000, 15000, 8000, step=1000)
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Download / Refresh OSM Graph", type="primary", use_container_width=True):
                    try:
                        with st.spinner("Downloading Kurnool drive network from OpenStreetMap Overpass API..."):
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

        with st.container(border=True):
            st.markdown("#### Demonstration Dataset Management")
            st.caption(
                "Reset SQLite orders and vehicles back to the deterministic 100-stop Kurnool demonstration dataset (clears previous run history)."
            )
            if st.button("Reset Demo Dataset (100 Orders + 8 Vehicles)", type="secondary", use_container_width=True):
                res = reset_demo_dataset(db, order_count=100)
                st.session_state.pop("active_opt_bundle", None)
                st.session_state.pop("last_urgent_comparison", None)
                st.success(f"Restored {res['orders_seeded']} Kurnool demo orders and {res['vehicles_seeded']} vehicles.")
                st.rerun()

