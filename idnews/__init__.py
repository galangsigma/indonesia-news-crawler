"""Polite crawler and media-monitoring reports for Indonesian online news."""

import warnings

# trafilatura imports urllib3's SOCKS module, which warns when PySocks is absent.
# We never use SOCKS proxies, so the warning is noise on every run.
warnings.filterwarnings("ignore", message="SOCKS support in urllib3")

__version__ = "0.1.0"
