"""Generate the 5-slide RouteOpt AI Hackathon Presentation PDF (16:9 widescreen) via ReportLab."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle

SLIDE_W = 13.333 * inch
SLIDE_H = 7.5 * inch

NAVY = colors.HexColor("#172A35")
TEAL = colors.HexColor("#167D75")
AMBER = colors.HexColor("#E6A04B")
BG = colors.HexColor("#F5F6F2")
CARD = colors.HexColor("#FFFFFF")
BORDER = colors.HexColor("#D8E0E3")
TEXT_MAIN = colors.HexColor("#202B33")
TEXT_MUTED = colors.HexColor("#5C6B75")
GREEN = colors.HexColor("#24845D")


def _draw_chrome(c: canvas.Canvas, slide_num: int, title: str, subtitle: str) -> None:
    """Draw consistent dark-navy header bar, brand logo, and footer."""
    c.setFillColor(BG)
    c.rect(0, 0, SLIDE_W, SLIDE_H, stroke=0, fill=1)

    # Top header bar
    c.setFillColor(NAVY)
    c.rect(0, SLIDE_H - 1.08 * inch, SLIDE_W, 1.08 * inch, stroke=0, fill=1)

    # Teal accent line under header
    c.setFillColor(TEAL)
    c.rect(0, SLIDE_H - 1.13 * inch, SLIDE_W, 0.05 * inch, stroke=0, fill=1)

    # Z-logo inside crisp white rounded pill
    logo_path = BASE_DIR / "assets" / "logo.png"
    if logo_path.exists():
        c.setFillColor(colors.white)
        c.roundRect(0.45 * inch, SLIDE_H - 0.90 * inch, 0.68 * inch, 0.68 * inch, 8, stroke=0, fill=1)
        c.drawImage(
            str(logo_path),
            0.50 * inch,
            SLIDE_H - 0.85 * inch,
            width=0.58 * inch,
            height=0.58 * inch,
            mask="auto",
            preserveAspectRatio=True,
        )

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 21)
    c.drawString(1.30 * inch, SLIDE_H - 0.50 * inch, title)
    c.setFillColor(colors.HexColor("#A9BCC7"))
    c.setFont("Helvetica", 11)
    c.drawString(1.30 * inch, SLIDE_H - 0.80 * inch, subtitle)

    # Footer
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.8)
    c.line(0.45 * inch, 0.45 * inch, SLIDE_W - 0.45 * inch, 0.45 * inch)
    c.setFillColor(TEXT_MUTED)
    c.setFont("Helvetica", 9.5)
    c.drawString(
        0.45 * inch,
        0.22 * inch,
        "RouteOpt AI  |  Internal AI Hackathon 2026 (PS-07: Retail & Supply Chain)  |  Kurnool, AP",
    )
    c.drawRightString(SLIDE_W - 0.45 * inch, 0.22 * inch, f"Slide {slide_num} / 5")


def _draw_card(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    accent: colors.Color = TEAL,
    title: str = "",
) -> None:
    """Draw a clean flat SaaS card with a top accent rule."""
    c.setFillColor(CARD)
    c.setStrokeColor(BORDER)
    c.setLineWidth(1.0)
    c.roundRect(x, y, w, h, 6, stroke=1, fill=1)
    c.setFillColor(accent)
    c.rect(x, y + h - 0.06 * inch, w, 0.06 * inch, stroke=0, fill=1)
    if title:
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(x + 0.22 * inch, y + h - 0.34 * inch, title)


def _draw_bullets(c: canvas.Canvas, x: float, top_y: float, max_w: float, items: list[str], font_size: int = 11, leading: int = 15) -> None:
    style = ParagraphStyle(
        "SlideBullet",
        fontName="Helvetica",
        fontSize=font_size,
        leading=leading,
        textColor=TEXT_MAIN,
    )
    y = top_y
    for item in items:
        p = Paragraph(f"<b>&bull;</b>  {item}", style)
        _, h = p.wrap(max_w, 3 * inch)
        p.drawOn(c, x, y - h)
        y -= h + 8


def build_presentation() -> Path:
    bench_path = BASE_DIR / "docs" / "benchmark_results.json"
    bench = json.loads(bench_path.read_text(encoding="utf-8"))
    out_pdf = BASE_DIR / "docs" / "RouteOpt_AI_Hackathon_Presentation.pdf"

    c = canvas.Canvas(str(out_pdf), pagesize=(SLIDE_W, SLIDE_H))
    c.setTitle("RouteOpt AI - Hackathon Presentation (PS-07)")

    # ---------------- SLIDE 1: PROBLEM STATEMENT ----------------
    _draw_chrome(
        c,
        1,
        "RouteOpt AI: Smart Last-Mile Delivery Optimisation",
        "Problem Statement PS-07  |  Theme 2: Retail & Supply Chain  |  Kurnool Dispatch Operations",
    )
    _draw_card(c, 0.45 * inch, 3.35 * inch, 6.05 * inch, 2.75 * inch, AMBER, "Challenges in Conventional Delivery Routing")
    _draw_bullets(
        c,
        0.67 * inch,
        5.52 * inch,
        5.60 * inch,
        [
            "<b>Straight-line planning fails on real roads:</b> Euclidean shortcuts ignore one-way streets, turns, and disconnected road segments.",
            "<b>Manual dispatch misses constraints:</b> Heterogeneous vehicle capacities (120–500 kg), driver shifts, and narrow customer time windows are hard to balance manually.",
            "<b>Mid-shift disruptions:</b> Urgent medical/retail orders arriving mid-day break static delivery plans or risk re-assigning already-delivered stops.",
            "<b>Poor visibility & exports:</b> Dispatchers lack apples-to-apples baseline savings metrics and printable per-driver manifests.",
        ],
    )
    _draw_card(c, 6.80 * inch, 3.35 * inch, 6.08 * inch, 2.75 * inch, TEAL, "Project & Problem Statement Scope (PS-07)")
    _draw_bullets(
        c,
        7.02 * inch,
        5.52 * inch,
        5.62 * inch,
        [
            "<b>Objective:</b> Minimise total delivery road distance and fleet cost while maximising on-time compliance across multi-vehicle routes.",
            "<b>Target Region:</b> Kurnool, Andhra Pradesh using real cached OpenStreetMap topology (8,873 road intersections, 24,955 segments).",
            "<b>Hackathon Targets:</b> 100 stops supported on CPU, solver time &lt; 60 s, &ge; 15% savings vs baseline, dynamic urgent re-optimisation, and PDF/CSV manifests.",
            "<b>Open-Source Stack:</b> Python 3.13, Google OR-Tools, OSMnx/NetworkX, SQLite, Streamlit, Folium &amp; ReportLab.",
        ],
    )
    _draw_card(c, 0.45 * inch, 0.72 * inch, 12.43 * inch, 2.35 * inch, NAVY, "Team & Repository Details (Team: zerolatency)")
    _draw_bullets(
        c,
        0.67 * inch,
        2.50 * inch,
        11.95 * inch,
        [
            "<b>Repository:</b> https://github.com/jagangoud2006/AIhack26-PS07-Zerolatency   |   <b>Track:</b> Internal AI Hackathon 2026 — PS-07",
            "<b>Team Members / Roles:</b> [Add Team Member Names, Roles &amp; Institutional Emails Before Final Submission]",
            "<b>Dataset Note:</b> Geospatial topology is sourced from OpenStreetMap (ODbL); customer orders, vehicles, and drivers are synthetic Kurnool demonstration data.",
        ],
    )
    c.showPage()

    # ---------------- SLIDE 2: PROPOSED SOLUTION ----------------
    _draw_chrome(
        c,
        2,
        "Proposed Solution & System Architecture",
        "End-to-End Decision Support from Road Matrix to Driver Manifests",
    )
    arch_img = BASE_DIR / "docs" / "architecture.png"
    _draw_card(c, 0.45 * inch, 0.72 * inch, 7.85 * inch, 5.40 * inch, TEAL, "System Architecture & Data Flow")
    if arch_img.exists():
        c.drawImage(
            str(arch_img),
            0.60 * inch,
            0.90 * inch,
            width=7.55 * inch,
            height=4.70 * inch,
            preserveAspectRatio=True,
        )
    _draw_card(c, 8.55 * inch, 0.72 * inch, 4.33 * inch, 5.40 * inch, NAVY, "Core Application Modules")
    _draw_bullets(
        c,
        8.75 * inch,
        5.55 * inch,
        3.92 * inch,
        [
            "<b>Data &amp; Fleet (src/order_manager.py, fleet_manager.py, driver_manager.py, warehouse_manager.py):</b> Multi-depot SQLite CRUD, 12h AM/PM windows, CSV import, driver conflict prevention.",
            "<b>Road Engine (src/road_network.py, distance_matrix.py):</b> GraphML loading, nearest-node snapping, SHA-256 matrix cache, unreachable pair detection.",
            "<b>Solvers (src/baseline.py, optimizer.py, eta_calculator.py):</b> Shared schedule evaluator powering baseline, OR-Tools, and live tracking.",
            "<b>Dynamic Urgent (src/urgent_orders.py):</b> Mid-shift re-optimisation locking completed &amp; committed stops with atomic DB rollback.",
            "<b>Outputs (src/analytics.py, report_generator.py):</b> Plotly dashboards, ReportLab PDFs &amp; CSV manifests.",
        ],
        font_size=10,
        leading=14,
    )
    c.showPage()

    # ---------------- SLIDE 3: ALGORITHMS AND TECHNOLOGY ----------------
    _draw_chrome(
        c,
        3,
        "Algorithms, Constraints & Technology Stack",
        "Apples-to-Apples Road-Network Routing with Google OR-Tools CVRPTW",
    )
    _draw_card(c, 0.45 * inch, 3.55 * inch, 6.05 * inch, 2.55 * inch, TEAL, "1. Real Road-Network Matrix & Dijkstra")
    _draw_bullets(
        c,
        0.67 * inch,
        5.54 * inch,
        5.60 * inch,
        [
            "Snaps depot &amp; customer coordinates via <b>ox.nearest_nodes</b> (5,000 m cap).",
            "Runs <b>nx.single_source_dijkstra_path_length</b> per unique road node.",
            "Adds origin/destination access offsets (<b>snap_distances_m</b>) to avoid zero-distance distortion while preventing shared-node double-counting.",
            "Labels disconnected pairs explicitly (<b>UNREACHABLE_DISTANCE_M</b>).",
        ],
        font_size=10,
        leading=14,
    )
    _draw_card(c, 6.80 * inch, 3.55 * inch, 6.08 * inch, 2.55 * inch, AMBER, "2. Nearest-Neighbour Baseline vs OR-Tools CVRPTW")
    _draw_bullets(
        c,
        7.02 * inch,
        5.54 * inch,
        5.62 * inch,
        [
            "<b>Baseline (src/baseline.py):</b> Greedy nearest-feasible insertion enforcing exact same capacity, windows, shift bounds, and reachability.",
            "<b>OR-Tools (src/optimizer.py):</b> RoutingModel with 0.1 kg capacity dimension, 0.1 min time dimension, CP domain pruning (NextVar.RemoveValue), and priority-weighted disjunctions.",
            "<b>Search Metaheuristic:</b> PATH_CHEAPEST_ARC initial solution + GUIDED_LOCAL_SEARCH + post-solve verify_solution_feasibility().",
        ],
        font_size=10,
        leading=14,
    )
    _draw_card(c, 0.45 * inch, 0.72 * inch, 12.43 * inch, 2.55 * inch, NAVY, "Technology Stack & Operational Safeguards")
    _draw_bullets(
        c,
        0.67 * inch,
        2.72 * inch,
        11.95 * inch,
        [
            "<b>UI &amp; Maps:</b> Streamlit 1.68 + Plotly 7.2 + Folium 1.0 (road-following polylines with dashed fallback flags and synced map legends).",
            "<b>Optimisation &amp; Geospatial:</b> Google OR-Tools 9.15.6755 (CPU), OSMnx 2.2.0, NetworkX 3.7, Shapely 2.2.0, GeoPandas 1.2.1.",
            "<b>Persistence, Reports &amp; Testing:</b> SQLite WAL (database/routeopt.db), ReportLab 5.1.3 PDFs, Pandas 3.1.2 CSVs, Pytest 9.2.0 (45/45 passing), Docker/GitHub CI.",
        ],
        font_size=10,
        leading=14,
    )
    c.showPage()

    # ---------------- SLIDE 4: RESULTS AND PERFORMANCE ----------------
    _draw_chrome(
        c,
        4,
        "Verified Benchmark Results & Performance",
        "Measured on Windows CPU (AMD64, 16 cores) | Kurnool OSM Road Graph | 28 km/h | 10 s Solver Limit",
    )
    _draw_card(c, 0.45 * inch, 2.95 * inch, 12.43 * inch, 3.15 * inch, GREEN, "Baseline vs OR-Tools Comparison (10, 20, 50, 100 Stops)")

    table_data = [
        [
            "Stops",
            "Baseline Dist (Asg)",
            "OR-Tools Dist (Asg)",
            "Saved (km)",
            "Improvement (%)",
            "Solver Time",
            "Total Uncached Time",
            "On-Time %",
        ]
    ]
    for r in bench["scale_benchmarks"]:
        table_data.append(
            [
                str(r["stops"]),
                f"{r['baseline_distance_km']:.3f} km ({r['baseline_assigned']}/{r['stops']})",
                f"{r['optimised_distance_km']:.3f} km ({r['optimised_assigned']}/{r['stops']})",
                f"{r['distance_saved_km']:.3f} km",
                f"{r['improvement_pct']:.2f}%",
                f"{r['solver_time_sec']:.2f} s",
                f"{r['total_time_uncached_sec']:.2f} s",
                f"{r['optimised_on_time_pct']:.1f}%",
            ]
        )
    ss_100 = bench["scale_benchmarks"][-1].get("same_served_set")
    if ss_100:
        table_data.append(
            [
                "98 (Same Set)",
                f"{ss_100['baseline_distance_km']:.3f} km (98/98)",
                f"{ss_100['optimised_distance_km']:.3f} km (98/98)",
                f"{ss_100['distance_saved_km']:.3f} km",
                f"{ss_100['improvement_pct']:.2f}%",
                f"{ss_100['solver_time_sec']:.2f} s",
                "Fair Apples-to-Apples",
                "100.0%",
            ]
        )

    tbl = Table(
        table_data,
        colWidths=[1.15 * inch, 1.95 * inch, 1.95 * inch, 1.25 * inch, 1.45 * inch, 1.25 * inch, 1.85 * inch, 1.10 * inch],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.6, BORDER),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, BG]),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E7F4F3")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    tbl.wrapOn(c, 12.0 * inch, 2.4 * inch)
    tbl.drawOn(c, 0.68 * inch, 3.22 * inch)

    _draw_card(c, 0.45 * inch, 0.72 * inch, 12.43 * inch, 1.98 * inch, AMBER, "Verified Benchmark Takeaways & Honest Nuances")
    _draw_bullets(
        c,
        0.67 * inch,
        2.16 * inch,
        11.95 * inch,
        [
            f"<b>100-Stop Target Exceeded:</b> Solver runs in <b>{bench['scale_benchmarks'][-1]['solver_time_sec']:.2f} s</b> (&lt; 60 s target), total uncached end-to-end is <b>{bench['scale_benchmarks'][-1]['total_time_uncached_sec']:.2f} s</b>, serving <b>100/100</b> orders at <b>100% on-time</b> while Nearest-Neighbour left 2 orders unassigned (98/100).",
            "<b>Savings Target (&ge; 15%):</b> Exceeded on 20 stops (<b>19.29%</b>), 50 stops (<b>25.39%</b>), and 100 stops (<b>41.62%</b> full / <b>43.50%</b> same 98-order set). <b>10 stops yields 13.41% (&lt; 15%)</b> due to limited consolidation at small scale.",
            "<b>Historical Context:</b> Legacy pre-v2 run RUN-20261208-111116-2BCA showed 44.05% before origin/destination snap-access offsets (v2) were introduced.",
        ],
        font_size=10,
        leading=13,
    )
    c.showPage()

    # ---------------- SLIDE 5: DEMONSTRATION AND FUTURE SCOPE ----------------
    _draw_chrome(
        c,
        5,
        "Live Demonstration Capabilities & Future Scope",
        "Implemented Hackathon Features Clearly Separated from Production Roadmap",
    )
    _draw_card(c, 0.45 * inch, 0.72 * inch, 6.05 * inch, 5.40 * inch, TEAL, "Implemented & Tested Today")
    _draw_bullets(
        c,
        0.67 * inch,
        5.54 * inch,
        5.60 * inch,
        [
            "<b>Interactive Control Tower &amp; Analytics:</b> 8 KPI cards, clean Run 1..N Distance Comparison tooltips, Fleet Capacity Utilisation, and Status charts.",
            "<b>Multi-Warehouse &amp; Fleet Eligibility:</b> Add/edit depots, sync vehicle origins, manage active drivers, and block duplicate active driver/vehicle assignments.",
            f"<b>Urgent-Order Re-Optimisation:</b> Locks completed &amp; committed stops, evaluates mid-shift positions, and inserts urgent stops atomically in <b>{bench['urgent_order_benchmark']['execution_sec']:.2f} s</b> (or rolls back if infeasible).",
            "<b>Synchronised Simulated Live Tracking:</b> 8:00 AM–7:00 PM slider with arrival/waiting/service completion tracking, idempotent delivery_events, and monotonic DB sync.",
            f"<b>PDF &amp; CSV Manifest Exports + Docker:</b> ReportLab driver manifests &amp; analytics PDFs ({bench['export_benchmark']['execution_sec']:.2f} s), CSV exports, non-root Docker/Compose &amp; GitHub CI (45/45 tests).",
        ],
        font_size=10,
        leading=14,
    )
    _draw_card(c, 6.80 * inch, 0.72 * inch, 6.08 * inch, 5.40 * inch, AMBER, "Future Production Roadmap (Not Yet Implemented)")
    _draw_bullets(
        c,
        7.02 * inch,
        5.54 * inch,
        5.62 * inch,
        [
            "<b>Authentication, RBAC &amp; Audit Trails:</b> Login with hashed credentials, Admin / Fleet Manager / Dispatcher / Driver roles, and user action audit logs.",
            "<b>Real Hardware &amp; Mobile GPS Ingestion:</b> REST/MQTT telemetry endpoint storing live driver coordinates &amp; proof-of-delivery signatures alongside current simulation.",
            "<b>Multi-City Graph &amp; Zone Registry:</b> Dynamic city configuration, city-scoped OpenStreetMap graphs, and multi-region vehicle/order zoning beyond Kurnool.",
            "<b>High-Volume Background Workers &amp; PostgreSQL:</b> Async task queue (Celery/RQ) + PostgreSQL/PostGIS + C++ contraction-hierarchies/OSRM for 500–1,000+ daily stops and multi-user concurrency.",
            "<b>Live Traffic Speed Feeds:</b> Time-dependent edge speeds replacing fixed 28.0 km/h urban assumption.",
        ],
        font_size=10,
        leading=14,
    )
    c.showPage()
    c.save()
    return out_pdf


if __name__ == "__main__":
    pdf_file = build_presentation()
    print("Generated presentation PDF:", pdf_file, "bytes:", pdf_file.stat().st_size)
