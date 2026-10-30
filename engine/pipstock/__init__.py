"""Pipstock engine: collects market data and news, runs rule-based analysis,
and writes the JSON files the website reads. No machine-learning or AI model
is used anywhere; every number and sentence comes from data plus rules."""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
__version__ = "1.0.0"


def load_config(name):
    with open(os.path.join(ROOT, "config", name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def path(*parts):
    return os.path.join(ROOT, *parts)
