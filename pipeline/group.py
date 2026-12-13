# ===============================================================
# STEP 4: GROUP ANNOTATED IMAGES BY SPECIES
# ===============================================================
# Organizes annotated images into species-specific folders
# ===============================================================

import shutil
from pathlib import Path
import pandas as pd


def group_by_species(
    csv_path: Path,
    annotated_dir: Path,
    out_root: Path,
    images_dir: Path = None,
    cropped: tuple[Path, Path] | None = None,
) -> Path:
    """
    Copy annotated images into species-named subfolders.
    Folders are renamed to include count: e.g. 'Deer (45)'
    Returns path to Grouped_Images/ folder.
    """
    grouped = out_root / "Grouped_Images"
    grouped.mkdir(parents=True, exist_ok=True)

    counts = {}

    sources = [(csv_path, annotated_dir, images_dir, "")]
    if cropped is not None:
        crop_csv, crop_annotations = cropped
        sources.append((crop_csv, crop_annotations, None, "CROP_"))

    for predictions, annotations, source_root, prefix in sources:
        for row in pd.read_csv(predictions, keep_default_na=False).itertuples(index=False):
            image = row.image.strip()
            label = row.common_name.strip()
            if not image or not label:
                continue
            if prefix and label.casefold() == "blank":
                continue

            relative = Path(row.filepath).relative_to(source_root) if source_root is not None else Path(image)
            source = annotations / relative
            if not source.is_file():
                continue

            species_dir = grouped / label
            species_dir.mkdir(exist_ok=True)
            counts[label] = counts.get(label, 0) + 1
            filename = f"{prefix}{label}_{counts[label]:03d}_{image}"
            shutil.copy2(source, species_dir / filename)

    # Rename folders to include count
    for sp, c in counts.items():
        src_dir = grouped / sp
        dst_dir = grouped / f"{sp} ({c})"
        if src_dir.exists() and not dst_dir.exists():
            src_dir.rename(dst_dir)

    total = sum(counts.values())
    print(f" Grouped {total} images into {len(counts)} species folders → {grouped.name}")
    return grouped
