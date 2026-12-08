"""Road-network distance and travel-time matrix builder with caching and Haversine fallback."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import networkx as nx

from src.config import ROAD_NETWORK_DIR
from src.road_network import get_road_network, haversine_meters, snap_coordinates_to_graph

UNREACHABLE_DISTANCE_M = 999_999


def _matrix_cache_key(locations: list[dict[str, Any]], graph_filename: str, speed_kmh: float) -> str:
    coords_sig = [
        (round(float(loc["latitude"]), 6), round(float(loc["longitude"]), 6))
        for loc in locations
    ]
    payload = json.dumps({"coords": coords_sig, "graph": graph_filename, "speed": round(speed_kmh, 2)})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_distance_and_time_matrix(
    depot: dict[str, Any],
    orders: list[dict[str, Any]],
    speed_kmh: float = 28.0,
    graph_filename: str = "kurnool_drive.graphml",
    use_disk_cache: bool = True,
    max_snap_distance_m: float = 5000.0,
) -> dict[str, Any]:
    """
    Build N x N integer distance (meters) and travel-time (minutes) matrices for [depot] + orders.
    Uses cached OSMnx road network and NetworkX Dijkstra when available; falls back to Haversine
    only when the road graph is missing or coordinates fall outside the road graph.
    """
    t0 = time.perf_counter()
    locations = [depot] + orders
    n = len(locations)

    graph, graph_meta = get_road_network(filename=graph_filename, download_if_missing=False)

    cache_key = _matrix_cache_key(locations, graph_filename, speed_kmh)
    cache_file = ROAD_NETWORK_DIR / f"matrix_{cache_key}.json"
    if use_disk_cache and graph is not None and cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if len(cached.get("distance_matrix_m", [])) == n:
                cached["cache_hit"] = True
                cached["matrix_build_sec"] = round(time.perf_counter() - t0, 4)
                return cached
        except (OSError, ValueError):
            pass

    dist_matrix: list[list[int]] = [[0] * n for _ in range(n)]
    time_matrix: list[list[int]] = [[0] * n for _ in range(n)]
    snapped_nodes: list[int | None] = [None] * n
    snap_distances_m: list[float] = [0.0] * n
    unreachable_order_ids: list[str] = []

    if graph is not None:
        snap_info = snap_coordinates_to_graph(graph, locations, max_snap_distance_m=max_snap_distance_m)
        snapped_nodes = list(snap_info["node_ids"])
        snap_distances_m = list(snap_info["snap_distances_m"])
        invalid_set = set(snap_info["invalid_indices"])

        # Run single-source Dijkstra once per unique snapped node (very fast on CPU!)
        unique_nodes = {snapped_nodes[i] for i in range(n) if i not in invalid_set and snapped_nodes[i] is not None}
        dijkstra_cache: dict[int, dict[int, float]] = {}
        for u in unique_nodes:
            dijkstra_cache[u] = nx.single_source_dijkstra_path_length(graph, u, weight="length")

        for i in range(n):
            if i in invalid_set and i > 0:
                unreachable_order_ids.append(str(locations[i].get("order_id", f"IDX-{i}")))
            u = snapped_nodes[i]
            lengths_from_u = dijkstra_cache.get(u, {}) if (u is not None and i not in invalid_set) else {}

            for j in range(n):
                if i == j:
                    continue
                if i in invalid_set or j in invalid_set:
                    dist_m = UNREACHABLE_DISTANCE_M
                else:
                    v = snapped_nodes[j]
                    if v is not None and v in lengths_from_u:
                        # Include short terminal snap offset + actual road network path length
                        road_m = float(lengths_from_u[v])
                        dist_m = max(1, int(round(road_m)))
                    else:
                        dist_m = UNREACHABLE_DISTANCE_M
                        if i == 0 and j > 0:
                            oid = str(locations[j].get("order_id", f"IDX-{j}"))
                            if oid not in unreachable_order_ids:
                                unreachable_order_ids.append(oid)

                dist_matrix[i][j] = dist_m
                if dist_m >= UNREACHABLE_DISTANCE_M:
                    time_matrix[i][j] = 99_999
                else:
                    travel_min = (dist_m / 1000.0) / max(1.0, speed_kmh) * 60.0
                    time_matrix[i][j] = max(1, int(round(travel_min)))

        distance_mode = "road_network"
    else:
        # Honest fallback when OSMnx road network cache is unavailable
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                d_m = max(
                    1,
                    int(
                        round(
                            haversine_meters(
                                float(locations[i]["latitude"]),
                                float(locations[i]["longitude"]),
                                float(locations[j]["latitude"]),
                                float(locations[j]["longitude"]),
                            )
                        )
                    ),
                )
                dist_matrix[i][j] = d_m
                travel_min = (d_m / 1000.0) / max(1.0, speed_kmh) * 60.0
                time_matrix[i][j] = max(1, int(round(travel_min)))
        distance_mode = "haversine_fallback"

    result = {
        "distance_matrix_m": dist_matrix,
        "time_matrix_min": time_matrix,
        "snapped_nodes": snapped_nodes,
        "snap_distances_m": snap_distances_m,
        "unreachable_order_ids": unreachable_order_ids,
        "distance_mode": distance_mode,
        "graph_meta": graph_meta,
        "cache_hit": False,
        "matrix_build_sec": round(time.perf_counter() - t0, 4),
    }

    if use_disk_cache and graph is not None:
        try:
            ROAD_NETWORK_DIR.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(result), encoding="utf-8")
        except OSError:
            pass

    return result

