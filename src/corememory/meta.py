"""CoreMemory package metadata and attribution constants.

Created by Hüseyin Pehlivan (Pehlivan Core)
- https://pehlivancore.com
- https://huseyinpehlivan.com
- https://github.com/Huseyinpehlivan
Licensed under the MIT License.
"""

from __future__ import annotations

APP_NAME = "CoreMemory"
APP_SLUG = "corememory"
VERSION = "0.2.0"
LICENSE_NAME = "MIT"

AUTHOR_NAME = "Hüseyin Pehlivan"
ORGANIZATION_NAME = "Pehlivan Core"
GITHUB_HANDLE = "github.com/Huseyinpehlivan"
GITHUB_URL = "https://github.com/Huseyinpehlivan"
PRIMARY_DOMAIN = "pehlivancore.com"
PRIMARY_URL = "https://pehlivancore.com"
AUTHOR_DOMAIN = "huseyinpehlivan.com"
AUTHOR_URL = "https://huseyinpehlivan.com"


def attribution_line() -> str:
    """Return a concise single-line attribution banner for CLI and HTML outputs."""
    return (
        f"{APP_NAME} v{VERSION} ({LICENSE_NAME}) · {AUTHOR_NAME} · "
        f"{PRIMARY_DOMAIN} · {AUTHOR_DOMAIN} · {GITHUB_HANDLE}"
    )


def metadata_dict() -> dict[str, str]:
    """Return structured package metadata suitable for JSON/MCP inspection."""
    return {
        "name": APP_NAME,
        "version": VERSION,
        "license": LICENSE_NAME,
        "author": AUTHOR_NAME,
        "organization": ORGANIZATION_NAME,
        "homepage": PRIMARY_URL,
        "portfolio": AUTHOR_URL,
        "github": GITHUB_URL,
    }
