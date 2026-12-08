"""Order management module: CRUD, search/filter, validated CSV import/export, and map view."""

from __future__ import annotations

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from database.db import DatabaseManager
from src.config import DEFAULT_DEPOT, ORDER_PRIORITIES, ORDER_STATUSES, PALETTE
from src.order_manager import OrderManager
from src.ui_components import render_page_header, render_simulation_banner


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Order Management",
        "Delivery Orders & Time Windows",
        "Manage customer locations, package weights, delivery windows, CSV imports, and validation.",
    )
    render_simulation_banner(
        "DEMONSTRATION DATASET — Seeded orders represent simulated Kurnool customer deliveries. You may add, edit, or import custom CSV orders."
    )

    order_mgr = OrderManager(db)

    # Filter & Export Bar
    f1, f2, f3, f4, f5 = st.columns([2.2, 1.1, 1.1, 0.9, 1.1])
    with f1:
        search_q = st.text_input("Search orders", placeholder="Search Order ID, customer, or address...", label_visibility="collapsed")
    with f2:
        prio_f = st.selectbox("Priority", ["All"] + ORDER_PRIORITIES, label_visibility="collapsed")
    with f3:
        stat_f = st.selectbox("Status", ["All"] + ORDER_STATUSES, label_visibility="collapsed")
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
        st.caption(f"Showing {len(filtered_orders)} order(s)")
        if filtered_orders:
            df = pd.DataFrame(filtered_orders)
            cols = [
                "order_id",
                "customer_name",
                "customer_address",
                "latitude",
                "longitude",
                "demand",
                "earliest_time",
                "latest_time",
                "service_duration_min",
                "priority",
                "status",
            ]
            st.dataframe(df[cols], use_container_width=True, hide_index=True, height=430)
        else:
            st.info("No orders found matching your search or filter criteria.")

    with tab_add:
        with st.form("add_order_form", clear_on_submit=True):
            st.subheader("Create Delivery Order")
            c1, c2, c3 = st.columns(3)
            with c1:
                new_id = st.text_input("Order ID", value=order_mgr.next_order_id())
                cust_name = st.text_input("Customer Name", placeholder="e.g., Nandyal Pharmacy")
                cust_phone = st.text_input("Customer Contact", placeholder="+91-94400-00000")
            with c2:
                cust_addr = st.text_input("Customer Address", placeholder="e.g., Rajvihar Circle, Kurnool, AP")
                lat = st.number_input("Latitude", value=15.828500, format="%.6f")
                lon = st.number_input("Longitude", value=78.038100, format="%.6f")
            with c3:
                demand = st.number_input("Package Weight (kg)", min_value=0.1, value=12.0, step=0.5)
                earliest = st.text_input("Earliest Time (HH:MM)", value="09:00")
                latest = st.text_input("Latest Time (HH:MM)", value="13:00")

            c4, c5, c6 = st.columns(3)
            with c4:
                service_min = st.number_input("Service Duration (min)", min_value=0, max_value=120, value=5)
            with c5:
                priority = st.selectbox("Priority", ORDER_PRIORITIES, index=0)
            with c6:
                status = st.selectbox("Initial Status", ORDER_STATUSES, index=0)

            submitted = st.form_submit_button("Add New Order", type="primary")
            if submitted:
                try:
                    created = order_mgr.create_order(
                        {
                            "order_id": new_id,
                            "customer_name": cust_name,
                            "customer_address": cust_addr,
                            "customer_phone": cust_phone,
                            "latitude": lat,
                            "longitude": lon,
                            "demand": demand,
                            "earliest_time": earliest,
                            "latest_time": latest,
                            "service_duration_min": service_min,
                            "priority": priority,
                            "status": status,
                            "is_demo": 0,
                        }
                    )
                    st.success(f"Order {created['order_id']} added to SQLite database.")
                except ValueError as exc:
                    st.error(f"Validation error: {exc}")

    with tab_edit:
        all_orders = order_mgr.list_orders()
        if not all_orders:
            st.info("No orders available to edit.")
        else:
            id_map = {f"{o['order_id']} — {o['customer_name']}": o for o in all_orders}
            chosen_label = st.selectbox("Select Order to Edit or Delete", list(id_map.keys()))
            target = id_map[chosen_label]

            with st.form("edit_order_form"):
                ec1, ec2, ec3 = st.columns(3)
                with ec1:
                    e_name = st.text_input("Customer Name", value=target["customer_name"])
                    e_addr = st.text_input("Customer Address", value=target["customer_address"])
                    e_phone = st.text_input("Customer Contact", value=target.get("customer_phone", ""))
                with ec2:
                    e_lat = st.number_input("Latitude", value=float(target["latitude"]), format="%.6f")
                    e_lon = st.number_input("Longitude", value=float(target["longitude"]), format="%.6f")
                    e_demand = st.number_input("Weight (kg)", min_value=0.1, value=float(target["demand"]), step=0.5)
                with ec3:
                    e_early = st.text_input("Earliest Time (HH:MM)", value=target["earliest_time"])
                    e_late = st.text_input("Latest Time (HH:MM)", value=target["latest_time"])
                    e_srv = st.number_input("Service Duration (min)", min_value=0, value=int(target["service_duration_min"]))

                ec4, ec5 = st.columns(2)
                with ec4:
                    e_prio = st.selectbox("Priority", ORDER_PRIORITIES, index=ORDER_PRIORITIES.index(target["priority"]))
                with ec5:
                    e_stat = st.selectbox("Status", ORDER_STATUSES, index=ORDER_STATUSES.index(target["status"]))

                b_save, b_del = st.columns([1, 1])
                with b_save:
                    save_btn = st.form_submit_button("Save Changes", type="primary")
                with b_del:
                    del_btn = st.form_submit_button("Delete Order", type="secondary")

                if save_btn:
                    try:
                        order_mgr.update_order(
                            target["order_id"],
                            {
                                "customer_name": e_name,
                                "customer_address": e_addr,
                                "customer_phone": e_phone,
                                "latitude": e_lat,
                                "longitude": e_lon,
                                "demand": e_demand,
                                "earliest_time": e_early,
                                "latest_time": e_late,
                                "service_duration_min": e_srv,
                                "priority": e_prio,
                                "status": e_stat,
                            },
                        )
                        st.success(f"Updated order {target['order_id']}.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(f"Validation failed: {exc}")

                if del_btn:
                    order_mgr.delete_order(target["order_id"])
                    st.warning(f"Deleted order {target['order_id']}.")
                    st.rerun()

    with tab_csv:
        st.markdown(
            """
            Upload a CSV containing required columns:
            `order_id`, `customer_name`, `customer_address`, `latitude`, `longitude`, `demand`, `earliest_time`, `latest_time`.
            Optional: `service_duration_min`, `priority`, `status`, `customer_phone`.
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
        fmap = folium.Map(
            location=[DEFAULT_DEPOT["latitude"], DEFAULT_DEPOT["longitude"]],
            zoom_start=13,
            tiles="OpenStreetMap",
        )
        folium.Marker(
            [DEFAULT_DEPOT["latitude"], DEFAULT_DEPOT["longitude"]],
            tooltip=DEFAULT_DEPOT["name"],
            icon=folium.Icon(color="darkblue", icon="warehouse", prefix="fa"),
        ).add_to(fmap)

        prio_color = {
            "Normal": PALETTE["brand_primary"],
            "High": PALETTE["accent_secondary"],
            "Urgent": PALETTE["danger"],
        }
        for o in filtered_orders:
            c = prio_color.get(o["priority"], PALETTE["brand_primary"])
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
                    f"Weight: {o['demand']} kg | Window: {o['earliest_time']}-{o['latest_time']}<br>"
                    f"Priority: {o['priority']} | Status: {o['status']}",
                    max_width=280,
                ),
            ).add_to(fmap)

        st_folium(fmap, height=500, use_container_width=True, returned_objects=[])

