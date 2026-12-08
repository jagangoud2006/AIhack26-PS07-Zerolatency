"""Driver manifest PDF (ReportLab) and CSV (Pandas) generation."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.config import ASSETS_DIR, DEFAULT_DEPOT, OUTPUTS_DIR
from src.time_utils import format_time_12h

TEAL = colors.HexColor("#167D75")
NAVY = colors.HexColor("#172A35")
AMBER = colors.HexColor("#E6A04B")
CHARCOAL = colors.HexColor("#202B33")
SLATE = colors.HexColor("#71808A")
BORDER = colors.HexColor("#E3E8E5")
BG_ROW = colors.HexColor("#F5F6F2")


def build_manifest_dataframe(route: dict[str, Any], depot_name: str = DEFAULT_DEPOT["name"]) -> pd.DataFrame:
    """Build a structured Pandas DataFrame for a single vehicle driver manifest."""
    rows = []
    for stop in route.get("stops", []):
        rows.append(
            {
                "Vehicle ID": route["vehicle_id"],
                "Registration": route["registration_number"],
                "Driver Name": route["driver_name"],
                "Driver Contact": route.get("driver_contact", ""),
                "Starting Depot": depot_name,
                "Stop Sequence": stop["stop_sequence"],
                "Order ID": stop["order_id"],
                "Customer Name": stop["customer_name"],
                "Delivery Address": stop["customer_address"],
                "Customer Contact": stop.get("customer_phone", ""),
                "Package Demand (kg)": stop["demand"],
                "Time Window": f"{format_time_12h(stop['earliest_time'])} - {format_time_12h(stop['latest_time'])}",
                "Estimated Arrival": format_time_12h(stop["arrival_time"]),
                "Service Start": format_time_12h(stop.get("service_start_time", stop["arrival_time"])),
                "Estimated Departure": format_time_12h(stop["departure_time"]),
                "Priority": stop["priority"],
                "Leg Distance (km)": stop["leg_distance_km"],
                "Cumulative Distance (km)": stop["cumulative_distance_km"],
                "On Time": "Yes" if stop.get("on_time", True) else "Late",
                "Total Route Distance (km)": route["total_distance_km"],
            }
        )
    return pd.DataFrame(rows)


def generate_manifest_csv_bytes(
    route: dict[str, Any],
    depot_name: str = DEFAULT_DEPOT["name"],
    save_to_outputs: bool = False,
) -> bytes:
    """Generate a UTF-8 CSV driver manifest for a single vehicle."""
    df = build_manifest_dataframe(route, depot_name=depot_name)
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    if save_to_outputs:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = OUTPUTS_DIR / f"manifest_{route['vehicle_id']}.csv"
        out_path.write_bytes(csv_bytes)
    return csv_bytes


def generate_manifest_pdf_bytes(
    route: dict[str, Any],
    depot_name: str = DEFAULT_DEPOT["name"],
    run_id: str = "",
    date_str: str | None = None,
    save_to_outputs: bool = False,
) -> bytes:
    """Generate a professional ReportLab PDF driver manifest for one vehicle."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=f"RouteOpt AI Driver Manifest - {route['vehicle_id']}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ManifestTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        textColor=NAVY,
        spaceAfter=2,
    )
    sub_style = ParagraphStyle(
        "ManifestSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        textColor=SLATE,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=CHARCOAL,
    )
    header_cell_style = ParagraphStyle(
        "HeaderCell",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=colors.white,
    )

    manifest_date = date_str or datetime.now().strftime("%Y-%m-%d")
    elements: list[Any] = []

    logo_path = ASSETS_DIR / "logo.png"
    logo_flowable: Any = ""
    if logo_path.exists():
        logo_flowable = RLImage(str(logo_path), width=16 * mm, height=16 * mm)

    header_left = [
        Paragraph("RouteOpt AI — Driver Delivery Manifest", title_style),
        Paragraph(
            f"Last-Mile Road-Network Optimised Dispatch | Date: {manifest_date}"
            + (f" | Run: {run_id}" if run_id else ""),
            sub_style,
        ),
    ]
    header_table = Table(
        [[logo_flowable, header_left, Paragraph(f"<b>{route['vehicle_id']}</b><br/>{route['registration_number']}", cell_style)]],
        colWidths=[20 * mm, 210 * mm, 38 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, 0), 1.5, TEAL),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 5 * mm))

    meta_data = [
        [
            Paragraph("<b>Driver Name</b>", cell_style),
            Paragraph(str(route["driver_name"]), cell_style),
            Paragraph("<b>Driver Contact</b>", cell_style),
            Paragraph(str(route.get("driver_contact", "N/A")), cell_style),
            Paragraph("<b>Vehicle Type</b>", cell_style),
            Paragraph(str(route["vehicle_type"]), cell_style),
        ],
        [
            Paragraph("<b>Starting Depot</b>", cell_style),
            Paragraph(str(depot_name), cell_style),
            Paragraph("<b>Total Stops</b>", cell_style),
            Paragraph(str(route["stop_count"]), cell_style),
            Paragraph("<b>Total Distance</b>", cell_style),
            Paragraph(f"{route['total_distance_km']:.2f} km (incl. return)", cell_style),
        ],
        [
            Paragraph("<b>Load / Capacity</b>", cell_style),
            Paragraph(
                f"{route['total_load']:.1f} / {route['max_capacity']:.1f} kg ({route['capacity_utilisation_pct']:.1f}%)",
                cell_style,
            ),
            Paragraph("<b>Shift Window</b>", cell_style),
            Paragraph(f"{format_time_12h(route['shift_start'])} - {format_time_12h(route['shift_end'])}", cell_style),
            Paragraph("<b>Est. Finish</b>", cell_style),
            Paragraph(format_time_12h(str(route["estimated_finish_time"])), cell_style),
        ],
    ]
    meta_table = Table(meta_data, colWidths=[30 * mm, 64 * mm, 30 * mm, 52 * mm, 30 * mm, 62 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BG_ROW),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 5 * mm))

    table_headers = [
        Paragraph("Seq", header_cell_style),
        Paragraph("Order ID", header_cell_style),
        Paragraph("Customer Name", header_cell_style),
        Paragraph("Delivery Address", header_cell_style),
        Paragraph("Contact", header_cell_style),
        Paragraph("Demand", header_cell_style),
        Paragraph("Window", header_cell_style),
        Paragraph("Est. ETA", header_cell_style),
        Paragraph("Priority", header_cell_style),
        Paragraph("Leg km", header_cell_style),
    ]
    table_rows = [table_headers]
    for stop in route.get("stops", []):
        table_rows.append(
            [
                Paragraph(str(stop["stop_sequence"]), cell_style),
                Paragraph(str(stop["order_id"]), cell_style),
                Paragraph(str(stop["customer_name"]), cell_style),
                Paragraph(str(stop["customer_address"]), cell_style),
                Paragraph(str(stop.get("customer_phone") or "—"), cell_style),
                Paragraph(f"{stop['demand']:.1f} kg", cell_style),
                Paragraph(f"{format_time_12h(stop['earliest_time'])}-{format_time_12h(stop['latest_time'])}", cell_style),
                Paragraph(format_time_12h(stop["arrival_time"]), cell_style),
                Paragraph(str(stop["priority"]), cell_style),
                Paragraph(f"{stop['leg_distance_km']:.2f}", cell_style),
            ]
        )

    stops_table = Table(
        table_rows,
        colWidths=[10 * mm, 24 * mm, 44 * mm, 76 * mm, 28 * mm, 16 * mm, 24 * mm, 16 * mm, 15 * mm, 15 * mm],
        repeatRows=1,
    )
    stops_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_ROW]),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(stops_table)
    elements.append(Spacer(1, 4 * mm))
    elements.append(
        Paragraph(
            "Note: Estimated arrival times are computed from OpenStreetMap road-network distances and configured urban speed assumptions.",
            sub_style,
        )
    )

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if save_to_outputs:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = OUTPUTS_DIR / f"manifest_{route['vehicle_id']}.pdf"
        out_path.write_bytes(pdf_bytes)

    return pdf_bytes


