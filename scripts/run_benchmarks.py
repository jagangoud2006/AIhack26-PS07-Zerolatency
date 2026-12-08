"""Reproducible CPU benchmark runner for RouteOpt AI (Phase 2 & Phase 3)."""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import networkx as nx
import ortools
import osmnx as ox

from database.db import DatabaseManager
from src.baseline import solve_nearest_neighbour_baseline
from src.config import DEFAULT_DEPOT, DOCS_DIR
from src.data_loader import DEFAULT_DEMO_VEHICLES, generate_kurnool_orders, seed_database_if_empty
from src.distance_matrix import build_distance_and_time_matrix
from src.optimizer import solve_cvrptw_ortools
from src.report_generator import (
    generate_analytics_report_pdf,
    generate_manifest_csv_bytes,
    generate_manifest_pdf_bytes,
)
from src.road_network import get_road_network
from src.route_manager import RouteManager, validate_and_compare_solutions
from src.urgent_orders import handle_urgent_order_reoptimisation


def run_all_benchmarks(output_path: Path | None = None) -> dict:
    """Execute 10/20/50/100 stop benchmarks (full + same-served-set), urgent re-opt, and export tests."""
    out_file = output_path or (DOCS_DIR / "benchmark_results.json")
    t_graph0 = time.perf_counter()
    _, graph_meta = get_road_network(filename="kurnool_drive.graphml", download_if_missing=False)
    graph_load_sec = round(time.perf_counter() - t_graph0, 4)

    vehicles = [dict(v) for v in DEFAULT_DEMO_VEHICLES]
    scale_results = []

    for n in (10, 20, 50, 100):
        orders = generate_kurnool_orders(count=n, seed=2026)

        t_m0 = time.perf_counter()
        mb_cold = build_distance_and_time_matrix(
            depot=DEFAULT_DEPOT,
            orders=orders,
            speed_kmh=28.0,
            use_disk_cache=False,
        )
        mat_cold_sec = round(time.perf_counter() - t_m0, 4)

        # Ensure cache populated, then time cache hit
        build_distance_and_time_matrix(depot=DEFAULT_DEPOT, orders=orders, speed_kmh=28.0, use_disk_cache=True)
        t_m1 = time.perf_counter()
        build_distance_and_time_matrix(depot=DEFAULT_DEPOT, orders=orders, speed_kmh=28.0, use_disk_cache=True)
        mat_cached_sec = round(time.perf_counter() - t_m1, 4)

        base = solve_nearest_neighbour_baseline(
            depot=DEFAULT_DEPOT,
            orders=orders,
            vehicles=vehicles,
            distance_matrix_m=mb_cold["distance_matrix_m"],
            speed_kmh=28.0,
            return_to_depot=True,
            reachability_matrix=mb_cold["reachability_matrix"],
        )
        opt = solve_cvrptw_ortools(
            depot=DEFAULT_DEPOT,
            orders=orders,
            vehicles=vehicles,
            distance_matrix_m=mb_cold["distance_matrix_m"],
            time_matrix_min=mb_cold["time_matrix_min"],
            speed_kmh=28.0,
            time_limit_sec=10,
            return_to_depot=True,
            allow_order_dropping=True,
            reachability_matrix=mb_cold["reachability_matrix"],
        )
        comp = validate_and_compare_solutions(base, opt, orders)
        raw_saved_km = round(base["total_distance_km"] - opt["total_distance_km"], 3)
        raw_saved_pct = (
            round((raw_saved_km / base["total_distance_km"]) * 100.0, 2)
            if base["total_distance_km"] > 0
            else 0.0
        )

        # Fair same-served-set evaluation when baseline vs OR-Tools served sets differ
        same_set_eval = None
        common_ids = set(comp["common_served_orders"])
        if not comp["comparable"] and common_ids:
            common_orders = [o for o in orders if o["order_id"] in common_ids]
            mb_common = build_distance_and_time_matrix(
                depot=DEFAULT_DEPOT,
                orders=common_orders,
                speed_kmh=28.0,
                use_disk_cache=True,
            )
            base_common = solve_nearest_neighbour_baseline(
                depot=DEFAULT_DEPOT,
                orders=common_orders,
                vehicles=vehicles,
                distance_matrix_m=mb_common["distance_matrix_m"],
                speed_kmh=28.0,
                return_to_depot=True,
                reachability_matrix=mb_common["reachability_matrix"],
            )
            opt_common = solve_cvrptw_ortools(
                depot=DEFAULT_DEPOT,
                orders=common_orders,
                vehicles=vehicles,
                distance_matrix_m=mb_common["distance_matrix_m"],
                time_matrix_min=mb_common["time_matrix_min"],
                speed_kmh=28.0,
                time_limit_sec=10,
                return_to_depot=True,
                allow_order_dropping=True,
                reachability_matrix=mb_common["reachability_matrix"],
            )
            common_comp = validate_and_compare_solutions(base_common, opt_common, common_orders)
            same_set_eval = {
                "order_count": len(common_orders),
                "baseline_assigned": base_common["assigned_orders"],
                "optimised_assigned": opt_common["assigned_orders"],
                "comparable": common_comp["comparable"],
                "baseline_distance_km": base_common["total_distance_km"],
                "optimised_distance_km": opt_common["total_distance_km"],
                "distance_saved_km": common_comp["distance_saved_km"],
                "improvement_pct": common_comp["distance_saved_pct"],
                "baseline_vehicles": base_common["vehicles_used"],
                "optimised_vehicles": opt_common["vehicles_used"],
                "solver_time_sec": opt_common["execution_time_sec"],
            }

        scale_results.append(
            {
                "stops": n,
                "matrix_uncached_sec": mat_cold_sec,
                "matrix_cached_sec": mat_cached_sec,
                "baseline_distance_km": base["total_distance_km"],
                "baseline_vehicles": base["vehicles_used"],
                "baseline_assigned": base["assigned_orders"],
                "baseline_unassigned": base["unassigned_count"],
                "baseline_time_sec": base["execution_time_sec"],
                "baseline_on_time_pct": base["on_time_pct"],
                "optimised_distance_km": opt["total_distance_km"],
                "optimised_vehicles": opt["vehicles_used"],
                "optimised_assigned": opt["assigned_orders"],
                "optimised_unassigned": opt["unassigned_count"],
                "solver_time_sec": opt["execution_time_sec"],
                "optimised_on_time_pct": opt["on_time_pct"],
                "solver_status": opt["solver_status"],
                "verification_passed": opt["verification_passed"],
                "total_time_uncached_sec": round(mat_cold_sec + base["execution_time_sec"] + opt["execution_time_sec"], 4),
                "total_time_cached_sec": round(mat_cached_sec + base["execution_time_sec"] + opt["execution_time_sec"], 4),
                "distance_saved_km": raw_saved_km,
                "improvement_pct": raw_saved_pct,
                "same_order_set_comparable": comp["comparable"],
                "comparison_note": comp["comparison_note"],
                "same_served_set": same_set_eval,
            }
        )

    # Urgent-order & PDF/CSV export benchmarks in isolated temporary database
    with tempfile.TemporaryDirectory() as td:
        db = DatabaseManager(Path(td) / "bench.db")
        seed_database_if_empty(db, order_count=20)
        rm = RouteManager(db)
        orders_20 = rm.order_mgr.list_orders()[:20]
        vehs_4 = rm.fleet_mgr.list_vehicles()[:4]
        base_run = rm.run_optimisation(orders_20, vehs_4, speed_kmh=28.0, time_limit_sec=5, persist=True)
        first_oid = base_run["routes"][0]["stops"][0]["order_id"]
        rm.update_assignment_status(base_run["run_id"], first_oid, "Delivered")

        t_u0 = time.perf_counter()
        urg = handle_urgent_order_reoptimisation(
            db,
            {
                "order_id": "ORD-URG-BENCH",
                "customer_name": "Kurnool Clinic",
                "customer_address": "Rajvihar Circle, Kurnool, AP",
                "latitude": 15.8292,
                "longitude": 78.0365,
                "demand": 6.0,
                "earliest_time": "11:00",
                "latest_time": "14:00",
                "service_duration_min": 5,
                "priority": "Urgent",
            },
            base_run=rm.get_latest_run(),
            sim_time_str="10:15",
        )
        urg_sec = round(time.perf_counter() - t_u0, 4)

        t_r0 = time.perf_counter()
        pdf_m = generate_manifest_pdf_bytes(
            base_run["routes"][0], depot_name=DEFAULT_DEPOT["name"], run_id=base_run["run_id"]
        )
        csv_m = generate_manifest_csv_bytes(base_run["routes"][0], depot_name=DEFAULT_DEPOT["name"])
        pdf_a = generate_analytics_report_pdf(base_run, base_run["routes"])
        export_sec = round(time.perf_counter() - t_r0, 4)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "environment": {
            "os": platform.platform(),
            "processor": platform.processor(),
            "cpu_cores": os.cpu_count(),
            "python_version": platform.python_version(),
            "ortools_version": ortools.__version__,
            "osmnx_version": ox.__version__,
            "networkx_version": nx.__version__,
        },
        "road_network": {
            "filename": "kurnool_drive.graphml",
            "nodes": graph_meta.get("nodes"),
            "edges": graph_meta.get("edges"),
            "graph_load_sec": graph_load_sec,
            "methodology": "access_offset_haversine_plus_osm_shortest_path_v2",
        },
        "config": {
            "dataset": "Synthetic Kurnool Demo Orders (seed=2026 / data/orders.csv)",
            "depot": DEFAULT_DEPOT["id"],
            "vehicles_count": len(vehicles),
            "speed_kmh": 28.0,
            "solver_time_limit_sec": 10,
            "return_to_depot": True,
        },
        "scale_benchmarks": scale_results,
        "urgent_order_benchmark": {
            "base_orders": 20,
            "vehicles_available": 4,
            "sim_time": "10:15",
            "assigned": urg["assigned"],
            "assigned_vehicle_id": urg["assigned_vehicle_id"],
            "urgent_stop_eta": urg["urgent_stop_eta"],
            "preserved_completed_count": urg["preserved_completed_count"],
            "previous_distance_km": urg["previous_distance_km"],
            "new_distance_km": urg["new_distance_km"],
            "additional_distance_km": urg["additional_distance_km"],
            "execution_sec": urg_sec,
        },
        "export_benchmark": {
            "manifest_pdf_bytes": len(pdf_m),
            "manifest_csv_bytes": len(csv_m),
            "analytics_pdf_bytes": len(pdf_a),
            "execution_sec": export_sec,
        },
    }
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_all_benchmarks()
    print("Saved benchmark results to docs/benchmark_results.json")
    for row in res["scale_benchmarks"]:
        print(
            f"{row['stops']} stops: base={row['baseline_distance_km']} km ({row['baseline_assigned']}/{row['stops']}), "
            f"opt={row['optimised_distance_km']} km ({row['optimised_assigned']}/{row['stops']}), "
            f"saved={row['improvement_pct']}%, solver={row['solver_time_sec']}s, total_uncached={row['total_time_uncached_sec']}s"
        )
        if row.get("same_served_set"):
            ss = row["same_served_set"]
            print(
                f"   -> Same-served-set ({ss['order_count']} orders): base={ss['baseline_distance_km']} km, "
                f"opt={ss['optimised_distance_km']} km, saved={ss['distance_saved_km']} km ({ss['improvement_pct']}%)"
            )
    print("Urgent:", res["urgent_order_benchmark"])
    print("Exports:", res["export_benchmark"])

