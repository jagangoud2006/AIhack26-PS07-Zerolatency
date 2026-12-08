"""KPI computation and Plotly visualizations backed strictly by SQLite data."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import plotly.graph_objects as go

from database.db import DatabaseManager
from src.config import PALETTE

CHART_LAYOUT_DEFAULTS = dict(
    paper_bgcolor=PALETTE["card_bg"],
    plot_bgcolor=PALETTE["card_bg"],
    font=dict(family="Inter, sans-serif", color=PALETTE["text_main"], size=12),
    margin=dict(l=36, r=20, t=40, b=36),
    hoverlabel=dict(bgcolor=PALETTE["sidebar_bg"], font_color="#FFFFFF"),
)


def compute_dashboard_kpis(db: DatabaseManager, run_id: str | None = None) -> dict[str, Any]:
    """Aggregate operational KPIs from orders, fleet, and latest/selected optimisation run."""
    orders = db.fetch_all("SELECT * FROM orders")
    vehicles = db.fetch_all("SELECT * FROM vehicles")

    if run_id:
        run_row = db.fetch_one("SELECT * FROM optimisation_runs WHERE run_id = ?", (run_id,))
    else:
        run_row = db.fetch_one(
            "SELECT * FROM optimisation_runs ORDER BY created_at DESC, rowid DESC LIMIT 1"
        )

    total_orders = len(orders)
    enabled_vehicles = sum(1 for v in vehicles if v["is_enabled"] == 1 and v["status"] in ("Active", "In Transit"))
    moving_vehicles = sum(1 for v in vehicles if v["status"] == "In Transit")
    pending_deliveries = sum(1 for o in orders if o["status"] in ("Pending", "Assigned", "In Transit"))
    delivered_count = sum(1 for o in orders if o["status"] == "Delivered")
    failed_count = sum(1 for o in orders if o["status"] == "Failed")

    if run_row:
        run_data = json.loads(run_row["result_json"])
        baseline_dist = float(run_row["baseline_distance_km"])
        optimised_dist = float(run_row["optimised_distance_km"])
        comparison_valid = bool(run_data.get("comparison_valid", True))
        saved_pct = (
            float(run_data["distance_saved_pct"])
            if comparison_valid and run_data.get("distance_saved_pct") is not None
            else None
        )
        on_time_pct = float(run_row["optimised_on_time_pct"])
        on_time_all_pct = float(run_data.get("optimised_on_time_all_pct", on_time_pct))
        exec_time_sec = float(run_row["solver_exec_sec"])
        assigned_in_run = int(run_row["assigned_orders"])
        unassigned_in_run = int(run_row["unassigned_orders"])
    else:
        baseline_dist = 0.0
        optimised_dist = 0.0
        comparison_valid = False
        saved_pct = None
        on_time_pct = 0.0
        on_time_all_pct = 0.0
        exec_time_sec = 0.0
        assigned_in_run = 0
        unassigned_in_run = 0
        run_data = None

    return {
        "total_orders": total_orders,
        "assigned_in_run": assigned_in_run,
        "unassigned_in_run": unassigned_in_run,
        "active_vehicles": enabled_vehicles,
        "moving_vehicles": moving_vehicles,
        "total_vehicles": len(vehicles),
        "baseline_distance_km": baseline_dist,
        "optimised_distance_km": optimised_dist,
        "distance_saved_pct": saved_pct,
        "comparison_valid": comparison_valid,
        "on_time_pct": on_time_pct,
        "on_time_all_pct": on_time_all_pct,
        "pending_deliveries": pending_deliveries,
        "delivered_count": delivered_count,
        "failed_count": failed_count,
        "solver_exec_sec": exec_time_sec,
        "latest_run": run_row,
        "latest_run_data": run_data,
    }


def build_distance_comparison_chart(runs: list[dict[str, Any]]) -> go.Figure:
    """Bar chart comparing Nearest-Neighbour Baseline vs OR-Tools Optimised distance across runs."""
    fig = go.Figure()
    if not runs:
        fig.add_annotation(text="No optimisation runs recorded yet", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="Baseline vs Optimised Distance (km)", height=310)
        return fig

    ordered = list(reversed(runs[:8]))
    labels = [r["run_id"].replace("RUN-", "") for r in ordered]
    baseline_vals = [float(r["baseline_distance_km"]) for r in ordered]
    opt_vals = [float(r["optimised_distance_km"]) for r in ordered]

    fig.add_trace(
        go.Bar(
            name="Nearest-Neighbour Baseline",
            x=labels,
            y=baseline_vals,
            marker_color=PALETTE["accent_secondary"],
            text=[f"{v:.1f}" for v in baseline_vals],
            textposition="outside",
        )
    )
    fig.add_trace(
        go.Bar(
            name="OR-Tools Optimised",
            x=labels,
            y=opt_vals,
            marker_color=PALETTE["brand_primary"],
            text=[f"{v:.1f}" for v in opt_vals],
            textposition="outside",
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="Distance Comparison: Baseline vs OR-Tools (km)",
        barmode="group",
        height=320,
        yaxis=dict(title="Distance (km)", gridcolor=PALETTE["border"]),
        xaxis=dict(title="Optimisation Run"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def build_status_distribution_chart(orders: list[dict[str, Any]]) -> go.Figure:
    """Donut chart of current order delivery statuses."""
    fig = go.Figure()
    if not orders:
        fig.add_annotation(text="No orders available", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="Delivery Status Distribution", height=310)
        return fig

    df = pd.DataFrame(orders)
    counts = df["status"].value_counts()
    color_map = {
        "Pending": PALETTE["warning"],
        "Assigned": PALETTE["brand_primary"],
        "In Transit": PALETTE["accent_secondary"],
        "Delivered": PALETTE["success"],
        "Failed": PALETTE["danger"],
    }
    labels = list(counts.index)
    values = [int(v) for v in counts.values]
    colors_list = [color_map.get(lbl, PALETTE["text_secondary"]) for lbl in labels]

    fig.add_trace(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.55,
            marker=dict(colors=colors_list, line=dict(color="#FFFFFF", width=2)),
            textinfo="label+value",
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="Delivery Status Distribution",
        height=320,
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=-0.12, xanchor="center", x=0.5),
    )
    return fig


def build_vehicle_utilisation_chart(routes: list[dict[str, Any]], vehicles: list[dict[str, Any]]) -> go.Figure:
    """Horizontal bar chart of vehicle load capacity utilisation (%)."""
    fig = go.Figure()
    route_by_vid = {r["vehicle_id"]: r for r in routes}

    v_ids: list[str] = []
    pcts: list[float] = []
    texts: list[str] = []
    bar_colors: list[str] = []

    for v in vehicles:
        vid = v["vehicle_id"]
        route = route_by_vid.get(vid)
        load = float(route["total_load"]) if route else float(v.get("current_load", 0.0))
        cap = float(v["max_capacity"])
        pct = round((load / cap) * 100.0, 1) if cap > 0 else 0.0
        v_ids.append(f"{vid} ({v['driver_name'].split()[0]})")
        pcts.append(pct)
        texts.append(f"{pct:.1f}% ({load:.0f}/{cap:.0f} kg)")
        if pct > 90:
            bar_colors.append(PALETTE["warning"])
        elif pct > 0:
            bar_colors.append(PALETTE["brand_primary"])
        else:
            bar_colors.append("#CBD5E1")

    fig.add_trace(
        go.Bar(
            y=v_ids,
            x=pcts,
            orientation="h",
            marker_color=bar_colors,
            text=texts,
            textposition="auto",
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="Fleet Capacity Utilisation (%)",
        height=320,
        xaxis=dict(title="Capacity Utilised (%)", range=[0, 110], gridcolor=PALETTE["border"]),
        yaxis=dict(autorange="reversed"),
    )
    return fig


def build_time_window_activity_chart(orders: list[dict[str, Any]]) -> go.Figure:
    """Bar chart of delivery volume grouped by earliest delivery window hour."""
    fig = go.Figure()
    if not orders:
        fig.add_annotation(text="No orders available", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="Delivery Demand by Time Window", height=310)
        return fig

    df = pd.DataFrame(orders)
    df["window_slot"] = df["earliest_time"].str.slice(0, 2) + ":00"
    grouped = df.groupby(["window_slot", "priority"]).size().unstack(fill_value=0).sort_index()

    priority_colors = {
        "Normal": PALETTE["brand_primary"],
        "High": PALETTE["accent_secondary"],
        "Urgent": PALETTE["danger"],
    }
    for prio in ["Normal", "High", "Urgent"]:
        if prio in grouped.columns:
            fig.add_trace(
                go.Bar(
                    name=prio,
                    x=list(grouped.index),
                    y=list(grouped[prio]),
                    marker_color=priority_colors[prio],
                )
            )

    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="Delivery Activity by Scheduled Window & Priority",
        barmode="stack",
        height=320,
        xaxis=dict(title="Delivery Window Start Hour"),
        yaxis=dict(title="Number of Orders", gridcolor=PALETTE["border"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def build_route_efficiency_chart(routes: list[dict[str, Any]]) -> go.Figure:
    """Grouped metric chart showing stops served and distance per vehicle in latest run."""
    fig = go.Figure()
    if not routes:
        fig.add_annotation(text="Run optimisation to inspect route efficiency", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="Vehicle Route Efficiency", height=320)
        return fig

    v_labels = [r["vehicle_id"] for r in routes]
    dists = [float(r["total_distance_km"]) for r in routes]
    stops = [int(r["stop_count"]) for r in routes]

    fig.add_trace(
        go.Bar(
            name="Route Distance (km)",
            x=v_labels,
            y=dists,
            marker_color=PALETTE["sidebar_bg"],
        )
    )
    fig.add_trace(
        go.Bar(
            name="Stops Served",
            x=v_labels,
            y=stops,
            marker_color=PALETTE["brand_primary"],
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="Vehicle Route Distance vs Stops Served",
        barmode="group",
        height=320,
        yaxis=dict(title="Value", gridcolor=PALETTE["border"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def build_on_time_comparison_chart(runs: list[dict[str, Any]]) -> go.Figure:
    """Line/bar comparison of on-time delivery rate and execution time across runs."""
    fig = go.Figure()
    if not runs:
        fig.add_annotation(text="No optimisation runs recorded yet", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="On-Time Delivery Performance (%)", height=320)
        return fig

    ordered = list(reversed(runs[:8]))
    labels = [r["run_id"].replace("RUN-", "") for r in ordered]

    fig.add_trace(
        go.Scatter(
            name="OR-Tools On-Time %",
            x=labels,
            y=[float(r["optimised_on_time_pct"]) for r in ordered],
            mode="lines+markers",
            line=dict(color=PALETTE["success"], width=3),
            marker=dict(size=8),
        )
    )
    fig.add_trace(
        go.Scatter(
            name="Baseline On-Time %",
            x=labels,
            y=[float(r["baseline_on_time_pct"]) for r in ordered],
            mode="lines+markers",
            line=dict(color=PALETTE["accent_secondary"], width=2, dash="dash"),
            marker=dict(size=7),
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="On-Time Delivery Rate (%): Optimised vs Baseline",
        height=320,
        yaxis=dict(title="On-Time %", range=[0, 105], gridcolor=PALETTE["border"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig

