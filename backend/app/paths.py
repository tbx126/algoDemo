from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALGORITHMS = ROOT / "algorithms"
DATA_ROOT = ROOT / "data"
DATA_DIR = DATA_ROOT / "cat-dog-dataset"
DEHAZE_DATA_DIR = DATA_ROOT / "dehaze-dataset"
UPLOADS = ALGORITHMS / "uploads"
OCR_DATA_DIR = DATA_ROOT / "sroie-ocr-dataset"
CUSTOM_DATA_ROOT = DATA_ROOT / "custom"
