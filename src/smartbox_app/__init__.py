"""A local window on the smartbox wire."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("smartbox-app")
except PackageNotFoundError:  # source checkout without an installed distribution
    __version__ = "0.1.0rc1"
