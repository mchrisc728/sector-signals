"""Append-only store. Works on a folder or on s3://bucket/prefix with the same code.

Each series is one Parquet file at observations/series=<id>/data.parquet. A row is
(obs_date, value, first_seen). A value that is later revised is added as a new row
and the old one stays, so `as_of` can show what was known on any past day since
collecting began.
"""
from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pandas as pd

COLUMNS = ["obs_date", "value", "first_seen"]
EXPORT = "export/sector-signals-data.zip"


class Store:
    def __init__(self, root: str, s3=None):
        self.root = str(root).rstrip("/")
        self.s3 = None
        if self.root.startswith("s3://"):
            if s3 is None:
                import boto3
                s3 = boto3.client("s3")
            self.s3 = s3
            self.bucket, _, self.prefix = self.root[5:].partition("/")

    # ----- bytes in and out -----
    def _key(self, path: str) -> str:
        return f"{self.prefix}/{path}" if self.prefix else path

    def read_bytes(self, path: str) -> bytes | None:
        if self.s3:
            try:
                return self.s3.get_object(Bucket=self.bucket, Key=self._key(path))["Body"].read()
            except self.s3.exceptions.NoSuchKey:
                return None
        file = Path(self.root, path)
        return file.read_bytes() if file.exists() else None

    def write_bytes(self, path: str, data: bytes) -> None:
        if self.s3:
            self.s3.put_object(Bucket=self.bucket, Key=self._key(path), Body=data)
            return
        file = Path(self.root, path)
        file.parent.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix(".tmp")
        temporary.write_bytes(data)
        os.replace(temporary, file)  # a crash never leaves half a file

    # ----- observations -----
    def history(self, series_id: str) -> pd.DataFrame:
        raw = self.read_bytes(f"observations/series={series_id}/data.parquet")
        return pd.DataFrame(columns=COLUMNS) if raw is None else pd.read_parquet(io.BytesIO(raw))

    def _save(self, series_id: str, rows: pd.DataFrame) -> None:
        buffer = io.BytesIO()
        # Athena reads microsecond timestamps, not nanosecond ones.
        rows.to_parquet(buffer, index=False, coerce_timestamps="us", allow_truncated_timestamps=True)
        self.write_bytes(f"observations/series={series_id}/data.parquet", buffer.getvalue())

    def as_of(self, series_id: str, when=None) -> pd.Series:
        """The latest value known for each date, or the latest known on `when`."""
        rows = self.history(series_id)
        if when is not None:
            rows = rows[rows["first_seen"] <= pd.Timestamp(when)]
        if rows.empty:
            return pd.Series(dtype=float, name=series_id)
        rows = rows.sort_values("first_seen", kind="stable").drop_duplicates("obs_date", keep="last")
        return rows.set_index("obs_date")["value"].sort_index().rename(series_id)

    def add(self, series_id: str, incoming: pd.Series, now=None) -> dict[str, int]:
        """Adds only new dates and changed values. Running it twice adds nothing."""
        incoming = incoming.dropna()
        if incoming.empty:
            raise ValueError(f"{series_id}: the source returned no rows")
        if incoming.index.has_duplicates:
            raise ValueError(f"{series_id}: the source returned a date twice")
        now = pd.Timestamp(now) if now is not None else pd.Timestamp.now("UTC").tz_localize(None)
        known = self.as_of(series_id).reindex(incoming.index)
        is_new = known.isna()
        is_revised = ~is_new & ((known - incoming).abs() > 1e-9)
        fresh = incoming[is_new | is_revised]
        if len(fresh):
            rows = pd.DataFrame({"obs_date": fresh.index, "value": fresh.values, "first_seen": now})
            old = self.history(series_id)
            merged = rows if old.empty else pd.concat([old, rows], ignore_index=True)
            self._save(series_id, merged)
        return {"new": int(is_new.sum()), "revised": int(is_revised.sum())}

    def export(self, series_ids) -> str:
        """Every row of the given series as one zipped CSV, to carry the data to another computer."""
        parts = [self.history(i).assign(series=i) for i in sorted(series_ids)]
        table = pd.concat([p for p in parts if len(p)], ignore_index=True)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("observations.csv", table[["series", *COLUMNS]].to_csv(index=False))
        self.write_bytes(EXPORT, buffer.getvalue())
        return EXPORT

    def load_export(self, raw: bytes) -> dict[str, int]:
        """Adds an exported file, keeping the day each value was first seen. Loading it twice adds nothing."""
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            table = pd.read_csv(io.BytesIO(z.read("observations.csv")), float_precision="round_trip")
        for column in ("obs_date", "first_seen"):
            table[column] = pd.to_datetime(table[column], format="ISO8601")
        for series_id, rows in table.groupby("series"):
            old = self.history(series_id)
            merged = rows[COLUMNS] if old.empty else pd.concat([old, rows[COLUMNS]], ignore_index=True)
            self._save(series_id, merged.drop_duplicates(["obs_date", "first_seen"]))
        return table.groupby("series").size().to_dict()

    def log_run(self, summary: dict) -> None:
        stamp = summary["started"].replace(":", "").replace("-", "")
        self.write_bytes(f"runs/{stamp}.json", json.dumps(summary, indent=1).encode())
