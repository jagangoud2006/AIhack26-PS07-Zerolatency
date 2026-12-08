"""Simplified Step-by-Step Route Optimisation workspace with Warehouse selection and Map Legends."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.config import PALETTE
from src.driver_manager import DriverManager
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.report_generator import generate_manifest_csv_bytes, generate_manifest_pdf_bytes
from src.route_manager import RouteManager, build_routes_folium_map_with_meta
from src.time_utils import format_time_12h
from src.ui_components import render_kpi_card, render_map_legend, render_page_header
from src.warehouse_manager import WarehouseManager


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Route Optimisation",
        "Route Planning & Optimisation",
        "Follow the guided steps below to plan delivery routes from your chosen warehouse.",
    )

    order_mgr = OrderManager(db)
    fleet_mgr = FleetManager(db)
    drv_mgr = DriverManager(db)
    route_mgr = RouteManager(db)
    wh_mgr = WarehouseManager(db)
    cfg = db.get_config()

    warehouses = wh_mgr.list_warehouses()
    all_orders = order_mgr.list_orders()

    left_col, main_col = st.columns([1.08, 2.32], gap="large")

    with left_col:
        with st.container(border=True):
            # Step 1: Select Warehouse
            st.markdown("#### Step 1 · Select Warehouse")
            wh_map = {
                f"{w['name']} ({w['id']}){' ★ Default' if w['is_default'] else ''}": w
                for w in warehouses
            }
            wh_choice = st.selectbox("Starting Warehouse / Depot", list(wh_map.keys()))
            selected_depot = wh_map[wh_choice]
            st.caption(
                f"📍 {selected_depot['address']} "
                f"({selected_depot['latitude']:.4f}, {selected_depot['longitude']:.4f})"
            )
            if st.button("Add or Edit Warehouses", type="secondary", use_container_width=True):
                st.session_state["active_page"] = "Fleet Management"
                st.rerun()

            st.divider()

            # Step 2: Select Delivery Orders
            st.markdown("#### Step 2 · Select Delivery Orders")
            order_scope = st.selectbox(
                "Orders to Include",
                [
                    "All Active Orders (Pending + Assigned)",
                    "Pending Orders Only",
                    "All Orders in Database",
                    "Demo Subset: 10 Stops",
                    "Demo Subset: 20 Stops",
                    "Demo Subset: 50 Stops",
                    "Demo Subset: 100 Stops",
                ],
            )
            if order_scope == "Pending Orders Only":
                candidate_orders = [o for o in all_orders if o["status"] == "Pending"]
            elif order_scope == "All Active Orders (Pending + Assigned)":
                candidate_orders = [o for o in all_orders if o["status"] in ("Pending", "Assigned", "In Transit")]
            elif order_scope.startswith("Demo Subset:"):
                n_stops = int(order_scope.split(":")[1].strip().split(" ")[0])
                candidate_orders = all_orders[:n_stops]
            else:
                candidate_orders = all_orders

            st.divider()

            # Step 3: Select Available Vehicles & Eligible Drivers (live from SQLite)
            st.markdown("#### Step 3 · Available Vehicles & Drivers")
            include_busy_replan = st.checkbox(
                "Include vehicles on active routes (Full Re-Plan)",
                value=True,
                help="Uncheck to plan strictly with currently unassigned idle vehicles and drivers.",
            )
            eligible_vehicles = drv_mgr.get_eligible_vehicles(
                warehouse_id=selected_depot["id"],
                exclude_busy=not include_busy_replan,
            )
            eligible_drivers = drv_mgr.get_eligible_drivers(
                warehouse_id=selected_depot["id"],
                exclude_busy=not include_busy_replan,
            )
            unassigned_drivers_live = drv_mgr.get_eligible_drivers(
                warehouse_id=selected_depot["id"],
                exclude_busy=True,
            )

            if not eligible_vehicles:
                st.warning(
                    f"No eligible active vehicles available at {selected_depot['name']}. "
                    "Add or enable a vehicle in Fleet Management or assign one to this warehouse."
                )
            v_labels = {
                f"{v['vehicle_id']} · {v['registration_number']} · {v['vehicle_type']} ({v['max_capacity']:.0f} kg)": v
                for v in eligible_vehicles
            }
            selected_v_labels = st.multiselect(
                "Eligible Fleet Vehicles",
                options=list(v_labels.keys()),
                default=list(v_labels.keys()),
            )
            selected_vehicles = [v_labels[lbl] for lbl in selected_v_labels]

            active_driver_ids = {d["driver_id"] for d in drv_mgr.list_drivers(active_only=True)}
            seen_sel_drivers: dict[str, str] = {}
            for sv in selected_vehicles:
                s_did = sv.get("driver_id")
                if not s_did or s_did not in active_driver_ids:
                    st.warning(
                        f"Vehicle {sv['vehicle_id']} ({sv['registration_number']}) has no active assigned driver."
                    )
                elif s_did in seen_sel_drivers:
                    st.warning(
                        f"Driver {s_did} is linked to both {seen_sel_drivers[s_did]} and {sv['vehicle_id']}. "
                        "A driver cannot operate multiple active vehicles simultaneously."
                    )
                else:
                    seen_sel_drivers[s_did] = sv["vehicle_id"]

            if eligible_drivers:
                d_labels = {
                    f"{d['driver_id']} · {d['name']} ({d['phone']})": d
                    for d in eligible_drivers
                }
                st.selectbox(
                    "Eligible Drivers at Warehouse (Live DB)",
                    options=list(d_labels.keys()),
                    key="opt_step3_driver_preview",
                    help="All active, available drivers assigned to the selected warehouse.",
                )
                st.caption(
                    f"Eligible drivers: **{len(eligible_drivers)}** total · "
                    f"**{len(unassigned_drivers_live)}** currently unassigned"
                )
            else:
                st.warning(
                    f"No eligible active drivers available at {selected_depot['name']}."
                )

            st.divider()

            # Step 4: Basic Settings + Advanced Expander
            st.markdown("#### Step 4 · Basic Settings")
            speed_kmh = st.number_input(
                "Estimated City Speed (km/h)",
                min_value=10.0,
                max_value=60.0,
                value=float(cfg.get("default_speed_kmh", 28.0)),
                step=2.0,
                help="Used to estimate road-network travel times and arrival ETAs.",
            )
            return_to_depot = st.checkbox(
                "Return Vehicles to Starting Warehouse",
                value=cfg.get("return_to_depot", "true").lower() == "true",
            )

            with st.expander("Advanced Settings", expanded=False):
                solver_limit = st.slider(
                    "Solver Time Limit (seconds)",
                    min_value=2,
                    max_value=60,
                    value=int(cfg.get("solver_time_limit_sec", 15)),
                )
                cap_scale_pct = st.slider(
                    "Vehicle Capacity Adjustment (%)",
                    min_value=50,
                    max_value=150,
                    value=100,
                    step=5,
                )
                allow_drop = st.checkbox(
                    "Allow Skipping Unreachable / Over-Capacity Orders",
                    value=cfg.get("allow_order_dropping", "true").lower() == "true",
                )

            scaled_vehicles = []
            for v in selected_vehicles:
                vc = dict(v)
                vc["max_capacity"] = round(float(v["max_capacity"]) * (cap_scale_pct / 100.0), 1)
                scaled_vehicles.append(vc)

            total_demand = sum(float(o["demand"]) for o in candidate_orders)
            total_cap = sum(float(v["max_capacity"]) for v in scaled_vehicles)
            st.caption(
                f"**{len(candidate_orders)}** orders ({total_demand:.1f} kg) · "
                f"**{len(scaled_vehicles)}** vehicles ({total_cap:,.0f} kg capacity)"
            )

            # Step 5: Optimise Routes
            st.markdown("#### Step 5 · Run Optimisation")
            btn_opt = st.button("Optimise Routes", type="primary", use_container_width=True)
            if st.button("Reset View", type="secondary", use_container_width=True):
                st.session_state.pop("active_opt_bundle", None)
                st.rerun()

    if btn_opt:
        if not candidate_orders:
            st.error("No orders available in the selected scope. Add orders or change the selection.")
        elif not scaled_vehicles:
            st.error("Select at least one enabled vehicle before running optimisation.")
        else:
            try:
                with st.spinner(
                    f"Building road distances from {selected_depot['name']} and optimising routes..."
                ):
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
                        notes=f"Depot: {selected_depot['id']} | Scope: {order_scope}",
                    )
                    st.session_state["active_opt_bundle"] = bundle
                if bundle.get("comparison_valid") and bundle.get("distance_saved_pct") is not None:
                    st.success(
                        f"Optimisation complete from **{selected_depot['name']}** — "
                        f"{bundle['assigned_orders']}/{bundle['total_orders']} orders assigned, "
                        f"**{bundle['distance_saved_pct']:.1f}%** distance saved vs baseline."
                    )
                else:
                    st.info(
                        f"Optimisation complete ({bundle['solver_status']}). "
                        f"{(bundle.get('comparison') or {}).get('comparison_note', '')}"
                    )
            except ValueError as exc:
                st.error(f"Optimisation input error: {exc}")

    bundle = st.session_state.get("active_opt_bundle") or route_mgr.get_latest_run()

    with main_col:
        if not bundle:
            st.info("Select your warehouse, orders, and vehicles on the left, then click **Optimise Routes**.")
            return

        active_wh = bundle["depot"]
        st.markdown(
            f'<div style="background:#FFFFFF;border:1px solid #E3E8E5;border-left:4px solid #167D75;'
            f'border-radius:6px;padding:0.55rem 0.9rem;margin-bottom:0.75rem;font-size:0.86rem;">'
            f'<b>Active Starting Warehouse:</b> {active_wh["name"]} ({active_wh["id"]}) · '
            f'{active_wh["address"]}</div>',
            unsafe_allow_html=True,
        )

        if bundle["distance_mode"] == "haversine_fallback":
            st.warning(
                "Cached road network was unavailable; distances shown use straight-line fallback estimates."
            )
        for w in bundle.get("constraint_warnings", []):
            st.warning(w)

        # Step 6: View Results KPI Strip
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            render_kpi_card(
                "Optimised Distance",
                f"{bundle['optimised_distance_km']:.2f} km",
                f"Baseline: {bundle['baseline_distance_km']:.2f} km",
                variant="success",
            )
        with k2:
            if bundle.get("comparison_valid") and bundle.get("distance_saved_pct") is not None:
                saved_lbl = f"{bundle['distance_saved_pct']:.1f}%"
                saved_sub = f"-{bundle['distance_saved_km']:.2f} km saved"
                saved_var = "accent"
            else:
                saved_lbl = "N/A"
                saved_sub = "Served order sets differ"
                saved_var = "warning"
            render_kpi_card("Distance Saved", saved_lbl, saved_sub, variant=saved_var)
        with k3:
            render_kpi_card(
                "Assigned / Vehicles",
                f"{bundle['assigned_orders']}/{bundle['total_orders']} · {bundle['vehicles_used']} veh",
                f"Unassigned: {bundle['unassigned_count']} · On-time: {bundle['optimised_on_time_pct']:.1f}%",
            )
        with k4:
            render_kpi_card(
                "Execution Time",
                f"{bundle['solver_exec_sec']:.2f} s",
                f"Status: {bundle['solver_status']}",
            )

        st.markdown("<div style='height:0.55rem'></div>", unsafe_allow_html=True)

        m_ctrl1, m_ctrl2 = st.columns([2.2, 1.0])
        routes = bundle.get("routes", [])
        with m_ctrl1:
            veh_filter = st.selectbox(
                "Filter Map by Vehicle",
                ["All"] + [r["vehicle_id"] for r in routes],
            )
        with m_ctrl2:
            all_stops_rows = [
                {"vehicle_id": r["vehicle_id"], "driver": r["driver_name"], **s}
                for r in routes
                for s in r["stops"]
            ]
            export_bytes = pd.DataFrame(all_stops_rows).to_csv(index=False).encode("utf-8")
            st.markdown("<div style='height:1.65rem'></div>", unsafe_allow_html=True)
            st.download_button(
                "Export All Routes (CSV)",
                data=export_bytes,
                file_name=f"routes_{bundle['run_id']}.csv",
                mime="text/csv",
                use_container_width=True,
            )

        unassigned_lookup = [o for o in all_orders if o["order_id"] in set(bundle.get("unassigned_orders", []))]
        fmap, map_meta = build_routes_folium_map_with_meta(
            depot=bundle["depot"],
            routes=routes,
            unassigned_orders=unassigned_lookup,
            selected_vehicle_id=veh_filter,
            return_to_depot=bool(bundle.get("return_to_depot", True)),
            graph_filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"),
        )
        if map_meta["fallback_segments_count"] > 0:
            st.warning(
                f"{map_meta['fallback_segments_count']} route leg(s) could not find drivable OSM geometry and are shown as dashed red lines."
            )
        st_folium(fmap, height=470, use_container_width=True, returned_objects=[])

        legend_items = [
            {"color": "#0038A8", "shape": "circle", "label": f"Warehouse ({active_wh['name']})"},
            {"color": PALETTE["danger"], "shape": "ring", "label": "Urgent Priority Stop"},
        ]
        if unassigned_lookup:
            legend_items.append({"color": PALETTE["danger"], "shape": "circle", "label": "Unassigned / Unreachable Stop"})
        if map_meta["fallback_segments_count"] > 0:
            legend_items.append({"color": PALETTE["danger"], "shape": "dashed", "label": "Fallback Line (No Road Path)"})
        render_map_legend(
            items=legend_items,
            routes=routes,
            selected_vehicle_id=veh_filter,
            title="Route Map Legend",
        )

    # Step 6-8: Results, Baseline Comparison, Manifests
    if bundle:
        t_seq, t_comp, t_manifest = st.tabs(
            ["Step 6 · Route & Stop Sequence", "Step 7 · Compare Baseline vs Optimised", "Step 8 · Export Driver Manifests"]
        )

        with t_seq:
            if not routes:
                st.warning("No feasible routes were generated.")
            else:
                v_summary = [
                    {
                        "Vehicle ID": r["vehicle_id"],
                        "Driver ID": r.get("driver_id") or "-",
                        "Driver": r["driver_name"],
                        "Stops": r["stop_count"],
                        "Load (kg)": f"{r['total_load']:.1f} / {r['max_capacity']:.0f}",
                        "Util %": f"{r['capacity_utilisation_pct']:.1f}%",
                        "Distance (km)": r["total_distance_km"],
                        "Travel (min)": r["total_travel_time_min"],
                        "Est. Finish": format_time_12h(r["estimated_finish_time"]),
                        "On-Time": f"{r['on_time_count']}/{r['stop_count']}",
                    }
                    for r in routes
                ]
                st.dataframe(pd.DataFrame(v_summary), use_container_width=True, hide_index=True)

                # Route Driver & Vehicle Assignment Panel (Live SQLite Eligibility)
                with st.container(border=True):
                    st.markdown("#### Assign Available Driver & Vehicle to Route")
                    route_opt_map = {
                        f"{r['vehicle_id']} · {r['driver_name']} ({r.get('driver_id') or 'No ID'}) · {r['stop_count']} stops · {r['total_load']:.1f} kg": r
                        for r in routes
                    }
                    chosen_r_lbl = st.selectbox("Select Route to Manage", list(route_opt_map.keys()), key="assign_route_sel")
                    chosen_r = route_opt_map[chosen_r_lbl]
                    route_load = float(chosen_r["total_load"])

                    avail_drivers = drv_mgr.get_eligible_drivers(
                        warehouse_id=active_wh["id"],
                        exclude_busy=True,
                        run_id=bundle["run_id"],
                    )
                    avail_vehicles = drv_mgr.get_eligible_vehicles(
                        warehouse_id=active_wh["id"],
                        exclude_busy=True,
                        min_capacity=route_load,
                        run_id=bundle["run_id"],
                    )
                    # Also allow keeping the route's own current vehicle when assigning a new driver
                    current_veh_rec = fleet_mgr.get_vehicle(chosen_r["vehicle_id"])
                    veh_candidates = list(avail_vehicles)
                    if current_veh_rec and all(v["vehicle_id"] != current_veh_rec["vehicle_id"] for v in veh_candidates):
                        if current_veh_rec["is_enabled"] == 1 and float(current_veh_rec["max_capacity"]) >= route_load:
                            veh_candidates.insert(0, current_veh_rec)

                    ac1, ac2 = st.columns(2)
                    with ac1:
                        if avail_drivers:
                            drv_assign_map = {
                                f"{d['driver_id']} · {d['name']} ({d['phone']})": d for d in avail_drivers
                            }
                            sel_assign_drv_lbl = st.selectbox(
                                "Available Driver (Unassigned & Active)",
                                list(drv_assign_map.keys()),
                                key="assign_driver_dropdown",
                            )
                            sel_assign_drv = drv_assign_map[sel_assign_drv_lbl]
                        else:
                            sel_assign_drv = None
                            st.info("No eligible unassigned drivers available at this warehouse.")

                    with ac2:
                        if veh_candidates:
                            veh_assign_map = {
                                f"{v['vehicle_id']} · {v['registration_number']} · {v['vehicle_type']} ({v['max_capacity']:.0f} kg)": v
                                for v in veh_candidates
                            }
                            sel_assign_veh_lbl = st.selectbox(
                                "Eligible Vehicle (Sufficient Capacity)",
                                list(veh_assign_map.keys()),
                                key="assign_vehicle_dropdown",
                            )
                            sel_assign_veh = veh_assign_map[sel_assign_veh_lbl]
                        else:
                            sel_assign_veh = None
                            st.info("No eligible vehicles with sufficient capacity available.")

                    ab1, ab2, ab3 = st.columns(3)
                    with ab1:
                        if st.button(
                            "Assign Driver & Vehicle",
                            type="primary",
                            use_container_width=True,
                            disabled=(sel_assign_drv is None or sel_assign_veh is None),
                        ):
                            try:
                                drv_mgr.assign_driver_and_vehicle_to_route(
                                    run_id=bundle["run_id"],
                                    current_vehicle_id=chosen_r["vehicle_id"],
                                    new_driver_id=sel_assign_drv["driver_id"],
                                    new_vehicle_id=sel_assign_veh["vehicle_id"],
                                )
                                st.session_state["active_opt_bundle"] = route_mgr.get_latest_run()
                                st.success(
                                    f"Assigned {sel_assign_drv['name']} ({sel_assign_drv['driver_id']}) and "
                                    f"{sel_assign_veh['vehicle_id']} to route."
                                )
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                    with ab2:
                        if st.button("Complete Route (Release Driver)", type="secondary", use_container_width=True):
                            drv_mgr.release_route_assignments(bundle["run_id"], chosen_r["vehicle_id"], mark_completed=True)
                            st.session_state["active_opt_bundle"] = route_mgr.get_latest_run()
                            st.success(f"Marked {chosen_r['vehicle_id']} route completed. Driver & vehicle are now available.")
                            st.rerun()
                    with ab3:
                        if st.button("Unassign Route", type="secondary", use_container_width=True):
                            drv_mgr.release_route_assignments(bundle["run_id"], chosen_r["vehicle_id"], mark_completed=False)
                            st.session_state["active_opt_bundle"] = route_mgr.get_latest_run()
                            st.warning(f"Unassigned {chosen_r['vehicle_id']} route. Driver & vehicle are now available.")
                            st.rerun()

                chosen_v = st.selectbox(
                    "View Stop-by-Stop Schedule for Vehicle",
                    [r["vehicle_id"] for r in routes],
                    key="seq_vehicle_select",
                )
                target_route = next(r for r in routes if r["vehicle_id"] == chosen_v)
                stop_df_raw = pd.DataFrame(target_route["stops"]).copy()
                for tcol in ["earliest_time", "latest_time", "arrival_time", "service_start_time", "departure_time"]:
                    if tcol in stop_df_raw.columns:
                        stop_df_raw[tcol] = stop_df_raw[tcol].apply(format_time_12h)
                stop_cols = [
                    "stop_sequence",
                    "order_id",
                    "customer_name",
                    "customer_address",
                    "demand",
                    "earliest_time",
                    "latest_time",
                    "arrival_time",
                    "waiting_minutes",
                    "service_start_time",
                    "departure_time",
                    "leg_distance_km",
                    "priority",
                    "is_on_time",
                ]
                avail_cols = [c for c in stop_cols if c in stop_df_raw.columns]
                st.dataframe(stop_df_raw[avail_cols], use_container_width=True, hide_index=True)

        with t_comp:
            base = bundle.get("baseline") or {}
            comp = bundle.get("comparison") or {}
            if comp.get("comparison_note"):
                if comp.get("comparable", True):
                    st.success(comp["comparison_note"])
                else:
                    st.warning(comp["comparison_note"])
            savings_str = (
                f"-{bundle['distance_saved_km']:.2f} km ({bundle['distance_saved_pct']:.1f}%)"
                if bundle.get("comparison_valid") and bundle.get("distance_saved_pct") is not None
                else "Not comparable (order sets differ)"
            )
            comp_df = pd.DataFrame(
                [
                    {
                        "Metric": "Total Route Distance",
                        "Nearest-Neighbour Baseline": f"{bundle['baseline_distance_km']:.2f} km",
                        "OR-Tools Optimised": f"{bundle['optimised_distance_km']:.2f} km",
                        "Improvement": savings_str,
                    },
                    {
                        "Metric": "Vehicles Dispatched",
                        "Nearest-Neighbour Baseline": str(base.get("vehicles_used", "-")),
                        "OR-Tools Optimised": str(bundle["vehicles_used"]),
                        "Improvement": "Fleet balanced",
                    },
                    {
                        "Metric": "Assigned / Unassigned",
                        "Nearest-Neighbour Baseline": f"{base.get('assigned_orders', '-')} / {base.get('unassigned_count', 0)}",
                        "OR-Tools Optimised": f"{bundle['assigned_orders']} / {bundle['unassigned_count']}",
                        "Improvement": f"Common served: {comp.get('common_served_count', bundle['assigned_orders'])}",
                    },
                    {
                        "Metric": "On-Time Rate (Assigned)",
                        "Nearest-Neighbour Baseline": f"{bundle['baseline_on_time_pct']:.1f}%",
                        "OR-Tools Optimised": f"{bundle['optimised_on_time_pct']:.1f}%",
                        "Improvement": f"{bundle['optimised_on_time_pct'] - bundle['baseline_on_time_pct']:+.1f}%",
                    },
                    {
                        "Metric": "Computation Time",
                        "Nearest-Neighbour Baseline": f"{bundle['baseline_exec_sec']:.4f} s",
                        "OR-Tools Optimised": f"{bundle['solver_exec_sec']:.2f} s",
                        "Improvement": bundle["solver_status"],
                    },
                ]
            )
            st.dataframe(comp_df, use_container_width=True, hide_index=True)

        with t_manifest:
            st.caption("Download printable PDF or CSV delivery manifests for each dispatched driver.")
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

        with st.expander("Advanced Technical Diagnostics", expanded=False):
            st.write(
                {
                    "run_id": bundle["run_id"],
                    "distance_mode": bundle["distance_mode"],
                    "distance_methodology": bundle.get("distance_methodology"),
                    "matrix_build_sec": bundle.get("matrix_build_sec"),
                    "matrix_cache_hit": bundle.get("matrix_cache_hit"),
                    "solver_status": bundle["solver_status"],
                    "verification_passed": bundle.get("verification_passed"),
                    "unreachable_order_ids": bundle.get("unreachable_order_ids", []),
                }
            )
