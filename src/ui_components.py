"""Shared Streamlit UI rendering helpers adhering strictly to the RouteOpt AI design system."""

from __future__ import annotations

import html
import streamlit as st

from src.config import PALETTE


def render_page_header(breadcrumb: str, title: str, subtitle: str) -> None:
    """Render a clean Linear/Stripe-inspired workspace header."""
    st.markdown(
        f"""
        <div class="page-header">
            <div>
                <div class="page-breadcrumb">{html.escape(breadcrumb)}</div>
                <h1 class="page-title">{html.escape(title)}</h1>
                <div class="page-subtitle">{html.escape(subtitle)}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, delta: str = "", variant: str = "default") -> None:
    """Render a crisp white metric card with solid border and semantic top rule."""
    cls = "ro-kpi-card"
    if variant in ("accent", "success", "warning"):
        cls += f" {variant}"
    delta_html = f'<div class="ro-kpi-delta">{html.escape(delta)}</div>' if delta else ""
    st.markdown(
        f"""
        <div class="{cls}">
            <div class="ro-kpi-label">{html.escape(label)}</div>
            <div class="ro-kpi-value">{html.escape(value)}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_simulation_banner(text: str) -> None:
    """Render an explicit operational simulation / demo data disclosure banner."""
    st.markdown(
        f'<div class="ro-sim-banner">{html.escape(text)}</div>',
        unsafe_allow_html=True,
    )


def status_badge_html(status: str) -> str:
    """Return an HTML status pill for order or vehicle status."""
    s = str(status)
    if s in ("Delivered", "Active", "OPTIMAL"):
        cls = "ro-badge-success"
    elif s in ("Assigned", "In Transit") or "FEASIBLE" in s:
        cls = "ro-badge-teal"
    elif s in ("Pending", "Maintenance", "High"):
        cls = "ro-badge-warning"
    elif s in ("Failed", "Urgent", "INFEASIBLE", "Disabled"):
        cls = "ro-badge-danger"
    else:
        cls = "ro-badge-neutral"
    return f'<span class="ro-badge {cls}">{html.escape(s)}</span>'

