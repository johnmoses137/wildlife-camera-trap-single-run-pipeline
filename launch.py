"""Set up WildTrack on first use, then run the single-folder pipeline."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ENV_DIR = ROOT / ".venv"
ENV_PYTHON = ENV_DIR / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
STAMP = ENV_DIR / ".requirements-sha256"


def setup():
    if sys.version_info[:2] not in ((3, 11), (3, 12)):
        raise RuntimeError("Install Python 3.11 or 3.12, then run this launcher again.")

    if not ENV_PYTHON.is_file():
        print("Creating a private Python environment...", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(ENV_DIR)], check=True)

    requirements = ROOT / "requirements.txt"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if not STAMP.is_file() or STAMP.read_text().strip() != digest:
        print("Installing required packages (first run may take several minutes)...", flush=True)
        subprocess.run([str(ENV_PYTHON), "-m", "pip", "install", "-r", str(requirements)], check=True)
        subprocess.run([str(ENV_PYTHON), "-m", "pip", "check"], check=True)
        STAMP.write_text(digest + "\n")


def main():
    parser = argparse.ArgumentParser(description="Set up and run WildTrack.")
    parser.add_argument("--images", help="Folder of camera-trap images")
    parser.add_argument("--output", help="New folder for results")
    parser.add_argument("--mode", choices=["combined", "separate"], help="How to organize nested results")
    args, other_options = parser.parse_known_args()

    image_text = (args.images or input("Input image folder: ")).strip().strip('"')
    output_text = (args.output or input("New output folder: ")).strip().strip('"')
    if not image_text or not output_text:
        parser.error("Enter both an input image folder and an output folder.")
    images = Path(image_text).expanduser().resolve()
    output = Path(output_text).expanduser().resolve()
    if not images.is_dir():
        parser.error(f"Input image folder does not exist: {images}")
    if output == images or images in output.parents:
        parser.error("Choose an output folder outside the input image folder.")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("Choose a new or empty output folder to avoid mixing results from runs.")

    mode = args.mode
    if mode is None and not (args.images and args.output):
        while mode is None:
            choice = input("Results: [1] One combined report (default)  [2] Separate results by camera folder: ").strip()
            mode = {"": "combined", "1": "combined", "2": "separate"}.get(choice)
            if mode is None:
                print("Enter 1 or 2.")
    mode_flag = "--per-image-folder" if mode == "separate" else "--single-folder"

    setup()
    print("Starting WildTrack. The model downloads automatically on first use.", flush=True)
    subprocess.run(
        [str(ENV_PYTHON), str(ROOT / "main.py"), "--images", str(images),
         "--output", str(output), mode_flag, *other_options],
        cwd=ROOT, check=True,
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
        print(f"WildTrack could not finish: {error}", file=sys.stderr)
        sys.exit(1)
