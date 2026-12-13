# ===============================================================
# STEPS 6-7: EXTRACT METADATA AND CLUSTER BY TIME
# ===============================================================
# Extracts EXIF metadata from images and groups detections
# into temporal clusters (wildlife events)
# ===============================================================

import time
from pathlib import Path
import pandas as pd
import exifread
from tqdm import tqdm
from pipeline.speciesnet_runner import camera_folder


def normalize(s):
    """Normalize filename for joining: remove path, lowercase."""
    return Path(str(s)).name.lower()


def extract_exif(p: Path) -> dict:
    """Extract EXIF metadata from a single image file."""
    d = {"FileName": p.name}
    try:
        with open(p, "rb") as f:
            tags = exifread.process_file(f, details=False)
        for k, v in tags.items():
            key = k.split()[-1]
            if key == "JPEGThumbnail":
                continue  # skip large binary thumbnail data
            d[key] = str(v)
    except Exception:
        pass

    # Filesystem timestamp fallback
    try:
        d["FileModifyDate"] = pd.to_datetime(p.stat().st_mtime, unit="s")
    except Exception:
        d["FileModifyDate"] = pd.NaT

    return d


def extract_metadata_and_cluster(
    images_dir: Path,
    pred_csv: Path,
    out_root: Path,
    cluster_minutes: int = 5,
    recursive: bool = True,
    site_id: str = None,
    camera_id: str = None,
    camera_depth: int | None = None,
) -> Path:
    """
    Join predictions with EXIF metadata and apply time-based clustering.
    Returns path to meta_data_clustered.csv
    """
    start = time.time()

    # Read metadata only for images that were actually passed through inference.
    pred = pd.read_csv(pred_csv, dtype=str)
    image_files = [Path(value) for value in pred["filepath"]]
    print(f" Extracting EXIF from {len(image_files):,} predicted images...")
    metadata = []
    for path in tqdm(image_files):
        folder = camera_folder(path, images_dir, camera_depth).relative_to(images_dir)
        nested = folder != Path(".")
        record = extract_exif(path)
        record["filepath"] = str(path)
        record["site_id"] = site_id or (
            (folder.parent.name or images_dir.name) if nested else images_dir.parent.parent.name
        )
        record["camera_id"] = camera_id or (folder.name if nested else images_dir.name)
        # Full relative folder distinguishes identically named cameras under different sites.
        record["subfolder_token"] = folder.as_posix() if nested else images_dir.name
        metadata.append(record)

    joined = pred.merge(pd.DataFrame(metadata), on="filepath", how="left", validate="one_to_one")

    # --- Resolve timestamps (priority order) ---
    joined["capture_ts"]       = pd.NaT
    joined["timestamp_source"] = None

    for col in ["DateTimeOriginal", "DateTimeDigitized", "DateTime"]:
        if col in joined.columns:
            # Camera EXIF timestamps normally use YYYY:MM:DD HH:MM:SS, which
            # pandas does not reliably recognize as a general mixed format.
            ts = pd.to_datetime(
                joined[col], errors="coerce", format="%Y:%m:%d %H:%M:%S"
            )
            unresolved = ts.isna() & joined[col].notna()
            if unresolved.any():
                ts.loc[unresolved] = pd.to_datetime(
                    joined.loc[unresolved, col], errors="coerce", format="mixed"
                )
            # Reject anything outside pandas' valid datetime64[ns] range
            min_ts = pd.Timestamp.min
            max_ts = pd.Timestamp.max
            ts = ts.where((ts >= min_ts) & (ts <= max_ts))
            mask = joined["capture_ts"].isna() & ts.notna()
            joined.loc[mask, "capture_ts"]       = ts[mask]
            joined.loc[mask, "timestamp_source"] = col

    if "FileModifyDate" in joined.columns:
        ts   = pd.to_datetime(joined["FileModifyDate"], errors="coerce")
        mask = joined["capture_ts"].isna() & ts.notna()
        joined.loc[mask, "capture_ts"]       = ts[mask]
        joined.loc[mask, "timestamp_source"] = "FileModifyDate"

    if joined["capture_ts"].isna().all():
        raise ValueError("No valid timestamps found in EXIF or filesystem metadata")

    joined["capture_ts"]   = pd.to_datetime(joined["capture_ts"], errors="coerce")
    joined["capture_date"] = joined["capture_ts"].dt.date

    # --- Time-based clustering ---
    event_source = ["site_id", "camera_id", "subfolder_token"]
    joined = joined.sort_values([*event_source, "capture_ts"])

    gap = (
        joined
        .groupby(event_source)["capture_ts"]
        .diff()
        .dt.total_seconds()
        .div(60)
    )

    joined["cluster_id"] = (gap.isna() | (gap > cluster_minutes)).cumsum()

    # --- Save output ---
    out_csv = out_root / "meta_data_clustered.csv"
    joined.drop(columns=["__key__"], errors="ignore").to_csv(out_csv, index=False)

    print(f" Metadata + clustering complete → {out_csv.name}")
    return out_csv
