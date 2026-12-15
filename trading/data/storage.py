"""Parquet storage with a lineage record.

Plain English: each symbol's daily bars are saved as one Parquet file (a fast,
compressed table format). Next to the data we keep a manifest that records
where every file came from, when, and a fingerprint of its contents, so any
backtest can say exactly which data it used.

Layout:
  storage/bars/daily/<adjustment>/<SYMBOL>.parquet   adjustment = raw | all
  storage/manifest.json
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from trading.config import STORAGE


def bars_path(symbol: str, adjustment: str, root: Path = STORAGE) -> Path:
    # Symbols like BRK.B are safe as filenames; "/" is not, so replace it.
    return root / "bars" / "daily" / adjustment / f"{symbol.replace('/', '_')}.parquet"


def read_bars(symbol: str, adjustment: str, root: Path = STORAGE) -> pl.DataFrame | None:
    """Stored bars, or None if missing. A damaged file is moved aside and treated as
    missing, so the next download re-creates it instead of the whole run crashing."""
    p = bars_path(symbol, adjustment, root)
    if not p.exists():
        return None
    try:
        return pl.read_parquet(p)
    except Exception as exc:
        bad = p.with_suffix(".corrupt")
        p.replace(bad)
        print(f"  WARNING: {p.name} ({adjustment}) unreadable ({exc.__class__.__name__}); "
              f"moved to {bad.name}, will re-download")
        return None


def write_bars(df: pl.DataFrame, symbol: str, adjustment: str, source: str,
               root: Path = STORAGE, manifest: dict | None = None) -> str:
    """Save bars (sorted, de-duplicated by session) and record lineage. Returns content hash.

    Bulk jobs pass `manifest` (a dict from load_manifest) to collect lineage in memory,
    then call save_manifest once at the end, instead of rewriting the file every time."""
    df = df.unique(subset=["session"], keep="last").sort("session")
    p = bars_path(symbol, adjustment, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Atomic write: if the program dies mid-save, the old file (or no file) remains,
    # never a half-written one. replace() is a single rename on the same disk.
    tmp = p.with_suffix(".tmp")
    df.write_parquet(tmp)
    tmp.replace(p)
    digest = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    entry = {
        "source": source,
        "rows": df.height,
        "first": str(df["session"].min()),
        "last": str(df["session"].max()),
        "sha256_16": digest,
        "written_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    key = f"{adjustment}/{symbol}"
    if manifest is not None:
        manifest[key] = entry
    else:
        _update_manifest(root, key, entry)
    return digest


def save_manifest(manifest: dict, root: Path = STORAGE) -> None:
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1, sort_keys=True))
    tmp.replace(root / "manifest.json")


def dataset_version(root: Path = STORAGE) -> str:
    """One fingerprint for the whole dataset, stored with every experiment."""
    m = load_manifest(root)
    blob = json.dumps({k: v["sha256_16"] for k, v in sorted(m.items())}).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def load_manifest(root: Path = STORAGE) -> dict:
    p = root / "manifest.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        print("  WARNING: manifest.json damaged; rebuilding it from the data files")
        rebuild_manifest(root)
        return json.loads(p.read_text())


def rebuild_manifest(root: Path = STORAGE, sources: dict[str, str] | None = None) -> int:
    """Recreate manifest.json from the data files on disk (e.g. after a crash damaged it).
    The write time is taken from each file's modification time."""
    sources = sources or {"raw": "alpaca:sip:daily", "all": "alpaca:sip:daily",
                          "adj": "own:raw+alpaca_corporate_actions"}
    m = {}
    for adj_dir in (root / "bars" / "daily").iterdir():
        for p in adj_dir.glob("*.parquet"):
            try:
                df = pl.read_parquet(p, columns=["session"])
            except Exception:
                p.replace(p.with_suffix(".corrupt"))
                print(f"  WARNING: {adj_dir.name}/{p.name} unreadable; moved aside, will re-download")
                continue
            m[f"{adj_dir.name}/{p.stem.replace('_', '/')}"] = {
                "source": sources.get(adj_dir.name, "unknown"),
                "rows": df.height,
                "first": str(df["session"].min()),
                "last": str(df["session"].max()),
                "sha256_16": hashlib.sha256(p.read_bytes()).hexdigest()[:16],
                "written_utc": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
            }
    tmp = root / "manifest.json.tmp"
    tmp.write_text(json.dumps(m, indent=1, sort_keys=True))
    tmp.replace(root / "manifest.json")
    return len(m)


def _update_manifest(root: Path, key: str, entry: dict) -> None:
    m = load_manifest(root)
    m[key] = entry
    save_manifest(m, root)
