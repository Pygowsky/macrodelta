"""Serves the built frontend from frontend/dist. Not gated: the login page has to load, and the bundle holds no match data."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .db import ROOT

DIST = ROOT / "frontend" / "dist"

router = APIRouter()


@router.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def frontend(path: str):
    """A built file, or index.html for any other page address. Unknown /api and /assets paths stay 404."""
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "Not found.")
    # Looking the path up in a listing, rather than joining it to DIST, means it can never leave the folder.
    files = {f.relative_to(DIST).as_posix(): f for f in DIST.rglob("*") if f.is_file()}
    if path in files and path != "index.html":
        # Vite puts a content hash in every asset name, so an asset never changes.
        return FileResponse(files[path], headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
    if path.startswith("assets/"):
        raise HTTPException(404, "Not found.")
    if "index.html" not in files:
        raise HTTPException(404, "The web interface is not built. Run npm run build in frontend/.")
    return FileResponse(files["index.html"], headers={"Cache-Control": "no-cache"})
