from __future__ import annotations

import re
from pathlib import Path

FRONTEND_ICONS_DIR = Path(__file__).parents[5] / "frontend" / "src" / "icons"
MICROSOFT_INSPIRED_ICON_FILE_PATTERN = re.compile(r"^microsoft-inspired-[a-z0-9-]+\.(?:jsx|tsx|svg|png)$")
FORBIDDEN_DOWNLOADED_ASSET_MARKERS = (
    "microsoft corporation",
    "microsoft product icons",
    "downloaded from microsoft",
    "fabric assets",
    "fluentui-system-icons",
)


def _planned_microsoft_icon_assets() -> list[Path]:
    return [
        path
        for path in FRONTEND_ICONS_DIR.rglob("microsoft-inspired-*")
        if path.is_file() and path.suffix.casefold() in {".jsx", ".tsx", ".svg", ".png"}
    ]


def test_planned_microsoft_product_icon_assets_use_self_drawn_naming_convention() -> None:
    for asset in _planned_microsoft_icon_assets():
        assert MICROSOFT_INSPIRED_ICON_FILE_PATTERN.fullmatch(asset.name.casefold())


def test_planned_microsoft_product_icon_assets_do_not_include_downloaded_official_markers() -> None:
    for asset in _planned_microsoft_icon_assets():
        if asset.suffix.casefold() not in {".svg", ".jsx", ".tsx"}:
            continue
        asset_text = asset.read_text(encoding="utf-8", errors="ignore").casefold()
        assert not any(marker in asset_text for marker in FORBIDDEN_DOWNLOADED_ASSET_MARKERS)
