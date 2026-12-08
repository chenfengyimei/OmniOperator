"""Resource names shared by WorkWeb serving, packaging, and deployment."""

from pathlib import Path

WORKWEB_DIRECTORY = "ui/workweb"
WORKWEB_ENTRY_FILES = ("index.html", "feature-directory.json")
WORKWEB_PUBLIC_FILES = (
    "ui/brand-mark.svg",
    "ui/dialog.js",
    "ui/image-data.js",
    "ui/tokens.css",
    "vendor/xterm-addon-fit.js",
    "vendor/xterm.js",
    "vendor/xterm.min.css",
)
WORKWEB_PACKAGE_FILES = (*WORKWEB_PUBLIC_FILES, *(f"{WORKWEB_DIRECTORY}/{name}" for name in WORKWEB_ENTRY_FILES))


def has_workweb_package(assets: Path) -> bool:
    return all((assets / name).is_file() for name in WORKWEB_PACKAGE_FILES)
