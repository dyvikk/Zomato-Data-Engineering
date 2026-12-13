import os
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env", override=False)
DATASET_DIR = Path(os.getenv("ZOMATO_DATASET_DIR", "data/source")).expanduser()
if not DATASET_DIR.is_absolute():
    DATASET_DIR = PROJECT_ROOT / DATASET_DIR

files = [
    "users.csv",
    "reviews.csv",
    "restaurant.csv",
    "food.csv",
    "menu.csv",
    "orders.csv",
    "order_items.csv"
]

for file in files:
    file_path = os.path.join(DATASET_DIR, file)
    print("=" * 60)
    print(f"FILE: {file}")
    print("=" * 60)

    # We use nrows=5 to load only the first 5 rows instantly, keeping RAM usage at ~0
    try:
        df = pd.read_csv(file_path, nrows=5)
        print("Columns:")
        print(df.columns.tolist())
        print(f"\nRows inspected: {len(df)} (maximum 5)")
        print("Values are omitted from this preview to keep personal data out of terminal logs.\n")
    except Exception as e:
        print(f"Error reading {file}: {e}\n")
