# RouteOpt AI — Test & Performance Benchmark Report

**Project:** RouteOpt AI — Smart Last-Mile Delivery Optimisation Platform  
**Problem Statement:** Internal AI Hackathon 2026 | PS-07 (Theme 2 – Retail & Supply Chain)  
**Target Service Region:** Kurnool, Andhra Pradesh, India  
**Authoritative Benchmark Run:** `2026-12-08 16:41:21 UTC` (saved in [docs/benchmark_results.json](benchmark_results.json) via `scripts/run_benchmarks.py`)  
**Dataset Type:** Synthetic demonstration orders (`seed=2026` / `data/orders.csv`) over a real OpenStreetMap Kurnool road network

---

## 1. Executive Summary

RouteOpt AI was evaluated using an automated reproducible benchmark script ([scripts/run_benchmarks.py](../scripts/run_benchmarks.py)) and the full Pytest regression suite (`.\.venv\Scripts\pytest.exe -v`) on CPU-only hardware.

- **100-Stop Performance Target (`< 60 s` CPU):** Verified. On 100 Kurnool delivery stops across 8 heterogeneous vehicles, OR-Tools CVRPTW solved in **`10.0098 s`**, with total end-to-end execution time (uncached Dijkstra matrix `5.6031 s` + Baseline `0.0851 s` + Solver `10.0098 s`) of **`15.6980 s`** (`10.1541 s` with cached matrix).
- **Distance Savings Target (`>= 15%` vs Baseline):** Verified on 20, 50, and 100 stops (**`19.29%`**, **`25.39%`**, and **`41.62%`** full-workload / **`43.50%`** on the fair 98-order identical served set). On small 10-stop problems, improvement is **`13.41%`** (below 15% due to fewer route-consolidation shortcuts).
- **Urgent Re-Optimisation & Exports:** Verified atomic urgent-order re-optimisation preserving completed stops (`10.9462 s`), plus ReportLab PDF (`178,897` / `2,932` bytes) and CSV (`2,853` bytes) generation (`0.2108 s`).
- **Automated Test Suite:** Verified **45 passed, 0 failed, 0 skipped** across 14 test modules.

---

## 2. Testing Environment

| Component | Measured Value |
|---|---|
| **OS** | `Windows-11-10.0.26300-SP0` |
| **Processor** | `AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD` (`16` logical cores, CPU-only) |
| **Python** | `3.13.5` (`.venv`) |
| **Google OR-Tools** | `9.15.6755` (`PATH_CHEAPEST_ARC` + `GUIDED_LOCAL_SEARCH`, `time_limit_sec = 10`) |
| **Geospatial / Graph** | `OSMnx 2.2.0`, `NetworkX 3.7` |
| **Road Network File** | `data/road_network/kurnool_drive.graphml` (`8,873` nodes, `24,955` directed edges, cached `2026-12-08 05:40:16 UTC`, load `1.1626 s`) |
| **Distance Methodology** | `access_offset_haversine_plus_osm_shortest_path_v2` (`origin_snap_m + OSM shortest_path_m + dest_snap_m`) |
| **Fleet & Speed** | 8 vehicles (`DEFAULT_DEMO_VEHICLES`, `WH-KNL-01`, `120–500 kg` capacity), `28.0 km/h`, `return_to_depot = True` |

---

## 3. Benchmark Methodology

Both **Nearest-Neighbour Baseline** ([src/baseline.py](../src/baseline.py)) and **Google OR-Tools CVRPTW** ([src/optimizer.py](../src/optimizer.py)) received identical:
1. Delivery orders (`generate_kurnool_orders(count=N, seed=2026)`, verified identical to `data/orders.csv[:N]`).
2. Depot (`WH-KNL-01` at `15.8281, 78.0373`), vehicle fleet (`8` vehicles), capacities, shift windows, and `return_to_depot = True`.
3. Road-network distance, travel-time, and reachability matrices built by `build_distance_and_time_matrix()`.
4. Feasibility constraints (`evaluate_route_schedule()` and `verify_solution_feasibility()`).

Formulas:
- $\text{Distance Saved} = \text{Baseline Distance} - \text{Optimised Distance}$
- $\text{Improvement (\%)} = \frac{\text{Distance Saved}}{\text{Baseline Distance}} \times 100$
- $\text{On-Time Delivery (\%)} = \frac{\text{On-Time Deliveries}}{\text{Assigned Orders}} \times 100$

Where Baseline could not assign all 100 orders (`98/100`), **both** the full-workload comparison (`98` vs `100` served) and an independent **fair same-served-set** re-solve over the identical `98` served orders are reported.

---

## 4. Comparison Tables (`10`, `20`, `50`, `100` Stops)

