"""M5 hierarchy: exactly one group per bottom series at each level."""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix

# Official order and expected group counts for the complete M5 dataset.
LEVELS = (
    ("total", (), 1),
    ("state", ("state_id",), 3),
    ("store", ("store_id",), 10),
    ("category", ("cat_id",), 3),
    ("department", ("dept_id",), 7),
    ("state_category", ("state_id", "cat_id"), 9),
    ("state_department", ("state_id", "dept_id"), 21),
    ("store_category", ("store_id", "cat_id"), 30),
    ("store_department", ("store_id", "dept_id"), 70),
    ("item", ("item_id",), 3049),
    ("item_state", ("item_id", "state_id"), 9147),
    ("item_store", ("item_id", "store_id"), 30490),
)


@dataclass(frozen=True)
class Level:
    name: str
    keys: tuple
    matrix: csr_matrix


def make_hierarchy(metadata, require_m5=True):
    """Metadata is an ordered sequence of mappings aligned to matrix rows."""
    n = len(metadata)
    if n == 0:
        raise ValueError("Empty hierarchy.")
    levels = []
    for name, columns, expected in LEVELS:
        row_keys = [tuple(row[c] for c in columns) for row in metadata]
        keys = tuple(sorted(set(row_keys)))
        index = {key: i for i, key in enumerate(keys)}
        codes = np.array([index[key] for key in row_keys], dtype=np.int32)
        matrix = csr_matrix(
            (np.ones(n, dtype=np.int32), (codes, np.arange(n))),
            shape=(len(keys), n),
        )
        if require_m5 and len(keys) != expected:
            raise ValueError(f"{name}: expected {expected} groups, got {len(keys)}")
        if name == "item_store" and len(keys) != n:
            raise ValueError("Duplicate bottom-level item-store keys.")
        if not np.all(np.asarray(matrix.sum(axis=0)).ravel() == 1):
            raise ValueError(f"Invalid membership at level {name}")
        levels.append(Level(name, keys, matrix))
    if require_m5 and sum(len(level.keys) for level in levels) != 42840:
        raise ValueError("Expected exactly 42,840 hierarchical series.")
    return levels
