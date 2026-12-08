"""Tests for ReportLab PDF and Pandas CSV driver manifest & analytics report generation."""

from __future__ import annotations

from src.config import DEFAULT_DEPOT
from src.data_loader import DEFAULT_DEMO_VEHICLES, generate_kurnool_orders
from src.distance_matrix import build_distance_and_time_matrix
from src.optimizer import solve_cvrptw_ortools
from src.report_generator import (
    generate_analytics_report_pdf,
    generate_manifest_csv_bytes,
    generate_manifest_pdf_bytes,
)


def test_pdf_and_csv_manifest_generation():
    orders = generate_kurnool_orders(count=12, seed=2026)
    vehicles = [dict(v) for v in DEFAULT_DEMO_VEHICLES[:3]]
    matrix = build_distance_and_time_matrix(DEFAULT_DEPOT, orders, use_disk_cache=True)
    opt = solve_cvrptw_ortools(
        DEFAULT_DEPOT, orders, vehicles, matrix["distance_matrix_m"], matrix["time_matrix_min"], time_limit_sec=5
    )
    assert opt["routes"]
    first_route = opt["routes"][0]

    pdf_bytes = generate_manifest_pdf_bytes(first_route, depot_name=DEFAULT_DEPOT["name"], run_id="RUN-TEST")
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500

    csv_bytes = generate_manifest_csv_bytes(first_route, depot_name=DEFAULT_DEPOT["name"])
    csv_text = csv_bytes.decode("utf-8")
    assert "Order ID" in csv_text
    assert first_route["vehicle_id"] in csv_text

    summary = {
        "run_id": "RUN-TEST",
        "solver_status": opt["solver_status"],
        "distance_mode": "road_network",
        "assigned_orders": opt["assigned_orders"],
        "total_orders": len(orders),
        "vehicles_used": opt["vehicles_used"],
        "baseline_distance_km": opt["total_distance_km"] * 1.25,
        "optimised_distance_km": opt["total_distance_km"],
        "distance_saved_km": opt["total_distance_km"] * 0.25,
        "distance_saved_pct": 20.0,
        "optimised_on_time_pct": opt["on_time_pct"],
        "solver_exec_sec": opt["execution_time_sec"],
    }
    rep_pdf = generate_analytics_report_pdf(summary, opt["routes"])
    assert rep_pdf.startswith(b"%PDF")

