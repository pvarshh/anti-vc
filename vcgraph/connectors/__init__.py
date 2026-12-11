"""Source connectors. Each module here is one source and defines:

SOURCE   short id, also the staging folder name (data/staging/<SOURCE>/)
META     {"name", "url", "license", "as_of"} shown wherever its data is cited
fetch(refresh=False)   download raw data into data/raw/<SOURCE>/ (cached)
parse() -> counts      read raw data, write records with records.StagingWriter

Modules are discovered automatically; adding a file is enough to register one.
"""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType


def all_connectors() -> dict[str, ModuleType]:
    found: dict[str, ModuleType] = {}
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{__name__}.{info.name}")
        if hasattr(mod, "SOURCE") and hasattr(mod, "parse"):
            found[mod.SOURCE] = mod
    return found
