"""流程配置：config/ops.toml（随仓库）叠加 config/local.toml（本机）。只用标准库。"""
from __future__ import annotations

import copy
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _merge(base: dict, over: dict, where: str = "") -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k not in base:
            raise SystemExit(f"FLOW HUMAN 本机配置里有不认识的项：{where}{k}")
        if isinstance(base[k], dict):
            if not isinstance(v, dict):
                raise SystemExit(f"FLOW HUMAN 本机配置写错了：{where}{k} 应该是一节")
            out[k] = _merge(base[k], v, f"{where}{k}.")
        else:
            out[k] = v
    return out


@dataclass(frozen=True)
class Settings:
    root: Path
    raw: dict

    def path(self, key: str) -> Path:
        p = Path(self.raw["paths"][key]).expanduser()
        return p if p.is_absolute() else (self.root / p)

    @property
    def data(self) -> Path:
        return self.path("data")

    @property
    def work(self) -> Path:
        """计算用的工作数据（mstate 的 --data）。"""
        return self.data / "a-share-market-state-ts"

    @property
    def runtime(self) -> Path:
        return self.path("runtime")

    @property
    def token(self) -> Path:
        return self.path("token")

    def __getitem__(self, k: str) -> dict:
        return self.raw[k]


def load(root: Path = ROOT, local: Path | None = None) -> Settings:
    base = tomllib.loads((root / "config" / "ops.toml").read_text("utf-8"))
    p = local or (Path(os.environ["ASHARE_OPS_LOCAL"]) if os.environ.get("ASHARE_OPS_LOCAL") else root / "config" / "local.toml")
    over = tomllib.loads(p.read_text("utf-8-sig")) if p.is_file() else {}
    return Settings(root, _merge(base, over))