Command executed: `.\.venv\Scripts\python.exe scripts/run_benchmarks.py`

### 4.1 Full-Workload Comparison

| Total Stops | Baseline Dist / Veh / Asg (Unasg) | OR-Tools Dist / Veh / Asg (Unasg) | Distance Saved | Improvement (%) | Solver Time (s) | Uncached Matrix / Total Time (s) | Cached Matrix / Total Time (s) | On-Time % | Feasibility |
|---:|---|---|---:|---:|---:|---|---|---:|---|
| **10** | 30.750 km · 2 veh · 10/10 (0) | 26.625 km · 1 veh · 10/10 (0) | 4.125 km | **13.41%** | 10.0499 s | 0.7100 s / **10.7611 s** | 0.0445 s / **10.0956 s** | 100.0% | Passed (`FEASIBLE`) |
| **20** | 47.672 km · 2 veh · 20/20 (0) | 38.474 km · 2 veh · 20/20 (0) | 9.198 km | **19.29%** | 10.0038 s | 1.2455 s / **11.2524 s** | 0.0459 s / **10.0528 s** | 100.0% | Passed (`FEASIBLE`) |
| **50** | 121.503 km · 4 veh · 50/50 (0) | 90.650 km · 3 veh · 50/50 (0) | 30.853 km | **25.39%** | 10.0047 s | 2.9020 s / **12.9312 s** | 0.0548 s / **10.0840 s** | 100.0% | Passed (`FEASIBLE`) |
| **100** | **235.430 km · 8 veh · 98/100 (2)** | **137.450 km · 7 veh · 100/100 (0)** | **97.980 km** | **41.62%** | 10.0098 s | 5.6031 s / **15.6980 s** | 0.0592 s / **10.1541 s** | 100.0% | Passed (`FEASIBLE`) |

### 4.2 Fair Same-Served-Set Comparison (`N = 100` -> `98` Common Orders)

Because Nearest-Neighbour dropped 2 orders on `N = 100`, OR-Tools was also evaluated strictly on the identical **98** orders served by Baseline (`same_served_set` in [docs/benchmark_results.json](benchmark_results.json)):

| Dataset Subset | Baseline Distance (Veh) | OR-Tools Distance (Veh) | Distance Saved (km) | Fair Improvement (%) | Solver Time | On-Time % |
|---|---:|---:|---:|---:|---:|---:|
| **98 Identical Orders** (`100` minus `2` unserved by baseline) | 235.430 km (8 veh) | **133.010 km** (6 veh) | **102.420 km** | **43.50%** | 10.0084 s | 100.0% |

---

## 5. Performance Analysis (Distance & Execution Time Distinction)

- **Distance Reduction Analysis:** Savings grow steadily with stop density (`13.41%` -> `19.29%` -> `25.39%` -> `41.62%` / `43.50%` fair) as OR-Tools clusters spatially proximate stops across tighter time windows and drops redundant vehicles (`8 -> 7` vehicles at 100 full stops, `8 -> 6` on the 98-order set).
- **Solver Time vs End-to-End Execution Time:** OR-Tools search is bounded at `time_limit_sec = 10` (`~10.00–10.05 s`). Uncached NetworkX Dijkstra matrix builds add `0.71 s` (`10` stops) to `5.60 s` (`100` stops), yielding **`15.70 s` total uncached CPU time** (`10.15 s` when cached) — comfortably below the 60-second hackathon ceiling.
- **Test Suite Time vs Benchmark Time:** Running the entire 45+ test Pytest suite (which creates isolated SQLite DBs, launches Streamlit `AppTest` sessions, and runs multiple solver checks) takes ~`2.5–3 min`, whereas a single 100-stop production optimisation runs in **`10.15–15.09 s`**.

```mermaid
xychart-beta
    title "Baseline vs OR-Tools Route Distance (km)"
    x-axis ["10 Stops", "20 Stops", "50 Stops", "100 Stops (Full)", "98 Stops (Same Set)"]
    y-axis "Distance (km)" 0 --> 250
    bar [30.75, 47.67, 121.50, 235.43, 235.43]
    bar [26.63, 38.47, 90.65, 137.45, 133.01]
```

---

## 6. Constraint Feasibility

Across all `10`, `20`, `50`, `100`, and `98`-order benchmark runs:
- `verify_solution_feasibility()` passed (`True`) with **0 capacity violations**, **0 time-window violations** (`100.0%` on-time), **0 vehicle shift violations**, **0 unreachable legs**, and **0 duplicate order assignments**.

---

## 7. Urgent-Order Re-Optimisation Benchmark

