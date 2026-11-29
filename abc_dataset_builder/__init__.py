"""Reproducible ABC STEP scene dataset builder.

The package deliberately has no import-time dependency on OpenCascade or
Open3D.  Commands that need those packages fail with an actionable message,
while manifest, reporting, and unit-test utilities remain usable everywhere.
"""

from .config import DEFAULT_CONFIG, load_config

__all__ = ["DEFAULT_CONFIG", "load_config"]
__version__ = "0.1.0"
