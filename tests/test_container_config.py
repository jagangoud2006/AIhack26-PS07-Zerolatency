"""Tests for Docker-compatible environment path overrides, SQLite WAL persistence, and seed graph copy."""

from __future__ import annotations

import importlib

from database.db import DatabaseManager
import src.config as cfg
import src.road_network as rn


def test_env_path_overrides_and_seed_graph_copy(tmp_path, monkeypatch):
    storage_db = tmp_path / "storage" / "db" / "custom.db"
    storage_road = tmp_path / "storage" / "road_network"
    storage_outputs = tmp_path / "storage" / "outputs"

    monkeypatch.setenv("ROUTEOPT_DATABASE_PATH", str(storage_db))
    monkeypatch.setenv("ROUTEOPT_ROAD_NETWORK_DIR", str(storage_road))
    monkeypatch.setenv("ROUTEOPT_OUTPUTS_DIR", str(storage_outputs))

    try:
        importlib.reload(cfg)
        importlib.reload(rn)

        assert cfg.DATABASE_PATH == storage_db
        assert cfg.ROAD_NETWORK_DIR == storage_road
        assert cfg.OUTPUTS_DIR == storage_outputs

        # Seed graph should be copied safely to mounted ROAD_NETWORK_DIR if packaged seed exists
        graph_path = rn.get_default_graph_path("kurnool_drive.graphml")
        assert graph_path.parent == storage_road
        assert graph_path.exists()

        # SQLite WAL mode and non-destructive re-init
        db = DatabaseManager(storage_db)
        with db.connection() as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            assert str(mode).lower() == "wal"

        db.set_config("custom_persistence_check", "ok")
        db_reopened = DatabaseManager(storage_db)
        assert db_reopened.get_config()["custom_persistence_check"] == "ok"
    finally:
        monkeypatch.delenv("ROUTEOPT_DATABASE_PATH", raising=False)
        monkeypatch.delenv("ROUTEOPT_ROAD_NETWORK_DIR", raising=False)
        monkeypatch.delenv("ROUTEOPT_OUTPUTS_DIR", raising=False)
        importlib.reload(cfg)
        importlib.reload(rn)

