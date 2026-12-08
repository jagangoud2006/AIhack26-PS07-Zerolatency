"""OpenStreetMap road-network loading, caching, node snapping, and shortest-path geometry."""

from __future__ import annotations

import hashlib
import logging
import math
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Any

import networkx as nx
import osmnx as ox

from src.config import BASE_DIR, KURNOOL_BOUNDS, ROAD_NETWORK_DIR

logger = logging.getLogger(__name__)


def is_valid_coordinate(lat: Any, lon: Any) -> bool:
    """Validate that latitude and longitude are finite non-zero WGS84 coordinates."""
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return False
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lon_f <= 180.0):
        return False
    if lat_f == 0.0 and lon_f == 0.0:
        return False
    return True


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle Haversine distance in meters (fallback / access-offset approximation)."""
    r_earth_m = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r_earth_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def get_default_graph_path(filename: str = "kurnool_drive.graphml") -> Path:
    """
    Return path to the cached GraphML file.
    If ROAD_NETWORK_DIR is an external mounted volume without the file yet, copy the
    packaged seed graph (if present) without overwriting existing cached data.
    """
    ROAD_NETWORK_DIR.mkdir(parents=True, exist_ok=True)
    target = ROAD_NETWORK_DIR / filename
    if not target.exists():
        packaged_seed = BASE_DIR / "data" / "road_network" / filename
        if packaged_seed.exists() and packaged_seed.resolve() != target.resolve():
            try:
                shutil.copy2(packaged_seed, target)
            except OSError as exc:
                logger.warning("Could not copy packaged seed graph %s: %s", packaged_seed, exc)
    return target


def get_graph_fingerprint(filename: str = "kurnool_drive.graphml", graph: nx.MultiDiGraph | None = None) -> str:
    """Build a deterministic fingerprint from the GraphML file metadata and graph topology."""
    path = get_default_graph_path(filename)
    if not path.exists():
        return "missing"
    stat = path.stat()
    node_cnt = graph.number_of_nodes() if graph is not None else -1
    edge_cnt = graph.number_of_edges() if graph is not None else -1
    raw = f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}:{node_cnt}:{edge_cnt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def download_and_cache_road_network(
    center_lat: float = KURNOOL_BOUNDS["center_lat"],
    center_lon: float = KURNOOL_BOUNDS["center_lon"],
    radius_m: int = 8000,
    filename: str = "kurnool_drive.graphml",
) -> nx.MultiDiGraph:
    """Download drivable OSM road graph around Kurnool and cache as GraphML."""
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(ROAD_NETWORK_DIR / "http_cache")
    ox.settings.requests_timeout = 120
    graph = ox.graph_from_point(
        (center_lat, center_lon),
        dist=radius_m,
        network_type="drive",
        simplify=True,
    )
    graph = ox.truncate.largest_component(graph, strongly=True)
    target = get_default_graph_path(filename)
    ox.save_graphml(graph, str(target))
    load_cached_road_network.cache_clear()
    logger.info(
        "Cached OSMnx road network (%d nodes, %d edges) to %s",
        graph.number_of_nodes(),
        graph.number_of_edges(),
        target,
    )
    return graph


@lru_cache(maxsize=2)
def load_cached_road_network(filename: str = "kurnool_drive.graphml") -> nx.MultiDiGraph | None:
    """Load cached GraphML road network from disk if present."""
    path = get_default_graph_path(filename)
    if not path.exists():
        return None
    return ox.load_graphml(str(path))


def get_road_network(
    filename: str = "kurnool_drive.graphml",
    download_if_missing: bool = False,
) -> tuple[nx.MultiDiGraph | None, dict[str, Any]]:
    """Return cached road graph and metadata; optionally download if missing."""
    path = get_default_graph_path(filename)
    graph = load_cached_road_network(filename)
    if graph is None and download_if_missing:
        try:
            graph = download_and_cache_road_network(filename=filename)
        except Exception as exc:
            logger.warning("Failed to download OSM road network: %s", exc)
            return None, {
                "available": False,
                "source": "haversine_fallback",
                "error": str(exc),
                "cache_path": str(path),
                "fingerprint": "missing",
            }

    if graph is None:
        return None, {
            "available": False,
            "source": "haversine_fallback",
            "error": f"Cached road network not found at {path}",
            "cache_path": str(path),
            "fingerprint": "missing",
        }

    return graph, {
        "available": True,
        "source": "osm_road_network",
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "cache_path": str(path),
        "cache_size_mb": round(path.stat().st_size / (1024 * 1024), 2) if path.exists() else 0.0,
        "fingerprint": get_graph_fingerprint(filename, graph),
    }


def snap_coordinates_to_graph(
    graph: nx.MultiDiGraph,
    locations: list[dict[str, Any]],
    max_snap_distance_m: float = 5000.0,
) -> dict[str, Any]:
    """
    Snap depot/order coordinates to nearest road-network nodes while preserving
    original coordinates, snapped node coordinates, and access snap distances.
    """
    if not locations:
        return {
            "node_ids": [],
            "original_coords": [],
            "snapped_coords": [],
            "snap_distances_m": [],
            "invalid_indices": [],
        }

    n = len(locations)
    node_ids: list[int | None] = [None] * n
    original_coords: list[tuple[float, float] | None] = [None] * n
    snapped_coords: list[tuple[float, float] | None] = [None] * n
    snap_distances_m: list[float] = [0.0] * n
    invalid_indices: list[int] = []

    valid_idx: list[int] = []
    valid_lats: list[float] = []
    valid_lons: list[float] = []

    for idx, loc in enumerate(locations):
        lat = loc.get("latitude")
        lon = loc.get("longitude")
        if not is_valid_coordinate(lat, lon):
            invalid_indices.append(idx)
            snap_distances_m[idx] = float("inf")
            continue
        lat_f, lon_f = float(lat), float(lon)
        original_coords[idx] = (lat_f, lon_f)
        valid_idx.append(idx)
        valid_lats.append(lat_f)
        valid_lons.append(lon_f)

    if valid_idx:
        # osmnx.nearest_nodes takes X=longitudes, Y=latitudes
        snapped_arr, _ = ox.nearest_nodes(graph, X=valid_lons, Y=valid_lats, return_dist=True)
        for pos, nid_raw in enumerate(snapped_arr):
            orig_i = valid_idx[pos]
            nid = int(nid_raw)
            node_data = graph.nodes[nid]
            s_lat = float(node_data["y"])
            s_lon = float(node_data["x"])
            o_lat, o_lon = original_coords[orig_i]  # type: ignore[misc]
            d_m = haversine_meters(o_lat, o_lon, s_lat, s_lon)

            node_ids[orig_i] = nid
            snapped_coords[orig_i] = (s_lat, s_lon)
            snap_distances_m[orig_i] = round(d_m, 2)
            if d_m > max_snap_distance_m:
                invalid_indices.append(orig_i)

    return {
        "node_ids": node_ids,
        "original_coords": original_coords,
        "snapped_coords": snapped_coords,
        "snap_distances_m": snap_distances_m,
        "invalid_indices": sorted(set(invalid_indices)),
    }


def get_road_polyline_with_status(
    graph: nx.MultiDiGraph | None,
    orig_lat: float,
    orig_lon: float,
    dest_lat: float,
    dest_lon: float,
    orig_node: int | None = None,
    dest_node: int | None = None,
    max_snap_distance_m: float = 5000.0,
) -> dict[str, Any]:
    """
    Compute road-following [(lat, lon), ...] polyline between two points using NetworkX.
    Returns explicit status so callers never misrepresent straight fallback segments as road paths.
    """
    if not (is_valid_coordinate(orig_lat, orig_lon) and is_valid_coordinate(dest_lat, dest_lon)):
        return {
            "coords": [],
            "is_road_geometry": False,
            "reason": "Invalid origin or destination coordinates.",
        }

    if graph is None:
        return {
            "coords": [(orig_lat, orig_lon), (dest_lat, dest_lon)],
            "is_road_geometry": False,
            "reason": "Road-network graph is unavailable (fallback straight segment).",
        }

    try:
        u = orig_node if orig_node is not None else int(ox.nearest_nodes(graph, X=orig_lon, Y=orig_lat))
        v = dest_node if dest_node is not None else int(ox.nearest_nodes(graph, X=dest_lon, Y=dest_lat))

        u_dist = haversine_meters(orig_lat, orig_lon, float(graph.nodes[u]["y"]), float(graph.nodes[u]["x"]))
        v_dist = haversine_meters(dest_lat, dest_lon, float(graph.nodes[v]["y"]), float(graph.nodes[v]["x"]))
        if u_dist > max_snap_distance_m or v_dist > max_snap_distance_m:
            return {
                "coords": [(orig_lat, orig_lon), (dest_lat, dest_lon)],
                "is_road_geometry": False,
                "reason": "Endpoint falls outside road-network snap threshold (fallback straight segment).",
            }

        if u == v:
            return {
                "coords": [
                    (orig_lat, orig_lon),
                    (float(graph.nodes[u]["y"]), float(graph.nodes[u]["x"])),
                    (dest_lat, dest_lon),
                ],
                "is_road_geometry": True,
                "reason": "Shared nearest road node.",
            }

        node_path = nx.shortest_path(graph, u, v, weight="length")
        coords: list[tuple[float, float]] = [(orig_lat, orig_lon)]

        for a, b in zip(node_path[:-1], node_path[1:]):
            edge_dict = graph.get_edge_data(a, b)
            if not edge_dict:
                continue
            best_edge = min(edge_dict.values(), key=lambda d: float(d.get("length", 1e9)))
            geom = best_edge.get("geometry")
            if geom is not None:
                for lon, lat in geom.coords:
                    coords.append((float(lat), float(lon)))
            else:
                coords.append((float(graph.nodes[a]["y"]), float(graph.nodes[a]["x"])))
                coords.append((float(graph.nodes[b]["y"]), float(graph.nodes[b]["x"])))

        coords.append((dest_lat, dest_lon))
        return {
            "coords": coords,
            "is_road_geometry": True,
            "reason": "OSM road-network shortest path.",
        }
    except (nx.NetworkXNoPath, nx.NodeNotFound, KeyError, ValueError) as exc:
        return {
            "coords": [(orig_lat, orig_lon), (dest_lat, dest_lon)],
            "is_road_geometry": False,
            "reason": f"No drivable road path found ({exc}); straight fallback segment shown.",
        }


def get_road_polyline(
    graph: nx.MultiDiGraph | None,
    orig_lat: float,
    orig_lon: float,
    dest_lat: float,
    dest_lon: float,
    orig_node: int | None = None,
    dest_node: int | None = None,
) -> list[tuple[float, float]]:
    """Backward-compatible wrapper returning polyline coordinates."""
    return get_road_polyline_with_status(
        graph=graph,
        orig_lat=orig_lat,
        orig_lon=orig_lon,
        dest_lat=dest_lat,
        dest_lon=dest_lon,
        orig_node=orig_node,
        dest_node=dest_node,
    )["coords"]
