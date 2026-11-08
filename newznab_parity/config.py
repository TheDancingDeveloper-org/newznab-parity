"""Indexer configuration: loaded from a YAML file or from environment variables.

Nothing is hard-coded. One indexer is the *target* (the one under test); the
others are *references* (known-good Newznab indexers to compare against).

YAML file (path given by ``--parity-config=FILE`` or ``NEWZNAB_PARITY_CONFIG``)::

    target:
      name: MyIndexer
      url: https://indexer.example/api
      apikey: ${MY_INDEXER_KEY}      # ${VAR} is expanded from the environment
    references:
      - name: RefOne
        url: https://ref-one.example/api
        apikey: ${REF_ONE_KEY}
        extended: true               # optional, adds extended=1

Environment variables (used when no file is given)::

    NEWZNAB_TARGET_URL, NEWZNAB_TARGET_KEY, NEWZNAB_TARGET_NAME (optional)
    NEWZNAB_REF_1_URL, NEWZNAB_REF_1_KEY, NEWZNAB_REF_1_NAME (optional)
    NEWZNAB_REF_2_URL, ...           (up to NEWZNAB_REF_9_*)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode


@dataclass
class Indexer:
    name: str
    base_url: str
    api_key: str
    extended: bool = False  # whether to add &extended=1

    def api_url(self, params: dict) -> str:
        p = {"apikey": self.api_key, **params}
        if self.extended:
            p["extended"] = "1"
        return f"{self.base_url}?{urlencode(p)}"

    def __repr__(self) -> str:  # never show the key
        return f"Indexer(name={self.name!r}, base_url={self.base_url!r})"


@dataclass
class ParityConfig:
    target: Indexer
    references: list

    @property
    def all_indexers(self) -> list:
        return [self.target, *self.references]


class ConfigError(Exception):
    pass


_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _expand(value: str) -> str:
    def sub(m: re.Match) -> str:
        name = m.group(1)
        if name not in os.environ:
            raise ConfigError(f"config references unset environment variable {name}")
        return os.environ[name]

    return _VAR.sub(sub, str(value))


def _indexer_from_mapping(data: dict, default_name: str) -> Indexer:
    url = data.get("url")
    key = data.get("apikey")
    if not url or not key:
        raise ConfigError(f"{default_name}: both 'url' and 'apikey' are required")
    return Indexer(
        name=str(data.get("name") or default_name),
        base_url=_expand(url),
        api_key=_expand(key),
        extended=bool(data.get("extended", False)),
    )


def load_from_file(path: Path) -> ParityConfig:
    import yaml

    data = yaml.safe_load(path.read_text()) or {}
    if "target" not in data:
        raise ConfigError(f"{path}: missing 'target'")
    target = _indexer_from_mapping(data["target"], "Target")
    refs = [
        _indexer_from_mapping(r, f"Reference{i}")
        for i, r in enumerate(data.get("references") or [], start=1)
    ]
    return ParityConfig(target=target, references=refs)


def load_from_env(env=os.environ) -> Optional[ParityConfig]:
    url = env.get("NEWZNAB_TARGET_URL")
    key = env.get("NEWZNAB_TARGET_KEY")
    if not url or not key:
        return None
    target = Indexer(
        name=env.get("NEWZNAB_TARGET_NAME") or "Target",
        base_url=url,
        api_key=key,
        extended=env.get("NEWZNAB_TARGET_EXTENDED") == "1",
    )
    refs = []
    for i in range(1, 10):
        r_url = env.get(f"NEWZNAB_REF_{i}_URL")
        r_key = env.get(f"NEWZNAB_REF_{i}_KEY")
        if not r_url or not r_key:
            continue
        refs.append(
            Indexer(
                name=env.get(f"NEWZNAB_REF_{i}_NAME") or f"Reference{i}",
                base_url=r_url,
                api_key=r_key,
                extended=env.get(f"NEWZNAB_REF_{i}_EXTENDED") == "1",
            )
        )
    return ParityConfig(target=target, references=refs)


def load_config(path: Optional[str]) -> Optional[ParityConfig]:
    """Load from ``path`` (or NEWZNAB_PARITY_CONFIG), else from the environment."""
    path = path or os.environ.get("NEWZNAB_PARITY_CONFIG")
    if path:
        cfg = load_from_file(Path(path))
    else:
        cfg = load_from_env()
    if cfg is not None:
        names = [i.name for i in cfg.all_indexers]
        if len(set(names)) != len(names):
            raise ConfigError(f"indexer names must be unique, got {names}")
    return cfg
