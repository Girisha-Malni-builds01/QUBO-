"""Dataset loading and validation helpers."""
import json
import pandas as pd
from .models import Container, Package

def load_container(path):
    with open(path, "r", encoding="utf-8") as f:
        return Container(**json.load(f))

def load_packages(path):
    with open(path, "r", encoding="utf-8") as f:
        rows = json.load(f)
    return [Package(**row) for row in rows]

def packages_from_upload(uploaded_file):
    name = uploaded_file.name.lower()
    if name.endswith(".json"):
        rows = json.load(uploaded_file)
    elif name.endswith(".csv"):
        rows = pd.read_csv(uploaded_file).to_dict(orient="records")
    else:
        raise ValueError("Upload a .csv or .json file.")
    required = {"package_id","length","width","height","weight"}
    if not rows:
        raise ValueError("The package dataset is empty.")
    missing = required - set(rows[0])
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")
    packages = []
    for row in rows:
        can_rotate = row.get("can_rotate", True)
        if isinstance(can_rotate, str):
            can_rotate = can_rotate.strip().lower() in {"true","1","yes","y"}
        packages.append(Package(
            package_id=str(row["package_id"]),
            length=int(row["length"]), width=int(row["width"]),
            height=int(row["height"]), weight=float(row["weight"]),
            can_rotate=bool(can_rotate)
        ))
    ids = [p.package_id for p in packages]
    if len(ids) != len(set(ids)):
        raise ValueError("Package IDs must be unique.")
    return packages
