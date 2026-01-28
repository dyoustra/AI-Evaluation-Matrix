"""Configuration loading and validation."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Variant:
    """A deployment variant (model configuration)."""
    name: str
    model: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Eval:
    """An evaluation task."""
    name: str
    task: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class Config:
    """Full configuration."""
    sheets_id: str
    worksheet_name: str
    vercel_project: str
    epochs: int
    log_dir: Path
    variants: list[Variant]
    evals: list[Eval]


def load_config(path: str | Path = "config.yaml") -> Config:
    """Load and validate configuration from YAML file."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path) as f:
        raw = yaml.safe_load(f)

    variants = [
        Variant(
            name=v["name"],
            model=v["model"],
            args=v.get("args", {}),
        )
        for v in raw.get("variants", [])
    ]

    evals = [
        Eval(
            name=e["name"],
            task=e["task"],
            args=e.get("args", {}),
        )
        for e in raw.get("evals", [])
    ]

    defaults = raw.get("defaults", {})
    sheets = raw.get("sheets", {})
    vercel = raw.get("vercel", {})

    return Config(
        sheets_id=sheets.get("spreadsheet_id", ""),
        worksheet_name=sheets.get("worksheet_name", "Eval Results"),
        vercel_project=vercel.get("project_name", "ai-eval-matrix"),
        epochs=defaults.get("epochs", 4),
        log_dir=Path(defaults.get("log_dir", "./logs")),
        variants=variants,
        evals=evals,
    )


def get_variant(config: Config, name: str) -> Variant | None:
    """Get a variant by name."""
    for v in config.variants:
        if v.name == name:
            return v
    return None


def get_eval(config: Config, name: str) -> Eval | None:
    """Get an eval by name."""
    for e in config.evals:
        if e.name == name:
            return e
    return None
