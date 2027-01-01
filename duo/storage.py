"""Fájltárolás: kézzel is szerkeszthető szöveg- és JSON-fájlok."""

import json
import os
from pathlib import Path


def write_text(path: Path, text: str) -> None:
    """Előbb ideiglenes fájlba ír, így megszakadás esetén sem marad félkész fájl."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(read_text(path))
    except ValueError as e:
        raise ValueError(f"Sérült fájl: {path}. Javítsd ki vagy nevezd át.") from e


def save_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=1))
