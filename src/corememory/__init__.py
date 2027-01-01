"""CoreMemory — Self-hosted Hybrid Software Brain for Multi-Agent Engineering.

Unites three core capabilities in a single lightweight engine:
1. Zero-token Tree-sitter structural code graph (Graphify layer)
2. Bi-temporal multi-agent handoff and decision memory (claude-mem layer)
3. Commit-bound security scan and guardrail memory (Security Brain layer)

Author: Hüseyin Pehlivan (Pehlivan Core)
Web:    https://pehlivancore.com | https://huseyinpehlivan.com
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from .meta import (
    APP_NAME,
    AUTHOR_DOMAIN,
    AUTHOR_NAME,
    AUTHOR_URL,
    GITHUB_HANDLE,
    GITHUB_URL,
    LICENSE_NAME,
    ORGANIZATION_NAME,
    PRIMARY_DOMAIN,
    PRIMARY_URL,
    VERSION,
    attribution_line,
    metadata_dict,
)

__version__ = VERSION
__author__ = AUTHOR_NAME
__license__ = LICENSE_NAME

__all__ = [
    "APP_NAME",
    "AUTHOR_DOMAIN",
    "AUTHOR_NAME",
    "AUTHOR_URL",
    "GITHUB_HANDLE",
    "GITHUB_URL",
    "LICENSE_NAME",
    "ORGANIZATION_NAME",
    "PRIMARY_DOMAIN",
    "PRIMARY_URL",
    "VERSION",
    "__author__",
    "__license__",
    "__version__",
    "attribution_line",
    "metadata_dict",
]
