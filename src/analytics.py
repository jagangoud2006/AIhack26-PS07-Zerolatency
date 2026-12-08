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


def evaluate_run_comparison_metrics(run_row: dict[str, Any]) -> dict[str, Any]:
    """
    Validate and compute Baseline vs OR-Tools distance savings for a run record.
    Safely detects incomplete or incomparable runs so misleading savings are never displayed.
    """
    raw_json = run_row.get("result_json")
    if isinstance(raw_json, dict):
        run_data = raw_json
    elif isinstance(raw_json, str) and raw_json.strip():
        try:
            run_data = json.loads(raw_json)
        except (ValueError, TypeError):
            run_data = {}
    else:
        run_data = {}

    run_id = str(run_row.get("run_id", ""))
    base_raw = run_row.get("baseline_distance_km")
    opt_raw = run_row.get("optimised_distance_km")
    baseline_km = float(base_raw) if base_raw is not None else None
    optimised_km = float(opt_raw) if opt_raw is not None else None

    has_assigned_field = "assigned_orders" in run_row and run_row["assigned_orders"] is not None
    assigned_orders = int(run_row["assigned_orders"]) if has_assigned_field else None
    total_orders = int(run_row["total_orders"]) if run_row.get("total_orders") is not None else assigned_orders
    exec_raw = run_row.get("solver_exec_sec")
    exec_sec = float(exec_raw) if exec_raw is not None else None

    baseline_complete = baseline_km is not None and baseline_km > 0.0
    optimised_complete = optimised_km is not None and optimised_km > 0.0 and (assigned_orders is None or assigned_orders > 0)

    comparable = True
    reason = ""
    if not baseline_complete and not optimised_complete:
        comparable = False
        reason = "Baseline and OR-Tools distances unavailable"
    elif not baseline_complete:
        comparable = False
        reason = "Baseline distance missing"
    elif not optimised_complete:
        comparable = False
        reason = "OR-Tools solution incomplete (0 assigned orders)"
    elif "comparison_valid" in run_data:
        comparable = bool(run_data["comparison_valid"])
        if not comparable:
            reason = (run_data.get("comparison") or {}).get("comparison_note") or "Order sets differ between Baseline and OR-Tools"
    elif isinstance(run_data.get("comparison"), dict) and "comparable" in run_data["comparison"]:
        comparable = bool(run_data["comparison"]["comparable"])
        if not comparable:
            reason = str(run_data["comparison"].get("comparison_note") or "Order sets differ between Baseline and OR-Tools")
    else:
        base_routes = (run_data.get("baseline") or {}).get("routes")
        if isinstance(base_routes, list) and len(base_routes) > 0 and assigned_orders is not None:
            base_stops = sum(int(rt.get("stop_count", len(rt.get("stops", [])))) for rt in base_routes)
            if base_stops != assigned_orders:
                comparable = False
                reason = f"Order sets differ (Baseline: {base_stops} vs OR-Tools: {assigned_orders})"
        elif "urgent" in str(run_row.get("notes", "")).lower():
            comparable = False
            reason = "Urgent re-optimisation (includes dynamic urgent stop)"

    if comparable and baseline_km is not None and optimised_km is not None:
        saved_km: float | None = round(baseline_km - optimised_km, 3)
        saved_pct: float | None = (saved_km / baseline_km) * 100.0 if baseline_km > 0 else None
    else:
        saved_km = None
        saved_pct = None

    return {
        "run_id": run_id,
        "run_data": run_data,
        "baseline_distance_km": baseline_km if baseline_complete else None,
        "optimised_distance_km": optimised_km if optimised_complete else None,
        "comparable": comparable,
        "incomparable_reason": reason,
        "distance_saved_km": saved_km,
        "distance_saved_pct": round(saved_pct, 2) if saved_pct is not None else None,
        "baseline_display": f"{baseline_km:.1f} km" if baseline_complete and baseline_km is not None else "N/A (missing)",
        "optimised_display": f"{optimised_km:.1f} km" if optimised_complete and optimised_km is not None else "N/A (incomplete)",
        "saved_display": f"{saved_km:.1f} km" if saved_km is not None else f"N/A ({reason or 'incomplete'})",
        "pct_display": f"{saved_pct:.1f}%" if saved_pct is not None else "N/A",
        "assigned_orders": assigned_orders,
        "total_orders": total_orders,
        "stops_display": (
            f"{assigned_orders} / {total_orders}"
            if assigned_orders is not None and total_orders is not None
            else (f"{assigned_orders}" if assigned_orders is not None else "N/A")
        ),
        "exec_time_display": f"{exec_sec:.2f} s" if exec_sec is not None else "N/A",
    }


