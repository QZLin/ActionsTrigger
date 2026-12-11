"""Shared handler results and configuration mappings."""

from dataclasses import dataclass, field
from typing import Any

@dataclass
class ResultData:
    ok: bool
    unit_data: dict = field(default_factory=dict)


class AttrDict(dict):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(kwargs)

    @staticmethod
    def from_dict(v: dict) -> 'AttrDict':
        r = AttrDict()
        r.update(v)
        return r

    def __getattr__(self, item: str) -> Any:
        return self[item] if item in self else None

    def __setattr__(self, key: str, value: Any) -> None:
        self[key] = value
