from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from fulgurspec import rolling
from fulgurspec.detector import Frame, Settings

WIDTH = 60_000_000_000
DT = 500_000_000


def record(root, station, *, gap=False):
    axis = np.array([339.0, 777.0, 1054.0])
    # Each station triggers once on opposite sides of the same boundary.
    trigger_seq = 239 if station == "maya" else 241
    with rolling.RollingSpool(
        root, station, root / ("run_" + station), axis, {}, np.ones(3, bool), Settings()
    ) as spool:
        for seq in range(600):
            if gap and seq == 240:
                continue
            t = (seq + 0.5) * DT
            counts = np.array([seq, trigger_seq, seq + 4096], np.uint16)
            spool.push_result(
                Frame(seq, int(t) + 123, int(t), DT // 1000, counts),
                SimpleNamespace(triggered=seq == trigger_seq),
            )


def test_both_triggers_and_cross_boundary_spectra(tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(rolling, "compact_ready", lambda *args: None)
        for station in rolling.STATIONS:
            record(tmp_path, station)
    rolling.compact_ready(tmp_path)
    for epoch in (1, 2, 3):
        with h5py.File(rolling._product(tmp_path, epoch)) as f:
            for station in rolling.STATIONS:
                group = f[station]
                seq = group["frames"]["seq"]
                keep = (abs(seq - 239) <= 9) | (abs(seq - 241) <= 9)
                np.testing.assert_array_equal(
                    group["retained_rows"][:], np.flatnonzero(keep)
                )
                np.testing.assert_array_equal(group["counts"][:, 2], seq[keep] + 4096)
                assert not rolling._raw(tmp_path, station, epoch).exists()
    for station in rolling.STATIONS:
        assert rolling._raw(tmp_path, station, 0).is_file()
        assert rolling._raw(tmp_path, station, 4).is_file()


def test_missing_partner_or_gap_retains_scratch(tmp_path):
    record(tmp_path, "maya")
    assert not list(tmp_path.glob("pair-*.h5"))
    record(tmp_path, "usb650", gap=True)
    for epoch in (1, 2):
        assert not rolling._product(tmp_path, epoch).exists()
        assert all(rolling._raw(tmp_path, s, epoch).is_file() for s in rolling.STATIONS)


def test_failed_publication_preserves_both_sources(tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(rolling, "compact_ready", lambda *args: None)
        for station in rolling.STATIONS:
            record(tmp_path, station)

    def disk_error(_):
        raise OSError("volume full")

    monkeypatch.setattr(rolling.os, "fsync", disk_error)
    with pytest.raises(OSError, match="volume full"):
        rolling.compact_one(tmp_path, 2)
    assert not rolling._product(tmp_path, 2).exists()
    assert all(rolling._raw(tmp_path, s, 2).exists() for s in rolling.STATIONS)
