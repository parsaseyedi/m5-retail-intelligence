import csv
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "data" / "raw"
for name, expected in {"calendar.csv": 1969, "sell_prices.csv": 6841121,
                       "sales_train_evaluation.csv": 30490}.items():
    with (root / name).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        cols = next(reader)
        count = sum(1 for _ in reader)
    if count != expected:
        raise ValueError(f"{name}: expected {expected}, found {count}")
    if name.startswith("sales") and cols[6:] != [f"d_{i}" for i in range(1, 1942)]:
        raise ValueError("Invalid sales day columns")
    print(f"{name}: {count:,} rows, {len(cols):,} columns")