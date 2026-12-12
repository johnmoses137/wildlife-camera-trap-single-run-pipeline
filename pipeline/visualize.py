"""Create research and review charts from one dataset's completed predictions."""

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import pandas as pd


EVENT_KEY = ["site_id", "camera_id", "cluster_id"]
NON_WILDLIFE = {"blank", "human", "vehicle", "no cv result", "unknown"}


def save_chart(fig, destination, name):
    fig.savefig(destination / name, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def write_report(destination, rows, originals, blank, review, evidence, counts, starts, threshold):
    def source_frame(frame):
        return frame.get("parent_image", frame["image"]).fillna(frame["image"])

    evidence = evidence.assign(source_frame=source_frame(evidence))
    photo_counts = evidence.groupby(["species_level", "common_name", *EVENT_KEY], dropna=False)["source_frame"].nunique()
    photo_counts = photo_counts.groupby(level=[0, 1]).sum()
    by_label = {}
    for key, matches in evidence.groupby(["species_level", "common_name", *EVENT_KEY], dropna=False):
        rank, label, site, camera, cluster = key
        timestamp = matches["event_start"].iloc[0]
        event_id = " / ".join(str(value) for value in (site, camera, cluster) if pd.notna(value))
        by_label.setdefault((rank, label), []).append({
            "id": event_id,
            "start": timestamp.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(timestamp) else "",
            "images": sorted(set(matches["source_frame"].dropna())),
        })
    labels = [
        {"label": record.common_name, "species": bool(record.species_level),
         "photos": int(photo_counts.loc[(record.species_level, record.common_name)]),
         "events": sorted(by_label[(record.species_level, record.common_name)],
                          key=lambda event: (not event["start"], event["start"]))}
        for record in counts.itertuples()
    ]

    flagged = review.assign(source_frame=source_frame(review))
    blank_frames = rows.loc[originals & blank].assign(
        below_score_threshold=False, broad_label=False, unclassified=False,
        source_frame=lambda frame: frame["image"],
    )
    review_rows = []
    for row in pd.concat([flagged, blank_frames]).itertuples():
        reasons = [
            name for flag, name in [
                (row.below_score_threshold, "Below score threshold"),
                (row.broad_label, "Broad wildlife label"),
                (row.unclassified, "Unclassified"),
            ] if flag
        ]
        score = pd.to_numeric(row.prediction_score, errors="coerce")
        review_rows.append([
            str(row.source_frame) if pd.notna(row.source_frame) else "Unavailable",
            str(row.capture_ts) if pd.notna(row.capture_ts) else "Unavailable",
            str(row.common_name) if pd.notna(row.common_name) else "Unclassified",
            f"{score:.3f}" if pd.notna(score) else "Unavailable",
            ", ".join(reasons) or "Predicted blank",
        ])

    timestamps = starts.dropna()
    period = (f"{timestamps.min():%Y-%m-%d} to {timestamps.max():%Y-%m-%d}"
              if len(timestamps) else "Capture date range unavailable")
    cameras = sorted(rows["camera_id"].dropna().astype(str).unique())
    frame_count = int(originals.sum())
    blank_count = int((originals & blank).sum())
    data = {
        "scope": f"Camera: {', '.join(cameras) or 'Unavailable'}  ·  {period}",
        "stats": [
            ["Original frames", frame_count], ["Camera events", len(starts)],
            ["Crop predictions", int((~originals).sum())],
            ["Predicted blank frames", f"{blank_count / frame_count:.0%}" if frame_count else "Unavailable"],
        ],
        "labels": labels,
        "review": review_rows,
        "threshold": threshold,
    }
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=True).replace("<", chr(92) + "u003c")
    (destination / "camera_report.html").write_text(
        template.replace("__REPORT_DATA__", payload), encoding="utf-8"
    )