Executed in an isolated temporary SQLite database (`20` base orders, `4` vehicles, 1 early stop pre-marked `Delivered`, simulated clock `10:15 AM`, inserting urgent order `ORD-URG-BENCH`):

| Metric | Measured Result (`docs/benchmark_results.json`) |
|---|---|
| **Assigned / Rolled Back** | `assigned = True` (atomic commit succeeded) |
| **Assigned Vehicle / ETA** | `VEH-KNL-03` · ETA **`13:24`** (`01:24 PM`) |
| **Completed Stops Locked** | `1` completed stop preserved untouched |
| **Distance Before -> After** | `55.892 km -> 171.713 km` (note: base 20-order run served subset under 4-veh `5 s` limit before re-opt pulled unassigned orders) |
| **End-to-End Execution Time** | **`10.9462 s`** (matrix build + OR-Tools + SQLite transaction) |

*(Note: Earlier ad-hoc CLI checks on slightly different temp order slices or solver timings ran in `6.425 s`–`9.845 s`; [docs/benchmark_results.json](benchmark_results.json) is the canonical recorded run.)*

---

## 8. PDF / CSV Export Benchmark

Measured from [scripts/run_benchmarks.py](../scripts/run_benchmarks.py):
- **Driver Manifest PDF (`generate_manifest_pdf_bytes`)**: `178,897` bytes (includes embedded `512×512` `assets/logo.png` and full stop schedule)
- **Driver Manifest CSV (`generate_manifest_csv_bytes`)**: `2,853` bytes
- **Summary Analytics PDF (`generate_analytics_report_pdf`)**: `2,932` bytes
- **Combined Export Generation Time**: **`0.2108 s`**

*(Note: File byte sizes vary slightly by route stop count and whether `assets/logo.png` is the updated transparent Z-logo (`~179 KB` PDF) vs the legacy `2 KB` icon (`~4.2 KB` PDF).)*

---

## 9. Automated Pytest Suite Results

- **Command:** `.\.venv\Scripts\pytest.exe -v`
- **Result:** **45 passed, 0 failed, 0 skipped** across all **14 test modules** (covering Baseline, OR-Tools, Dijkstra Distance Matrix, ETA & Tracking Clock Progression, Urgent Orders, Fleet, Drivers, Warehouses, Orders, Reports, UI Forms, Time Utils, Dashboard/Tracking/Logo UI, and Container Config).

---

## 10. Historical Benchmark Reconciliation

| Scale | Historical Value | Current Verified Result (`v2`) | Root Cause of Difference |
|---|---:|---:|---|
| **10 stops** | `13.41%` | **`13.41%`** | Exact match (`30.750 km -> 26.625 km`). |
| **20 stops** | `19.29%` | **`19.29%`** | Exact match (`47.672 km -> 38.474 km`). |
| **50 stops** | `31.75%` *(older ref)* | **`25.39%`** | Both `generate_kurnool_orders(50, seed=2026)` and `data/orders.csv[:50]` yield `121.503 -> 90.650 km` (`25.39%`). `31.75%` originated from an earlier pre-audit solver/distance configuration without `v2` node-snap access offsets. |
| **100 stops** | `44.05%` *(README / DB `RUN-20261208-111116-2BCA`)* | **`41.62%`** *(full)* / **`43.50%`** *(98-set)* | SQLite audit confirmed `RUN-20261208-111116-2BCA` (`217.283 -> 121.570 km`, `44.05%`, `6` vs `8` veh) had `distance_methodology: None` (run before `access_offset_haversine_plus_osm_shortest_path_v2` snap offsets were added). Preserved in DB and documented transparently. |

---

## 11. Limitations

1. Operational orders, drivers, vehicles, and warehouses are **synthetic demonstration datasets** (`seed=2026` / `data/orders.csv`), while the underlying road graph is real OpenStreetMap data.
2. **10-stop batch improvement (`13.41%`)** is below the 15% savings target because small dispersed stop counts leave fewer multi-vehicle routing efficiencies.
3. Live route tracking is **simulated** from cached road schedules and fixed `28.0 km/h` average speed (no live GPS hardware connected).
4. Pure-Python NetworkX Dijkstra matrix construction scales slower at high batch sizes (`~77 s` at `500` stops and `~127 s` at `1,000` stops under `tracemalloc`).

---

## 12. Final Conclusion

RouteOpt AI satisfies its PS-07 hackathon benchmarks reproducibly on CPU-only hardware: solving **100 real-road deliveries in `15.70 s` end-to-end (`10.01 s` solver, `10.15 s` cached)**, delivering **19.29%–43.50% distance reduction** across 20–100 stops with **100% on-time constraint compliance**, handling dynamic mid-shift urgent orders atomically, and exporting driver PDF/CSV manifests in under 0.3 seconds.
