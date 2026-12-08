# RouteOpt AI — Test & Performance Benchmark Report

**Project:** RouteOpt AI (Internal AI Hackathon 2026 | PS-07 | Theme 2 – Retail & Supply Chain)  
**Test Environment:** Windows (CPU-only), Python 3.13.5, Google OR-Tools 9.15.6755, OSMnx 2.2.0, NetworkX 3.7, Pytest 9.2.0  
**Road Network:** Cached OpenStreetMap Kurnool drive graph (`data/road_network/kurnool_drive.graphml` — **8,873 nodes**, **24,955 edges**)  
**Configured Speed Assumption:** 28.0 km/h urban road speed

---

## 1. Automated Pytest Suite Results

Command executed: `.\.venv\Scripts\python.exe -m pytest -v`

| Test Module | Test Case | Result |
|---|---|---|
| `tests/test_baseline.py` | `test_baseline_respects_capacity_and_time_windows` | PASSED |
| `tests/test_distance_matrix.py` | `test_road_network_matrix_uses_kurnool_cache` | PASSED |
| `tests/test_distance_matrix.py` | `test_unreachable_out_of_region_order_flagged` | PASSED |
| `tests/test_distance_matrix.py` | `test_missing_graph_triggers_labeled_haversine_fallback` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_100_stops_under_60s_and_beats_baseline` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_handles_infeasible_empty_fleet` | PASSED |
| `tests/test_orders.py` | `test_order_validation_rejects_bad_inputs` | PASSED |
| `tests/test_orders.py` | `test_order_crud_and_duplicate_detection` | PASSED |
| `tests/test_orders.py` | `test_csv_import_reports_invalid_rows` | PASSED |
| `tests/test_reports.py` | `test_pdf_and_csv_manifest_generation` | PASSED |
| `tests/test_urgent_orders.py` | `test_urgent_order_reoptimisation_preserves_completed_stops` | PASSED |

**Summary:** `11 passed in 47.22s` (0 failures, 0 skipped assertions).

---

## 2. Multi-Scale CPU Benchmark (10, 20, 50, 100 Delivery Stops)

Both algorithms operated on the **exact same OpenStreetMap road-network distance matrix** (`road_network` mode), vehicle capacities, shift constraints, and customer time windows (`solver_time_limit = 10s`):

| Stops ($N$) | Matrix Build (Uncached) | Baseline Dist. (km) | Baseline Vehicles | OR-Tools Dist. (km) | OR-Tools Vehicles | Solver Time (s) | Distance Saved (km) | Distance Saved (%) | On-Time % | Solver Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 10 | 1.638 s | 29.06 | 2 | 25.04 | 1 | 10.02 s | 4.02 km | 13.82% | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |
| 20 | 0.922 s | 43.26 | 2 | 34.06 | 2 | 10.00 s | 9.20 km | 21.26% | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |
| 50 | 2.590 s | 111.73 | 4 | 81.22 | 4 | 10.01 s | 30.51 km | 27.31% | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |
| 100 | 5.745 s | 217.28 | 8 | 121.57 | 6 | 10.01 s | 95.71 km | **44.05%** | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |

### Key Observations
- **100-Stop Performance Target (<60s CPU):** Total 100-stop execution time (uncached Dijkstra matrix `5.75s` + OR-Tools CVRPTW `10.01s`) is **15.76s**, well within the 60-second requirement. Subsequent runs using the cached matrix complete in ~10.03s.
- **Distance Savings Target (>=15% vs Baseline):** Achieved **21.26%** at 20 stops, **27.31%** at 50 stops, and **44.05%** at 100 stops (using 6 vehicles instead of 8). At 10 small stops, savings are 13.82% because sparse stops leave fewer cross-route consolidation opportunities.
- **Constraint Integrity:** Zero capacity violations, zero time-window breaches (`100.0%` on-time across all benchmark scales), and honest reporting of `FEASIBLE (ROUTING_SUCCESS)` rather than falsely claiming `OPTIMAL`.

