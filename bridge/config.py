from pathlib import Path
import json

import yaml
from jsonschema import validate

ROOT = Path(__file__).resolve().parent.parent
CONFIG_SCHEMA = json.loads(Path(__file__).with_name("config.schema.json").read_text(encoding="utf-8"))
TENANTS = ("healthcare", "logistics", "sales")


def get_config(tenant):
    if tenant not in TENANTS:
        raise KeyError("Unknown deployment")
    config = yaml.safe_load((ROOT / "scenarios" / tenant / "mapping.yaml").read_text(encoding="utf-8"))
    validate(config, CONFIG_SCHEMA)
    if config["tenant"] != tenant:
        raise ValueError("Scenario tenant does not match its directory")
    return config
