"""Analytics & Reports page with SQLite-backed Plotly charts and ReportLab/CSV exports."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from database.db import DatabaseManager
from src.analytics import (
    build_distance_comparison_chart,
    build_on_time_comparison_chart,
    build_route_efficiency_chart,
    build_status_distribution_chart,
    build_time_window_activity_chart,
    build_vehicle_utilisation_chart,
    evaluate_run_comparison_metrics,
)
from src.fleet_manager import FleetManager
from src.order_manager import OrderManager
from src.report_generator import (
    generate_analytics_report_pdf,
    generate_manifest_csv_bytes,
    generate_manifest_pdf_bytes,
)
from src.route_manager import RouteManager
from src.ui_components import render_kpi_card, render_page_header


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Analytics & Reports",
        "Performance Analytics & Export Center",
        "Inspect verified baseline vs OR-Tools metrics, fleet efficiency, and download PDF/CSV reports.",
    )

    route_mgr = RouteManager(db)
    order_mgr = OrderManager(db)
    fleet_mgr = FleetManager(db)

    runs = route_mgr.list_runs(limit=50)
    orders = order_mgr.list_orders()
    vehicles = fleet_mgr.list_vehicles()

    if not runs:
        st.info("No optimisation runs stored yet. Run **Route Optimisation** to generate analytics and reports.")
        return

    run_labels = {f"{r['run_id']} ({r['created_at']} · {r['assigned_orders']} stops)": r for r in runs}
    chosen_label = st.selectbox("Select Optimisation Run to Analyse", list(run_labels.keys()))
    selected_run = run_labels[chosen_label]
    run_bundle = json.loads(selected_run["result_json"])
    routes = run_bundle.get("routes", [])

    # Export actions bar
    ex1, ex2, ex3 = st.columns([2.2, 1.0, 1.0])
    with ex1:
        st.caption(
            f"Run `{selected_run['run_id']}` | Solver: **{selected_run['solver_status']}** | "
            f"Distance Source: **{selected_run['distance_mode']}**"
        )
    with ex2:
        pdf_report = generate_analytics_report_pdf(selected_run, routes)
        st.download_button(
            "Export Report (PDF)",
            data=pdf_report,
            file_name=f"analytics_report_{selected_run['run_id']}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
    with ex3:
        runs_csv = pd.DataFrame(runs).drop(columns=["result_json"], errors="ignore").to_csv(index=False).encode("utf-8")
        st.download_button(
            "Export Run History (CSV)",
            data=runs_csv,
            file_name="routeopt_optimisation_history.csv",
            mime="text/csv",
            use_container_width=True,
        )

    # Summary KPIs
    comp_info = evaluate_run_comparison_metrics(selected_run)
    comp_valid = comp_info["comparable"]
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        if comp_valid and comp_info["distance_saved_pct"] is not None and comp_info["distance_saved_km"] is not None:
            s_val = f"{comp_info['distance_saved_pct']:.1f}%"
            s_sub = f"{comp_info['distance_saved_km']:.2f} km saved vs baseline"
            s_var = "success"
        else:
            s_val = "N/A"
            s_sub = comp_info["incomparable_reason"] or "Baseline vs OR-Tools order sets differ"
            s_var = "warning"
        render_kpi_card(
            "Distance Saved",
            s_val,
            s_sub,
            variant=s_var,
        )
    with k2:
        render_kpi_card(
            "Optimised Distance",
            f"{selected_run['optimised_distance_km']:.2f} km",
            f"Baseline: {selected_run['baseline_distance_km']:.2f} km",
        )
    with k3:
        render_kpi_card(
            "On-Time Delivery Rate",
            f"{selected_run['optimised_on_time_pct']:.1f}%",
            f"Assigned ({run_bundle.get('optimised_on_time_all_pct', selected_run['optimised_on_time_pct']):.1f}% of all requested)",
        )
    with k4:
        render_kpi_card(
            "Solver Execution Time",
            f"{selected_run['solver_exec_sec']:.2f} s",
            f"Matrix: {run_bundle.get('matrix_build_sec', 0):.2f} s",
        )

    st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(build_distance_comparison_chart(runs), use_container_width=True)
    with c2:
        st.plotly_chart(build_on_time_comparison_chart(runs), use_container_width=True)

    c3, c4 = st.columns(2)
    with c3:
        st.plotly_chart(build_vehicle_utilisation_chart(routes, vehicles), use_container_width=True)
    with c4:
        st.plotly_chart(build_route_efficiency_chart(routes), use_container_width=True)

    c5, c6 = st.columns(2)
    with c5:
        st.plotly_chart(build_status_distribution_chart(orders), use_container_width=True)
    with c6:
        st.plotly_chart(build_time_window_activity_chart(orders), use_container_width=True)

    st.subheader("Per-Vehicle Driver Manifest Exports")
    if routes:
        for r in routes:
            mc1, mc2, mc3 = st.columns([2.5, 1.0, 1.0])
            with mc1:
                st.markdown(
                    f"**{r['vehicle_id']}** ({r['registration_number']}) — {r['driver_name']} · "
                    f"{r['stop_count']} stops · {r['total_distance_km']:.2f} km"
                )
            with mc2:
                st.download_button(
                    "Manifest PDF",
                    data=generate_manifest_pdf_bytes(r, depot_name=run_bundle["depot"]["name"], run_id=selected_run["run_id"]),
                    file_name=f"manifest_{r['vehicle_id']}_{selected_run['run_id']}.pdf",
                    mime="application/pdf",
                    key=f"an_pdf_{r['vehicle_id']}",
                    use_container_width=True,
                )
            with mc3:
                st.download_button(
                    "Manifest CSV",
                    data=generate_manifest_csv_bytes(r, depot_name=run_bundle["depot"]["name"]),
                    file_name=f"manifest_{r['vehicle_id']}_{selected_run['run_id']}.csv",
                    mime="text/csv",
                    key=f"an_csv_{r['vehicle_id']}",
                    use_container_width=True,
                )

    st.subheader("Optimisation Run History Log")
    hist_df = pd.DataFrame(runs)[
        [
            "run_id",
            "created_at",
            "solver_status",
            "distance_mode",
            "assigned_orders",
            "vehicles_used",
            "baseline_distance_km",
            "optimised_distance_km",
            "distance_saved_pct",
            "optimised_on_time_pct",
            "solver_exec_sec",
        ]
    ]
    st.dataframe(hist_df, use_container_width=True, hide_index=True)

