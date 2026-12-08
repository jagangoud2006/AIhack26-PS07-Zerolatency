"""Interactive Route Optimisation workspace with OSM road maps & OR-Tools vs Baseline comparison."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.report_generator import generate_manifest_csv_bytes, generate_manifest_pdf_bytes
from src.route_manager import RouteManager, build_routes_folium_map
from src.ui_components import render_kpi_card, render_page_header


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Route Optimisation",
        "CVRPTW Road-Network Route Planner",
        "Optimise multi-vehicle delivery routes on the cached Kurnool OpenStreetMap road graph using Google OR-Tools.",
    )

    order_mgr = OrderManager(db)
    fleet_mgr = FleetManager(db)
    route_mgr = RouteManager(db)
    cfg = db.get_config()

    warehouses = route_mgr.list_warehouses()
    all_orders = order_mgr.list_orders()
    all_vehicles = fleet_mgr.list_vehicles(enabled_only=True)

    left_col, main_col = st.columns([1.05, 2.35], gap="large")

    with left_col:
        with st.container(border=True):
            st.markdown("#### Optimisation Controls")

            wh_map = {f"{w['id']} — {w['name']}": w for w in warehouses}
            wh_choice = st.selectbox("Starting Warehouse", list(wh_map.keys()))
            selected_depot = wh_map[wh_choice]

            order_scope = st.selectbox(
                "Order Selection Scope",
                [
                    "All Active Orders (Pending + Assigned)",
                    "Pending Orders Only",
                    "All Orders in Database",
                    "Benchmark Subset: 10 Stops",
                    "Benchmark Subset: 20 Stops",
                    "Benchmark Subset: 50 Stops",
                    "Benchmark Subset: 100 Stops",
                ],
            )

            if order_scope == "Pending Orders Only":
                candidate_orders = [o for o in all_orders if o["status"] == "Pending"]
            elif order_scope == "All Active Orders (Pending + Assigned)":
                candidate_orders = [o for o in all_orders if o["status"] in ("Pending", "Assigned", "In Transit")]
            elif order_scope.startswith("Benchmark Subset:"):
                n_stops = int(order_scope.split(":")[1].strip().split(" ")[0])
                candidate_orders = all_orders[:n_stops]
            else:
                candidate_orders = all_orders

            v_ids = [v["vehicle_id"] for v in all_vehicles]
            selected_vids = st.multiselect(
                "Active Vehicles",
                options=v_ids,
                default=v_ids,
            )
            selected_vehicles = [v for v in all_vehicles if v["vehicle_id"] in selected_vids]

            cap_scale_pct = st.slider("Vehicle Capacity Scale (%)", min_value=50, max_value=150, value=100, step=5)
            scaled_vehicles = []
            for v in selected_vehicles:
                vc = dict(v)
                vc["max_capacity"] = round(float(v["max_capacity"]) * (cap_scale_pct / 100.0), 1)
                scaled_vehicles.append(vc)

            speed_kmh = st.number_input(
                "Avg Road Speed (km/h)",
                min_value=10.0,
                max_value=60.0,
                value=float(cfg.get("default_speed_kmh", 28.0)),
                step=2.0,
            )
            solver_limit = st.slider(
                "OR-Tools Solver Time Limit (s)",
                min_value=2,
                max_value=60,
                value=int(cfg.get("solver_time_limit_sec", 15)),
            )
            return_to_depot = st.checkbox(
                "Return Vehicles to Depot",
                value=cfg.get("return_to_depot", "true").lower() == "true",
            )
            allow_drop = st.checkbox(
                "Allow Dropping Infeasible Stops",
                value=cfg.get("allow_order_dropping", "true").lower() == "true",
            )

            total_demand = sum(float(o["demand"]) for o in candidate_orders)
            total_cap = sum(float(v["max_capacity"]) for v in scaled_vehicles)
            st.caption(
                f"Orders: **{len(candidate_orders)}** ({total_demand:.1f} kg) | "
                f"Fleet Cap: **{total_cap:.0f} kg** ({len(scaled_vehicles)} vehicles)"
            )

            btn_opt = st.button("Optimise Routes", type="primary", use_container_width=True)
            b_reset, b_cmp = st.columns(2)
            with b_reset:
                btn_reset = st.button("Reset View", type="secondary", use_container_width=True)
            with b_cmp:
                btn_compare = st.button("Compare Results", type="secondary", use_container_width=True)

    if btn_reset:
        st.session_state.pop("active_opt_bundle", None)
        st.rerun()

    if btn_opt:
        if not candidate_orders:
            st.error("No orders available in the selected scope. Add orders or change the scope filter.")
        elif not scaled_vehicles:
            st.error("Select at least one enabled vehicle before running optimisation.")
        else:
            with st.spinner("Computing road-network matrix and solving CVRPTW with Google OR-Tools..."):
                bundle = route_mgr.run_optimisation(
                    orders=candidate_orders,
                    vehicles=scaled_vehicles,
                    depot=selected_depot,
                    speed_kmh=speed_kmh,
                    time_limit_sec=solver_limit,
                    return_to_depot=return_to_depot,
                    allow_order_dropping=allow_drop,
                    graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
                    persist=True,
                    notes=f"Scope: {order_scope}",
                )
                st.session_state["active_opt_bundle"] = bundle
            st.success(
                f"Optimisation finished ({bundle['solver_status']}) in {bundle['solver_exec_sec']:.2f}s "
                f"— {bundle['distance_saved_pct']:.1f}% distance saved vs baseline."
            )

    bundle = st.session_state.get("active_opt_bundle") or route_mgr.get_latest_run()

    with main_col:
        if not bundle:
            st.info("Configure depot, orders, and vehicles on the left, then click **Optimise Routes**.")
            return

        if bundle["distance_mode"] == "haversine_fallback":
            st.warning(
                "Cached OpenStreetMap road network was unavailable; distances shown use Haversine fallback estimates."
            )
        for w in bundle.get("constraint_warnings", []):
            st.warning(w)

        # KPI Strip
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            render_kpi_card(
                "Optimised Distance",
                f"{bundle['optimised_distance_km']:.2f} km",
                f"Baseline: {bundle['baseline_distance_km']:.2f} km",
                variant="success",
            )
        with k2:
            render_kpi_card(
                "Distance Saved",
                f"{bundle['distance_saved_pct']:.1f}%",
                f"-{bundle['distance_saved_km']:.2f} km vs Nearest-Neighbour",
                variant="accent",
            )
        with k3:
            render_kpi_card(
                "Vehicles & Stops",
                f"{bundle['vehicles_used']} veh • {bundle['assigned_orders']} stops",
                f"On-Time: {bundle['optimised_on_time_pct']:.1f}%",
            )
        with k4:
            render_kpi_card(
                "Solver & Timing",
                f"{bundle['solver_exec_sec']:.2f} s",
                f"{bundle['solver_status']}",
            )

        st.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)

        # Map controls & export
        m_ctrl1, m_ctrl2, m_ctrl3 = st.columns([2.0, 1.0, 1.0])
        routes = bundle.get("routes", [])
        with m_ctrl1:
            veh_filter = st.selectbox(
                "Highlight Vehicle Route",
                ["All"] + [r["vehicle_id"] for r in routes],
            )
        with m_ctrl2:
            all_stops_rows = []
            for r in routes:
                for s in r["stops"]:
                    all_stops_rows.append({"vehicle_id": r["vehicle_id"], "driver": r["driver_name"], **s})
            export_bytes = pd.DataFrame(all_stops_rows).to_csv(index=False).encode("utf-8")
            st.download_button(
                "Export Routes CSV",
                data=export_bytes,
                file_name=f"routes_{bundle['run_id']}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with m_ctrl3:
            st.caption(f"Road Mode: `{bundle['distance_mode']}`\nMatrix: {bundle['matrix_build_sec']:.2f}s")

        unassigned_lookup = [o for o in all_orders if o["order_id"] in set(bundle.get("unassigned_orders", []))]
        fmap = build_routes_folium_map(
            depot=bundle["depot"],
            routes=routes,
            unassigned_orders=unassigned_lookup,
            selected_vehicle_id=veh_filter,
            return_to_depot=bool(bundle.get("return_to_depot", True)),
            graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
        )
        st_folium(fmap, height=490, use_container_width=True, returned_objects=[])

    # Detailed Breakdown Tabs below map
    if bundle:
        t_seq, t_comp, t_manifest = st.tabs(
            ["Vehicle Route & Stop Sequence", "OR-Tools vs Baseline Comparison", "Driver Manifests (PDF / CSV)"]
        )

        with t_seq:
            if not routes:
                st.warning("No feasible routes were generated.")
            else:
                v_summary = [
                    {
                        "Vehicle ID": r["vehicle_id"],
                        "Driver": r["driver_name"],
                        "Stops": r["stop_count"],
                        "Load (kg)": f"{r['total_load']:.1f} / {r['max_capacity']:.0f}",
                        "Util %": f"{r['capacity_utilisation_pct']:.1f}%",
                        "Distance (km)": r["total_distance_km"],
                        "Travel Time (min)": r["total_travel_time_min"],
                        "Est. Finish": r["estimated_finish_time"],
                        "On-Time Stops": f"{r['on_time_count']}/{r['stop_count']}",
                    }
                    for r in routes
                ]
                st.dataframe(pd.DataFrame(v_summary), use_container_width=True, hide_index=True)

                chosen_v = st.selectbox(
                    "Inspect Stop Sequence for Vehicle",
                    [r["vehicle_id"] for r in routes],
                    key="seq_vehicle_select",
                )
                target_route = next(r for r in routes if r["vehicle_id"] == chosen_v)
                stop_df = pd.DataFrame(target_route["stops"])[
                    [
                        "stop_sequence",
                        "order_id",
                        "customer_name",
                        "customer_address",
                        "demand",
                        "earliest_time",
                        "latest_time",
                        "arrival_time",
                        "departure_time",
                        "leg_distance_km",
                        "cumulative_distance_km",
                        "priority",
                        "on_time",
                    ]
                ]
                st.dataframe(stop_df, use_container_width=True, hide_index=True)

        with t_comp:
            base = bundle.get("baseline") or {}
            comp_df = pd.DataFrame(
                [
                    {
                        "Metric": "Total Route Distance (km)",
                        "Nearest-Neighbour Baseline": f"{bundle['baseline_distance_km']:.2f} km",
                        "OR-Tools CVRPTW": f"{bundle['optimised_distance_km']:.2f} km",
                        "Delta / Improvement": f"-{bundle['distance_saved_km']:.2f} km ({bundle['distance_saved_pct']:.1f}%)",
                    },
                    {
                        "Metric": "Vehicles Dispatched",
                        "Nearest-Neighbour Baseline": str(base.get("vehicles_used", "-")),
                        "OR-Tools CVRPTW": str(bundle["vehicles_used"]),
                        "Delta / Improvement": "Fleet balanced",
                    },
                    {
                        "Metric": "Assigned Orders",
                        "Nearest-Neighbour Baseline": str(base.get("assigned_orders", "-")),
                        "OR-Tools CVRPTW": str(bundle["assigned_orders"]),
                        "Delta / Improvement": f"Unassigned: {bundle['unassigned_count']}",
                    },
                    {
                        "Metric": "On-Time Delivery Rate (%)",
                        "Nearest-Neighbour Baseline": f"{bundle['baseline_on_time_pct']:.1f}%",
                        "OR-Tools CVRPTW": f"{bundle['optimised_on_time_pct']:.1f}%",
                        "Delta / Improvement": f"{bundle['optimised_on_time_pct'] - bundle['baseline_on_time_pct']:+.1f}%",
                    },
                    {
                        "Metric": "Execution Time (s)",
                        "Nearest-Neighbour Baseline": f"{bundle['baseline_exec_sec']:.4f}s",
                        "OR-Tools CVRPTW": f"{bundle['solver_exec_sec']:.2f}s",
                        "Delta / Improvement": bundle["solver_status"],
                    },
                ]
            )
            st.dataframe(comp_df, use_container_width=True, hide_index=True)
            if bundle["distance_saved_pct"] < 15.0:
                st.info(
                    "Measured savings are below the 15% benchmark for this subset (e.g., few stops or tight single-vehicle windows). "
                    "Try increasing solver time or running with 50–100 distributed Kurnool stops."
                )

        with t_manifest:
            st.caption("Download individual ReportLab PDF or Pandas CSV driver manifests for each dispatched vehicle.")
            for r in routes:
                mc1, mc2, mc3 = st.columns([2.4, 1.0, 1.0])
                with mc1:
                    st.markdown(
                        f"**{r['vehicle_id']}** ({r['registration_number']}) — {r['driver_name']} · "
                        f"{r['stop_count']} stops · {r['total_distance_km']:.2f} km"
                    )
                with mc2:
                    pdf_bytes = generate_manifest_pdf_bytes(
                        r, depot_name=bundle["depot"]["name"], run_id=bundle["run_id"]
                    )
                    st.download_button(
                        "Download PDF",
                        data=pdf_bytes,
                        file_name=f"manifest_{r['vehicle_id']}_{bundle['run_id']}.pdf",
                        mime="application/pdf",
                        key=f"pdf_{r['vehicle_id']}",
                        use_container_width=True,
                    )
                with mc3:
                    csv_bytes = generate_manifest_csv_bytes(r, depot_name=bundle["depot"]["name"])
                    st.download_button(
                        "Download CSV",
                        data=csv_bytes,
                        file_name=f"manifest_{r['vehicle_id']}_{bundle['run_id']}.csv",
                        mime="text/csv",
                        key=f"csv_{r['vehicle_id']}",
                        use_container_width=True,
                    )

