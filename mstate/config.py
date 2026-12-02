"""读取方案层参数 config/params.yaml。"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_params(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config" / "params.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))
