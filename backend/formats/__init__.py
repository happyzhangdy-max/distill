"""Output format plugins for Distill extractor.

Auto-discovers all format modules on import so @register_format decorators fire.
Add a new .py file in this directory and it will be auto-loaded.
"""
import importlib
import os

_format_dir = os.path.dirname(__file__)
for f in sorted(os.listdir(_format_dir)):
    if (
        f.endswith(".py")
        and f not in ("__init__.py", "base.py")
        and not f.startswith("_")
    ):
        modname = f[:-3]
        importlib.import_module(f".{modname}", __package__)