def _order_runs_for_chart(runs: list[dict[str, Any]], chronological: bool | None = None) -> list[dict[str, Any]]:
    """Order runs chronologically (Run 1 = earliest) while respecting pre-sorted ascending inputs."""
    if not runs:
        return []
    if chronological is True:
        return list(runs)
    if chronological is False:
        return list(reversed(runs))
    if len(runs) >= 2:
        t_first = str(runs[0].get("created_at") or "")
        t_last = str(runs[-1].get("created_at") or "")
        if t_first and t_last and t_first < t_last:
            return list(runs)
    return list(reversed(runs))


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
        comp = evaluate_run_comparison_metrics(run_row)
        run_data = comp["run_data"]
        baseline_dist = float(run_row["baseline_distance_km"] or 0.0)
        optimised_dist = float(run_row["optimised_distance_km"] or 0.0)
        comparison_valid = comp["comparable"]
        saved_pct = comp["distance_saved_pct"]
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


def build_distance_comparison_chart(
    runs: list[dict[str, Any]],
    chronological: bool | None = None,
) -> go.Figure:
    """Grouped bar chart comparing Nearest-Neighbour Baseline vs OR-Tools Optimised distance across runs."""
    fig = go.Figure()
    if not runs:
        fig.add_annotation(text="No optimisation runs recorded yet", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="Distance Comparison: Baseline vs OR-Tools (km)", height=320)
        return fig

    ordered = _order_runs_for_chart(runs, chronological=chronological)
    labels = [f"Run {idx}" for idx in range(1, len(ordered) + 1)]
    metrics = [evaluate_run_comparison_metrics(r) for r in ordered]

    baseline_vals = [m["baseline_distance_km"] for m in metrics]
    opt_vals = [m["optimised_distance_km"] for m in metrics]
    customdata = [
        [
            lbl,
            m["run_id"],
            m["baseline_display"],
            m["optimised_display"],
            m["saved_display"],
            m["pct_display"],
            m["stops_display"],
            m["exec_time_display"],
        ]
        for lbl, m in zip(labels, metrics)
    ]
    hovertemplate = (
        "<b>Run:</b> %{customdata[0]}<br>"
        "<b>Run ID:</b> %{customdata[1]}<br>"
        "<b>Baseline:</b> %{customdata[2]}<br>"
        "<b>Optimised:</b> %{customdata[3]}<br>"
        "<b>Distance Saved:</b> %{customdata[4]}<br>"
        "<b>Improvement:</b> %{customdata[5]}<br>"
        "<b>Delivery Stops:</b> %{customdata[6]}<br>"
        "<b>Execution Time:</b> %{customdata[7]}"
        "<extra></extra>"
    )

    fig.add_trace(
        go.Bar(
            name="Nearest-Neighbour Baseline",
            x=labels,
            y=baseline_vals,
            marker_color=PALETTE["accent_secondary"],
            text=[f"{v:.1f}" if v is not None else "N/A" for v in baseline_vals],
            textposition="outside",
            customdata=customdata,
            hovertemplate=hovertemplate,
        )
    )
    fig.add_trace(
        go.Bar(
            name="OR-Tools Optimised",
            x=labels,
            y=opt_vals,
            marker_color=PALETTE["brand_primary"],
            text=[f"{v:.1f}" if v is not None else "N/A" for v in opt_vals],
            textposition="outside",
            customdata=customdata,
            hovertemplate=hovertemplate,
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="Distance Comparison: Baseline vs OR-Tools (km)",
        barmode="group",
        height=330,
        hovermode="closest",
        yaxis=dict(title="Distance (km)", gridcolor=PALETTE["border"]),
        xaxis=dict(
            title="Optimisation Run",
            tickangle=0 if len(ordered) <= 8 else -25,
            automargin=True,
        ),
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


def build_on_time_comparison_chart(
    runs: list[dict[str, Any]],
    chronological: bool | None = None,
) -> go.Figure:
    """Line/bar comparison of on-time delivery rate and execution time across runs."""
    fig = go.Figure()
    if not runs:
        fig.add_annotation(text="No optimisation runs recorded yet", showarrow=False)
        fig.update_layout(**CHART_LAYOUT_DEFAULTS, title="On-Time Delivery Performance (%)", height=320)
        return fig

    ordered = _order_runs_for_chart(runs, chronological=chronological)
    labels = [f"Run {idx}" for idx in range(1, len(ordered) + 1)]
    customdata = [[lbl, r["run_id"]] for lbl, r in zip(labels, ordered)]

    fig.add_trace(
        go.Scatter(
            name="OR-Tools On-Time %",
            x=labels,
            y=[float(r["optimised_on_time_pct"]) for r in ordered],
            mode="lines+markers",
            line=dict(color=PALETTE["success"], width=3),
            marker=dict(size=8),
            customdata=customdata,
            hovertemplate="<b>%{customdata[0]}</b> (%{customdata[1]})<br>OR-Tools On-Time: %{y:.1f}%<extra></extra>",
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
            customdata=customdata,
            hovertemplate="<b>%{customdata[0]}</b> (%{customdata[1]})<br>Baseline On-Time: %{y:.1f}%<extra></extra>",
        )
    )
    fig.update_layout(
        **CHART_LAYOUT_DEFAULTS,
        title="On-Time Delivery Rate (%): Optimised vs Baseline",
        height=320,
        yaxis=dict(title="On-Time %", range=[0, 105], gridcolor=PALETTE["border"]),
        xaxis=dict(title="Optimisation Run", tickangle=0 if len(ordered) <= 8 else -25, automargin=True),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig

