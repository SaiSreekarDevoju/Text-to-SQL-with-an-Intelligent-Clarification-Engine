import csv, json, sqlite3
from pathlib import Path
from .industries import industries
from .generator import generate as build

root = Path(__file__).resolve().parents[2] / "datasets"


def generate(size="medium", output=root):
    build(size, output)


def install(folder, path):
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((folder / "schema.sql").read_text())
        for name in json.loads((folder / "catalog.json").read_text())["tables"]:
            with (folder / (name + ".csv")).open() as file:
                rows = csv.reader(file)
                cols = next(rows)
                db.executemany(
                    f'INSERT INTO "{name}" VALUES ('
                    + ",".join("?" for _ in cols)
                    + ")",
                    ([x or None for x in row] for row in rows),
                )
    db.close()


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--size", choices=["small", "medium", "large"], default="medium")
    p.add_argument("--output", type=Path, default=root)
    a = p.parse_args()
    if a.size == "large" and a.output.resolve() == root:
        p.error("Choose a separate --output directory")
    generate(a.size, a.output)
