"""Load models.yaml, engines.yaml and suites.yaml and resolve model paths on this machine."""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load(name: str) -> dict:
    with open(ROOT / name) as f:
        return yaml.safe_load(f)


def resolve(path: str | None) -> str | None:
    """Expand ~ and globs; return the newest match, or None when nothing is on disk."""
    if not path:
        return None
    hits = sorted(glob.glob(os.path.expanduser(path)))
    return hits[-1] if hits else None


@dataclass
class Model:
    id: str
    model: str
    format: str
    role: str
    tier: str
    path: str | None
    quant: str = ""
    family: str = ""
    drafts: dict = field(default_factory=dict)

    @property
    def local_path(self) -> str | None:
        return resolve(self.path)

    @property
    def present(self) -> bool:
        return self.local_path is not None


def models() -> list[Model]:
    keep = {"id", "model", "format", "role", "tier", "path", "quant", "family", "drafts"}
    return [Model(**{k: v for k, v in m.items() if k in keep and v is not None}) for m in load("models.yaml")["models"]]


def engines() -> dict:
    return load("engines.yaml")["engines"]


def suites() -> dict:
    return load("suites.yaml")["suites"]


def engines_for(m: Model, suite: dict, all_engines: dict) -> list[str]:
    names = suite["engines"]
    if names == ["fastest"]:
        return ["fastest"]
    out = []
    for n in names:
        e = all_engines[n]
        if m.format in e["formats"] and m.role in e.get("roles", ["chat", "decision"]):
            out.append(n)
    return out
