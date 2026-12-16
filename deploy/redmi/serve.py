import sys, os, hmac, re
from pathlib import Path
from time import perf_counter
sys.path.insert(0,"/opt/mi")
key=Path("/run/api-key").read_text().strip()
if not re.fullmatch("[a-f0-9]{64}",key): raise RuntimeError("Missing API key")
os.environ.update(DB_ENABLED="true",DATABASE_URL="postgresql+psycopg://dev_user@/mi_attendance?host=/run/pg",API_KEY=key,CORS_ORIGINS="http://127.0.0.1:8000")
from backend.main import app
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
import uvicorn
@app.middleware("http")
async def protect(request, call_next):
    started = perf_counter()
    public = "attendance.bhoomijalasandharan.com"
    path = request.url.path
    if request.url.hostname == public:
        if request.headers.get("x-forwarded-proto") != "https":
            if request.method == "GET" and path in ("/", "/attendance", "/attendance/"):
                return RedirectResponse(f"https://{public}/attendance/", status_code=308)
            return Response(status_code=403)
        if path in ("/", "/attendance"):
            return RedirectResponse("/attendance/")
        if not path.startswith(("/attendance/", "/api/v1/attendance/")):
            return Response(status_code=404)
    if path.startswith("/api/") and not hmac.compare_digest(
        request.headers.get("X-API-Key", "").encode(), key.encode()
    ):
        response = JSONResponse({"detail": "Missing or invalid X-API-Key"}, status_code=401)
    else:
        response = await call_next(request)
    response.headers["Server-Timing"] = f"app;dur={(perf_counter() - started) * 1000:.1f}"
    asset = path in {"/attendance/styles.css", "/attendance/app.js", "/attendance/config.js"}
    response.headers["Cache-Control"] = (
        "private, max-age=300" if asset and response.status_code == 200 else "no-store"
    )
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.hostname == public:
        response.headers["Strict-Transport-Security"] = "max-age=86400"
    return response
app.mount("/attendance",StaticFiles(directory="workflows/attendance/frontend",html=True))
uvicorn.run(app,host="127.0.0.1",port=8000,access_log=False,proxy_headers=False,timeout_keep_alive=30)
