"""The real app over the invented catalog. Nothing here contacts a shop: pictures are drawn by
the server itself, item links lead to example.com and "Refresh" runs `demo.scrape`."""

import sys
from dataclasses import replace

from fastapi import FastAPI, Request, Response

from demo.drawings import IMAGE_CODE, draw
from salevault.api.app import CallNext, create_app
from salevault.config import Settings, get_settings
from salevault.scraper.sites.registry import SITES


def demo_command(site: str, _headed: bool | None, resume: bool = False) -> list[str]:
    return [sys.executable, "-m", "demo.scrape", site, *(["--resume"] if resume else [])]


def use_local_pictures() -> None:
    """Point every shop's pictures at the app itself, for this process."""
    for code, config in SITES.items():
        SITES[code] = replace(config, image_host="")  # type: ignore[type-var]


def create_demo_app(settings: Settings | None = None) -> FastAPI:
    use_local_pictures()
    app = create_app(settings or get_settings(), scrape_command_factory=demo_command)

    @app.middleware("http")
    async def pictures(request: Request, call_next: CallNext) -> Response:
        path = request.url.path
        found = None if path.startswith(("/api/", "/assets/")) else IMAGE_CODE.search(path)
        if found is None:
            return await call_next(request)
        return Response(
            draw(found[0]),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    return app
