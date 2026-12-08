# RouteOpt AI — Test & Performance Benchmark Report

**Project:** RouteOpt AI (Internal AI Hackathon 2026 | PS-07 | Theme 2 – Retail & Supply Chain)  
**Test Environment:** Windows (CPU-only), Python 3.13.5, Google OR-Tools 9.15.6755, OSMnx 2.2.0, NetworkX 3.7, Pytest 9.2.0  
**Road Network:** Cached OpenStreetMap Kurnool drive graph (`data/road_network/kurnool_drive.graphml` — **8,873 nodes**, **24,955 edges**)  
**Distance Methodology:** `access_offset_haversine_plus_osm_shortest_path_v2` (origin snap offset + NetworkX OSM road path + destination snap offset)  
**Configured Speed Assumption:** 28.0 km/h urban road speed

---

## 1. Automated Pytest Suite Results

Command executed: `.\.venv\Scripts\python.exe -m pytest -v`

| Test Module | Test Case | Result |
|---|---|---|
| `tests/test_baseline.py` | `test_baseline_respects_capacity_and_time_windows` | PASSED |
| `tests/test_baseline.py` | `test_fair_comparison_scenarios` | PASSED |
| `tests/test_distance_matrix.py` | `test_road_network_matrix_uses_kurnool_cache_and_snap_distances` | PASSED |
| `tests/test_distance_matrix.py` | `test_same_snapped_node_avoids_double_counting` | PASSED |
| `tests/test_distance_matrix.py` | `test_unreachable_and_invalid_coordinates_flagged` | PASSED |
| `tests/test_distance_matrix.py` | `test_matrix_cache_reuse_and_invalidation` | PASSED |
| `tests/test_distance_matrix.py` | `test_missing_graph_triggers_labeled_haversine_fallback` | PASSED |
| `tests/test_eta.py` | `test_arrival_before_earliest_computes_waiting_and_service_start` | PASSED |
| `tests/test_eta.py` | `test_arrival_exact_and_within_window` | PASSED |
| `tests/test_eta.py` | `test_arrival_after_latest_and_shift_violation` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_single_vehicle_and_return_to_depot_toggle` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_capacity_and_time_window_violations` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_never_routes_unreachable_order` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_100_stops_under_60s_and_beats_baseline` | PASSED |
| `tests/test_optimizer.py` | `test_ortools_handles_infeasible_empty_fleet` | PASSED |
| `tests/test_orders.py` | `test_order_validation_rejects_bad_inputs` | PASSED |
| `tests/test_orders.py` | `test_order_crud_and_duplicate_detection` | PASSED |
| `tests/test_orders.py` | `test_csv_import_reports_invalid_rows` | PASSED |
| `tests/test_reports.py` | `test_pdf_and_csv_manifest_generation` | PASSED |
| `tests/test_urgent_orders.py` | `test_urgent_order_preserves_completed_and_committed_travelling_stops` | PASSED |
| `tests/test_urgent_orders.py` | `test_infeasible_urgent_order_does_not_corrupt_database` | PASSED |
| `tests/test_urgent_orders.py` | `test_urgent_db_transaction_rolls_back_on_sql_error` | PASSED |

**Summary:** `22 passed in 95.91s` (0 failures, 0 skipped assertions).

---

## 2. Multi-Scale CPU Benchmark (10, 20, 50, 100 Delivery Stops)

Both algorithms operated on the **exact same OpenStreetMap road-network distance + access-offset matrix** (`road_network` mode), explicit boolean reachability matrix, vehicle capacities, shift constraints, and customer time windows (`solver_time_limit = 10s`):

| Stops ($N$) | Matrix Build (Uncached) | Baseline Dist. (km) | Baseline Vehicles | OR-Tools Dist. (km) | OR-Tools Vehicles | Solver Time (s) | Distance Saved (km) | Distance Saved (%) | On-Time % | Solver Status |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 10 | 2.494 s | 30.75 | 2 | 26.62 | 1 | 10.03 s | 4.12 km | 13.41% | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |
| 20 | 1.403 s | 47.67 | 2 | 38.47 | 2 | 10.00 s | 9.20 km | 19.29% | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |
| 50 | 2.894 s | 121.50 | 4 | 90.65 | 3 | 10.00 s | 30.85 km | 25.39% | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |
| 100 | 5.046 s | 235.43 | 8 | 137.45 | 7 | 10.02 s | 97.98 km | **41.62%** | 100.0% | `FEASIBLE (ROUTING_SUCCESS)` |

### Key Observations
- **100-Stop Performance Target (<60s CPU):** Total 100-stop execution time (uncached Dijkstra matrix `5.05s` + OR-Tools CVRPTW `10.02s`) is **15.07s**, well within the 60-second CPU target.
- **Distance Savings Target (>=15% vs Baseline):** Achieved **19.29%** at 20 stops, **25.39%** at 50 stops, and **41.62%** at 100 stops (using 7 vehicles instead of 8).
- **Constraint & Verification Integrity:** Independent post-solve verification (`verify_solution_feasibility`) passed with zero capacity violations, zero unreachable arcs, and **100.0%** on-time delivery across all 4 benchmark scales.