def create_visualizations(result_csv: Path, out_root: Path, review_threshold=0.7):
    """Summarize one run. Count each label once per event, including crop labels."""
    rows = pd.read_csv(result_csv, low_memory=False)
    destination = out_root / "Visualizations"
    destination.mkdir(parents=True, exist_ok=True)

    if "record_type" in rows:
        originals = rows["record_type"].eq("ORIGINAL")
    else:
        originals = pd.Series(True, index=rows.index)
    label = rows["common_name"].astype("string").str.strip().fillna("")
    normalized = label.str.casefold()
    scored = pd.to_numeric(rows["prediction_score"], errors="coerce")
    low_score = scored.lt(review_threshold)
    taxonomy = rows["label_hierarchy"].astype("string").str.split(";")
    # SpeciesNet hierarchy: UUID; class; order; family; genus; species; common name.
    species = taxonomy.str.get(5).fillna("").str.strip().ne("")
    wildlife = normalized.ne("") & ~normalized.isin(NON_WILDLIFE)
    broad = wildlife & ~species
    unclassified = normalized.isin({"", "unknown", "no cv result"})
    review = rows.loc[(low_score | broad | unclassified) & normalized.ne("blank")].copy()
    review["below_score_threshold"] = low_score
    review["broad_label"] = broad
    review["unclassified"] = unclassified
    review.to_csv(destination / "predictions_to_review.csv", index=False)

    # Keep missing site/camera IDs as part of the key, but never count a missing cluster.
    clustered = rows.assign(common_name=label, species_level=species).dropna(subset=["cluster_id"])
    events = clustered.loc[originals.reindex(clustered.index)].copy()
    events["capture_ts"] = pd.to_datetime(events["capture_ts"], format="mixed", errors="coerce")
    starts = events.groupby(EVENT_KEY, dropna=False)["capture_ts"].min()
    evidence = clustered.loc[wildlife.reindex(clustered.index)].merge(
        starts.rename("event_start").reset_index(), on=EVENT_KEY, how="inner"
    )
    labels = evidence.drop_duplicates(EVENT_KEY + ["common_name", "species_level"])
    counts = (
        labels.groupby(["species_level", "common_name"]).size()
        .rename("events").reset_index().sort_values("events", ascending=False)
    )
    counts.to_csv(destination / "events_by_label.csv", index=False)

    fig, axes = plt.subplots(1, 2, figsize=(11, 6), layout="constrained")
    fig.suptitle("Wildlife predictions by camera event", fontsize=16, fontweight="bold")
    fig.supxlabel("Each label counts once per group of nearby captures. A group can contain several animals.", fontsize=10)
    for ax, rank, title, color in zip(
        axes, [True, False], ["Species-level labels", "Broader labels"], ["#176b61", "#8c571a"]
    ):
        top = counts[counts["species_level"] == rank].head(12)
        ax.set_title(title, loc="left")
        ax.set_xlabel("Distinct events with label")
        if top.empty:
            ax.text(0.5, 0.5, "No labels in this group", ha="center", transform=ax.transAxes)
            ax.set_axis_off()
        else:
            bars = ax.barh(top["common_name"], top["events"], color=color, height=0.65)
            ax.bar_label(bars, padding=4)
            ax.set_xlim(0, top["events"].max() * 1.18)
            ax.set_ylim(max(3, len(top)) - 0.5, -0.5)
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    save_chart(fig, destination, "events_by_label.png")

    write_report(destination, rows, originals, normalized.eq("blank"), review, evidence, counts, starts, review_threshold)
    print(f" Visualizations saved to {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create charts from an existing WildTrack CSV.")
    parser.add_argument("csv", type=Path)
    parser.add_argument("--review-threshold", type=float, default=0.7)
    args = parser.parse_args()
    if not 0 <= args.review_threshold <= 1:
        parser.error("--review-threshold must be between 0 and 1.")
    create_visualizations(args.csv, args.csv.parent, args.review_threshold)
