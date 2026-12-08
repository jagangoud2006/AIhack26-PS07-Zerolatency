"""Order management module: 12h AM/PM time pickers, field-level validation preserving inputs, CSV, and map."""

from __future__ import annotations

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.config import ORDER_PRIORITIES, ORDER_STATUSES, PALETTE
from src.order_manager import OrderManager, validate_order_fields
from src.time_utils import format_time_12h
from src.ui_components import (
    render_12h_time_input,
    render_field_error,
    render_map_legend,
    render_page_header,
    render_simulation_banner,
)
from src.warehouse_manager import WarehouseManager


def _init_add_order_state(order_mgr: OrderManager, force_reset: bool = False) -> None:
    defaults = {
        "add_ord_id": order_mgr.next_order_id(),
        "add_ord_name": "",
        "add_ord_phone": "",
        "add_ord_addr": "",
        "add_ord_lat": 15.828500,
        "add_ord_lon": 78.038100,
        "add_ord_demand": 12.0,
        "add_ord_srv": 5,
        "add_ord_prio": "Normal",
        "add_ord_stat": "Pending",
    }
    if force_reset:
        for k, v in defaults.items():
            st.session_state[k] = v
        st.session_state["add_ord_early_h12"] = 9
        st.session_state["add_ord_early_min"] = 0
        st.session_state["add_ord_early_ampm"] = "AM"
        st.session_state["add_ord_late_h12"] = 1
        st.session_state["add_ord_late_min"] = 0
        st.session_state["add_ord_late_ampm"] = "PM"
        st.session_state["add_ord_errors"] = {}
    else:
        for k, v in defaults.items():
            if k not in st.session_state:
                st.session_state[k] = v


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Order Management",
        "Delivery Orders & Time Windows",
        "Manage customer locations, package weights, 12-hour delivery windows, CSV imports, and map view.",
    )
    render_simulation_banner(
        "DEMONSTRATION DATASET — Seeded orders represent simulated Kurnool customer deliveries. You may add, edit, or import custom CSV orders."
    )

    order_mgr = OrderManager(db)
    depot = WarehouseManager(db).get_default_warehouse()
    if st.session_state.pop("add_ord_pending_reset", False):
        _init_add_order_state(order_mgr, force_reset=True)
    _init_add_order_state(order_mgr)

    # Filter & Export Bar
    f1, f2, f3, f4, f5 = st.columns([2.2, 1.1, 1.1, 0.9, 1.1])
    with f1:
        search_q = st.text_input(
            "Search orders",
            placeholder="Search Order ID, customer, or address...",
            label_visibility="collapsed",
        )
    with f2:
        prio_f = st.selectbox("Priority Filter", ["All"] + ORDER_PRIORITIES, label_visibility="collapsed")
    with f3:
        stat_f = st.selectbox("Status Filter", ["All"] + ORDER_STATUSES, label_visibility="collapsed")
    with f4:
        if st.button("Reset Filters", type="secondary", use_container_width=True):
            st.rerun()
    with f5:
        filtered_orders = order_mgr.list_orders(search=search_q, priority=prio_f, status=stat_f)
        st.download_button(
            "Download CSV",
            data=order_mgr.export_csv(filtered_orders),
            file_name="routeopt_orders_export.csv",
            mime="text/csv",
            use_container_width=True,
        )

    tab_list, tab_add, tab_edit, tab_csv, tab_map = st.tabs(
        ["Order Directory", "Add New Order", "Edit / Delete Order", "Import CSV", "Customer Map"]
    )

    with tab_list:
        st.caption(f"Showing {len(filtered_orders)} order(s). Delivery windows are displayed in 12-hour AM/PM format.")
        if filtered_orders:
            df = pd.DataFrame(filtered_orders)
            df["earliest_12h"] = df["earliest_time"].apply(format_time_12h)
            df["latest_12h"] = df["latest_time"].apply(format_time_12h)
            cols = [
                "order_id",
                "customer_name",
                "customer_address",
                "demand",
                "earliest_12h",
                "latest_12h",
                "service_duration_min",
                "priority",
                "status",
            ]
            renamed = df[cols].rename(
                columns={
                    "order_id": "Order ID",
                    "customer_name": "Customer",
                    "customer_address": "Delivery Address",
                    "demand": "Weight (kg)",
                    "earliest_12h": "Earliest Time",
                    "latest_12h": "Latest Time",
                    "service_duration_min": "Service (min)",
                    "priority": "Priority",
                    "status": "Status",
                }
            )
            st.dataframe(renamed, use_container_width=True, hide_index=True, height=430)
        else:
            st.info("No orders found matching your search or filter criteria.")

    with tab_add:
        st.subheader("Create Delivery Order")
        st.caption("All valid entries are preserved if any field has a validation error.")
        add_errs: dict[str, str] = st.session_state.get("add_ord_errors", {})
        if add_errs:
            st.error("Please fix the highlighted field(s) below. Your valid entries have been preserved.")

        c1, c2, c3 = st.columns(3)
        with c1:
            new_id = st.text_input("Order ID", key="add_ord_id")
            render_field_error(add_errs, "order_id")
            cust_name = st.text_input("Customer Name", placeholder="e.g., Nandyal Pharmacy", key="add_ord_name")
            render_field_error(add_errs, "customer_name")
            cust_phone = st.text_input("Customer Contact", placeholder="+91-94400-00000", key="add_ord_phone")
        with c2:
            cust_addr = st.text_input("Delivery Address", placeholder="e.g., Rajvihar Circle, Kurnool, AP", key="add_ord_addr")
            render_field_error(add_errs, "customer_address")
            lat = st.number_input("Latitude", format="%.6f", key="add_ord_lat")
            render_field_error(add_errs, "latitude")
            lon = st.number_input("Longitude", format="%.6f", key="add_ord_lon")
            render_field_error(add_errs, "longitude")
        with c3:
            demand = st.number_input("Package Weight (kg)", step=0.5, key="add_ord_demand")
            render_field_error(add_errs, "demand")
            earliest_24h = render_12h_time_input("Earliest Delivery Time", "09:00", "add_ord_early")
            render_field_error(add_errs, "earliest_time")
            latest_24h = render_12h_time_input("Latest Delivery Time", "13:00", "add_ord_late")
            render_field_error(add_errs, "latest_time")

        c4, c5, c6 = st.columns(3)
        with c4:
            service_min = st.number_input("Service Duration (min)", step=1, key="add_ord_srv")
            render_field_error(add_errs, "service_duration_min")
        with c5:
            priority = st.selectbox("Priority", ORDER_PRIORITIES, key="add_ord_prio")
            render_field_error(add_errs, "priority")
        with c6:
            status = st.selectbox("Initial Status", ORDER_STATUSES, key="add_ord_stat")
            render_field_error(add_errs, "status")

        b_add, b_reset = st.columns([1.2, 0.8])
        with b_add:
            clicked_add = st.button("Add New Order", type="primary", use_container_width=True)
        with b_reset:
            clicked_reset = st.button("Reset Form", type="secondary", use_container_width=True, key="reset_add_order_btn")

        if clicked_reset:
            st.session_state["add_ord_pending_reset"] = True
            st.rerun()

        if clicked_add:
            payload = {
                "order_id": new_id,
                "customer_name": cust_name,
                "customer_address": cust_addr,
                "customer_phone": cust_phone,
                "latitude": lat,
                "longitude": lon,
                "demand": demand,
                "earliest_time": earliest_24h,
                "latest_time": latest_24h,
                "service_duration_min": service_min,
                "priority": priority,
                "status": status,
                "is_demo": 0,
            }
            ok, f_errs, _ = validate_order_fields(payload)
            if ok and order_mgr.get_order(new_id.strip()) is not None:
                ok = False
                f_errs["order_id"] = f"Order ID '{new_id.strip()}' already exists."

            if not ok:
                st.session_state["add_ord_errors"] = f_errs
                st.rerun()
            else:
                created = order_mgr.create_order(payload)
                st.session_state["add_ord_pending_reset"] = True
                st.session_state["add_ord_last_success"] = created["order_id"]
                st.rerun()

        if st.session_state.get("add_ord_last_success"):
            oid_ok = st.session_state.pop("add_ord_last_success")
            st.success(f"Order {oid_ok} added to the database.")

    with tab_edit:
        all_orders = order_mgr.list_orders()
        if not all_orders:
            st.info("No orders available to edit.")
        else:
            id_map = {f"{o['order_id']} — {o['customer_name']}": o for o in all_orders}
            chosen_label = st.selectbox("Select Order to Edit or Delete", list(id_map.keys()))
            target = id_map[chosen_label]
            oid_key = target["order_id"]

            if st.session_state.get("edit_ord_loaded_id") != oid_key:
                st.session_state["edit_ord_loaded_id"] = oid_key
                st.session_state["edit_ord_name"] = target["customer_name"]
                st.session_state["edit_ord_addr"] = target["customer_address"]
                st.session_state["edit_ord_phone"] = target.get("customer_phone", "")
                st.session_state["edit_ord_lat"] = float(target["latitude"])
                st.session_state["edit_ord_lon"] = float(target["longitude"])
                st.session_state["edit_ord_demand"] = float(target["demand"])
                st.session_state["edit_ord_srv"] = int(target["service_duration_min"])
                st.session_state["edit_ord_prio"] = target["priority"]
                st.session_state["edit_ord_stat"] = target["status"]
                st.session_state["edit_ord_errors"] = {}
                for prefix, val in [("edit_ord_early", target["earliest_time"]), ("edit_ord_late", target["latest_time"])]:
                    from src.time_utils import split_24h_to_12h_parts
                    h12, m, p = split_24h_to_12h_parts(val)
                    st.session_state[f"{prefix}_h12"] = h12
                    st.session_state[f"{prefix}_min"] = m
                    st.session_state[f"{prefix}_ampm"] = p

            edit_errs: dict[str, str] = st.session_state.get("edit_ord_errors", {})
            if edit_errs:
                st.error("Please correct the highlighted field(s). Other changes were preserved.")

            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                e_name = st.text_input("Customer Name", key="edit_ord_name")
                render_field_error(edit_errs, "customer_name")
                e_addr = st.text_input("Delivery Address", key="edit_ord_addr")
                render_field_error(edit_errs, "customer_address")
                e_phone = st.text_input("Customer Contact", key="edit_ord_phone")
            with ec2:
                e_lat = st.number_input("Latitude", format="%.6f", key="edit_ord_lat")
                render_field_error(edit_errs, "latitude")
                e_lon = st.number_input("Longitude", format="%.6f", key="edit_ord_lon")
                render_field_error(edit_errs, "longitude")
                e_demand = st.number_input("Weight (kg)", step=0.5, key="edit_ord_demand")
                render_field_error(edit_errs, "demand")
            with ec3:
                e_early_24h = render_12h_time_input("Earliest Delivery Time", target["earliest_time"], "edit_ord_early")
                render_field_error(edit_errs, "earliest_time")
                e_late_24h = render_12h_time_input("Latest Delivery Time", target["latest_time"], "edit_ord_late")
                render_field_error(edit_errs, "latest_time")
                e_srv = st.number_input("Service Duration (min)", step=1, key="edit_ord_srv")
                render_field_error(edit_errs, "service_duration_min")

            ec4, ec5 = st.columns(2)
            with ec4:
                e_prio = st.selectbox("Priority", ORDER_PRIORITIES, key="edit_ord_prio")
            with ec5:
                e_stat = st.selectbox("Status", ORDER_STATUSES, key="edit_ord_stat")

            b_save, b_del = st.columns(2)
            with b_save:
                save_btn = st.button("Save Order Changes", type="primary", use_container_width=True)
            with b_del:
                del_btn = st.button("Delete Order", type="secondary", use_container_width=True)

            if save_btn:
                upd_payload = {
                    "order_id": oid_key,
                    "customer_name": e_name,
                    "customer_address": e_addr,
                    "customer_phone": e_phone,
                    "latitude": e_lat,
                    "longitude": e_lon,
                    "demand": e_demand,
                    "earliest_time": e_early_24h,
                    "latest_time": e_late_24h,
                    "service_duration_min": e_srv,
                    "priority": e_prio,
                    "status": e_stat,
                }
                ok, f_errs, _ = validate_order_fields(upd_payload)
                if not ok:
                    st.session_state["edit_ord_errors"] = f_errs
                    st.error("Please correct the highlighted field(s). Other changes were preserved.")
                    st.rerun()
                else:
                    order_mgr.update_order(oid_key, upd_payload)
                    st.session_state["edit_ord_errors"] = {}
                    st.session_state["edit_ord_last_success"] = oid_key
                    st.rerun()

            if del_btn:
                order_mgr.delete_order(oid_key)
                st.session_state.pop("edit_ord_loaded_id", None)
                st.warning(f"Deleted order {oid_key}.")
                st.rerun()

            if st.session_state.get("edit_ord_last_success") == oid_key:
                st.session_state.pop("edit_ord_last_success")
                st.success(f"Updated order {oid_key}.")

    with tab_csv:
        st.markdown(
            """
            Upload a CSV containing required columns:
            `order_id`, `customer_name`, `customer_address`, `latitude`, `longitude`, `demand`, `earliest_time`, `latest_time`.
            Both 12-hour (`09:00 AM`) and 24-hour (`09:00`) time formats are accepted.
            """
        )
        uploaded = st.file_uploader("Upload Orders CSV", type=["csv"])
        overwrite_dups = st.checkbox("Overwrite existing orders with matching Order ID", value=False)
        if uploaded is not None:
            if st.button("Import CSV", type="primary"):
                try:
                    summary = order_mgr.import_csv(uploaded.getvalue(), overwrite_duplicates=overwrite_dups)
                    if summary["imported_count"] > 0:
                        st.success(
                            f"Imported {summary['imported_count']} of {summary['total_rows']} rows successfully."
                        )
                    if summary["invalid_count"] > 0:
                        st.warning(f"{summary['invalid_count']} invalid row(s) rejected during validation:")
                        st.dataframe(pd.DataFrame(summary["invalid_rows"]), use_container_width=True, hide_index=True)
                except ValueError as exc:
                    st.error(f"CSV Import Error: {exc}")

    with tab_map:
        depot_lat = float(depot["latitude"]) if depot else 15.8281
        depot_lon = float(depot["longitude"]) if depot else 78.0373
        depot_name = depot["name"] if depot else "Default Warehouse"

        fmap = folium.Map(
            location=[depot_lat, depot_lon],
            zoom_start=13,
            tiles="OpenStreetMap",
        )
        folium.Marker(
            [depot_lat, depot_lon],
            tooltip=f"Warehouse: {depot_name}",
            icon=folium.Icon(color="darkblue", icon="warehouse", prefix="fa"),
        ).add_to(fmap)

        prio_color = {
            "Normal": PALETTE["brand_primary"],
            "High": PALETTE["accent_secondary"],
            "Urgent": PALETTE["danger"],
        }
        for o in filtered_orders:
            c = prio_color.get(o["priority"], PALETTE["brand_primary"])
            win_12h = f"{format_time_12h(o['earliest_time'])} - {format_time_12h(o['latest_time'])}"
            folium.CircleMarker(
                location=[float(o["latitude"]), float(o["longitude"])],
                radius=6,
                color=c,
                fill=True,
                fill_color=c,
                fill_opacity=0.85,
                tooltip=f"{o['order_id']} ({o['priority']}) — {o['customer_name']}",
                popup=folium.Popup(
                    f"<b>{o['order_id']}</b><br>{o['customer_name']}<br>{o['customer_address']}<br>"
                    f"Weight: {o['demand']} kg | Window: {win_12h}<br>"
                    f"Priority: {o['priority']} | Status: {o['status']}",
                    max_width=280,
                ),
            ).add_to(fmap)

        st_folium(fmap, height=480, use_container_width=True, returned_objects=[])
        render_map_legend(
            items=[
                {"color": "#0038A8", "shape": "circle", "label": f"Warehouse / Depot ({depot_name})"},
                {"color": PALETTE["brand_primary"], "shape": "circle", "label": "Normal Delivery Stop"},
                {"color": PALETTE["accent_secondary"], "shape": "circle", "label": "High-Priority Stop"},
                {"color": PALETTE["danger"], "shape": "circle", "label": "Urgent Delivery Stop"},
            ],
            title="Customer Map Legend",
        )