def generate_analytics_report_pdf(
    summary: dict[str, Any],
    routes: list[dict[str, Any]],
    save_to_outputs: bool = False,
) -> bytes:
    """Generate a summary optimisation & baseline comparison PDF report."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("RepTitle", parent=styles["Heading1"], fontSize=16, textColor=NAVY)
    sub_style = ParagraphStyle("RepSub", parent=styles["Normal"], fontSize=9, textColor=SLATE)
    body_style = ParagraphStyle("RepBody", parent=styles["Normal"], fontSize=9.5, textColor=CHARCOAL, leading=13)

    elements: list[Any] = [
        Paragraph("RouteOpt AI — Last-Mile Optimisation Report", title_style),
        Paragraph(f"Run ID: {summary.get('run_id', 'N/A')} | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", sub_style),
        Spacer(1, 6 * mm),
    ]

    kpi_rows = [
        ["Metric", "Value"],
        ["Solver Status", str(summary.get("solver_status", "N/A"))],
        ["Distance Calculation Mode", str(summary.get("distance_mode", "road_network"))],
        ["Assigned / Total Orders", f"{summary.get('assigned_orders', 0)} / {summary.get('total_orders', 0)}"],
        ["Vehicles Used", str(summary.get("vehicles_used", 0))],
        ["Nearest-Neighbour Baseline Distance", f"{summary.get('baseline_distance_km', 0):.2f} km"],
        ["OR-Tools Optimised Distance", f"{summary.get('optimised_distance_km', 0):.2f} km"],
        ["Distance Saved", f"{summary.get('distance_saved_km', 0):.2f} km ({summary.get('distance_saved_pct', 0):.1f}%)"],
        ["On-Time Delivery Rate (Optimised)", f"{summary.get('optimised_on_time_pct', 0):.1f}%"],
        ["Solver Execution Time", f"{summary.get('solver_exec_sec', 0):.2f} s"],
    ]
    kpi_table = Table(kpi_rows, colWidths=[90 * mm, 80 * mm])
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_ROW]),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(kpi_table)
    elements.append(Spacer(1, 6 * mm))
    elements.append(Paragraph("<b>Vehicle Route Breakdown</b>", body_style))
    elements.append(Spacer(1, 2 * mm))

    v_rows = [["Vehicle ID", "Driver", "Stops", "Load (kg)", "Util %", "Distance (km)", "Travel Time (min)"]]
    for r in routes:
        v_rows.append(
            [
                r["vehicle_id"],
                r["driver_name"],
                str(r["stop_count"]),
                f"{r['total_load']:.1f} / {r['max_capacity']:.0f}",
                f"{r['capacity_utilisation_pct']:.1f}%",
                f"{r['total_distance_km']:.2f}",
                f"{r['total_travel_time_min']:.1f}",
            ]
        )
    v_table = Table(v_rows, colWidths=[24 * mm, 36 * mm, 14 * mm, 28 * mm, 18 * mm, 26 * mm, 28 * mm])
    v_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TEAL),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_ROW]),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(v_table)
    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if save_to_outputs:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        out_path = OUTPUTS_DIR / f"analytics_report_{summary.get('run_id', 'latest')}.pdf"
        out_path.write_bytes(pdf_bytes)

    return pdf_bytes

