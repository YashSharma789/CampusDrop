"""Container entrypoint. No authentication endpoints until storage is configured."""

import os

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, FileResponse


def application():
    if os.getenv("DATABASE_URL"):
        from app import app

        return app
    if not os.getenv("RENDER"):
        raise RuntimeError("Set DATABASE_URL before starting CampusDrop in Docker.")
    setup = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @setup.get("/health")
    def status():
        return {"status": "awaiting_database"}

    @setup.get("/icon.svg")
    def icon():
        return FileResponse("static/icon.svg")

    @setup.get("/", response_class=HTMLResponse)
    def landing():
        return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CampusDrop • Campus parcel pickup</title><link rel="icon" href="/icon.svg">
<style>
body{margin:0;min-height:100svh;display:grid;place-items:center;color:#dbe7fe;
background:radial-gradient(ellipse at 80% 0%,#194293,transparent 72%),#081536;font:17px/1.6 system-ui}
main{width:min(85vw,680px);padding:3rem 0}header{display:flex;align-items:center;font-size:26px;font-weight:bold;letter-spacing:-1px}
img{width:34px;margin-right:12px}span,small{color:#f3cd88}
h1{font-size:clamp(38px,7vw,70px);line-height:1.06;letter-spacing:-.045em;margin:54px 0 24px}
section{border-left:3px solid #f3cd88;padding:14px 22px;background:#18356480;margin-top:42px}
small{font:600 13px monospace;letter-spacing:.1em}p{max-width:52ch;margin:.5rem 0}
</style></head><body><main><header><img src="/icon.svg" alt="">Campus<span>Drop</span></header>
<h1>Campus parcel pickup</h1><p>Register an expected delivery, check when it reaches campus and choose who can collect it.</p>
<section><small>SETUP IN PROGRESS</small><p>Sign-in and pickup passes are currently unavailable. For an urgent collection, contact your campus parcel desk.</p></section>
</main></body></html>"""

    return setup


if __name__ == "__main__":
    uvicorn.run(
        application(),
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        access_log=False,
    )
