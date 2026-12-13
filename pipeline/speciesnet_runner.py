# ===============================================================
# SPECIESNET RUNNER
# ===============================================================
# Wraps the SpeciesNet model call as a subprocess.
# This is the adapter layer — only file that talks to SpeciesNet.
# ===============================================================

import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def discover_images(images_dir: Path, recursive: bool = True) -> list[Path]:
    """List supported source images, excluding Jupyter checkpoint copies."""
    iterator = images_dir.rglob("*") if recursive else images_dir.iterdir()
    return sorted(
        p.absolute() for p in iterator
        if p.suffix.lower() in IMAGE_EXTENSIONS
        and not any(part.startswith(".") for part in p.relative_to(images_dir).parts)
        and "checkpoint" not in p.name.lower()
        and p.is_file()
    )


def camera_folder(path: Path, root: Path, depth: int | None = None) -> Path:
    """Resolve the camera directory for an image within the selected tree."""
    parts = path.relative_to(root).parent.parts
    if depth is not None:
        if len(parts) < depth:
            raise ValueError(f"Image is above the requested camera depth ({depth}): {path}")
        return root.joinpath(*parts[:depth])
    for index, part in enumerate(parts):
        if part.casefold() == "dcim" or re.fullmatch(r"\d{3}_[A-Za-z0-9]{4,5}", part):
            return root.joinpath(*parts[:index])
    return path.parent


def run_speciesnet(
    images_dir: Path,
    output_dir: Path,
    country: str = None,
    recursive: bool = True,
    source_images: list[Path] | None = None,
) -> Path:
    """
    Run SpeciesNet inference on a folder of images.
    Returns path to the predictions JSON file.
    """
    images_dir = Path(images_dir).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    images = discover_images(images_dir, recursive=recursive) if source_images is None else source_images

    if not images:
        raise ValueError(f"No image files found under: {images_dir}")

    # Output JSON named after the input folder
    json_filename = f"{images_dir.name}_predictions.json"
    pred_json = output_dir / json_filename

    # Use the same Python interpreter that's running this script
    python_exec = sys.executable

    cmd = [
        python_exec,
        "-m", "speciesnet.scripts.run_model",
        "--predictions_json", str(pred_json),
        "--bypass_prompts",
        "--progress_bars"
    ]

    if country:
        cmd.extend(["--country", country])

    print(f"\n Running SpeciesNet on: {images_dir.name}")
    print(f" Images queued: {len(images):,} in {len({p.parent for p in images}):,} folders")
    print(f" Country filter: {country or 'none'}")
    print(f" Output JSON: {pred_json}")

    # A manifest keeps nested paths explicit and avoids shell argument limits.
    with TemporaryDirectory(prefix="wildtrack-images-") as temp:
        manifest = Path(temp) / "images.txt"
        if any("\n" in str(p) or "\r" in str(p) for p in images):
            raise ValueError("Image paths cannot contain line breaks.")
        manifest.write_text("".join(f"{p}\n" for p in images), encoding="utf-8")
        proc = subprocess.run([*cmd, "--filepaths_txt", str(manifest)], check=False)

    if proc.returncode != 0:
        raise RuntimeError(f"SpeciesNet failed with return code {proc.returncode}")

    if not pred_json.exists() or pred_json.stat().st_size == 0:
        raise RuntimeError(f"predictions JSON missing or empty: {pred_json}")

    predictions = json.loads(pred_json.read_text(encoding="utf-8"))["predictions"]
    expected = set(images)
    received = {Path(pred["filepath"]).absolute() for pred in predictions}
    missing = expected - received
    unexpected = received - expected
    failed = [pred for pred in predictions if pred.get("failures")]
    if missing or unexpected or len(predictions) != len(expected) or failed:
        example = next(iter(sorted(missing)), None)
        raise RuntimeError(
            f"SpeciesNet output is incomplete or inconsistent: expected {len(expected):,} images, "
            f"received {len(predictions):,} rows ({len(missing):,} missing, "
            f"{len(unexpected):,} unexpected, {len(failed):,} with model failures)."
            + (f" Example missing image: {example}" if example else "")
        )
    print(f" Verified predictions for all {len(expected):,} queued images.")
    print(f" SpeciesNet complete → {pred_json}")
    return pred_json
