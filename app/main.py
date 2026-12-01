import os, sqlite3, asyncio, time, secrets
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(os.getenv("CONFIG_DIR", "./config"))
ROOT.mkdir(parents=True, exist_ok=True)
DB = ROOT / "zenarr.db"
security = HTTPBasic()

def auth(c: HTTPBasicCredentials = Depends(security)):
    password = os.getenv("ZENARR_PASSWORD", "")
    if not password or password == "replace-with-a-long-random-password" or not secrets.compare_digest(c.password.encode(), password.encode()) or c.username != "admin":
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate":"Basic"})

def db():
    return sqlite3.connect(DB)

class Settings(BaseModel):
    min_gb: float = Field(3, gt=0)
    max_gb: float = Field(4, gt=0)
    quota_tb: float = Field(10, gt=0)
    reserve_tb: float = Field(2, ge=0)
    concurrency: int = Field(10, ge=1, le=100)
    interval_minutes: int = Field(15, ge=15)
    freeleech: str = Field("prefer", pattern="^(ignore|prefer|only)$")
    category: str = "Divers"
    dry_run: bool = True

status = {"profile": None, "error": None}

async def poll():
    while True:
        key = os.getenv("C411_API_KEY")
        if key:
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    r = await client.get("https://c411.org/api/user/profile", headers={"Authorization": "Bearer " + key})
                    r.raise_for_status()
                    p = r.json()
                z = p["zen"]
                status.update(profile={"balance": z["balance"], "earned": z["totalEarned"], "spent": z["totalSpent"], "level": p["level"]["level"], "allowed": p["download"]["allowed"], "freeleech": p["freeleech"]["active"], "treeBonusBp": (p.get("class") or {}).get("treeBonusBp",0)}, error=None)
                with db() as c:
                    c.execute("INSERT OR REPLACE INTO history VALUES (?,?,?,?)", (int(time.time())//300*300,z["balance"],z["totalEarned"],z["totalSpent"]))
            except httpx.HTTPStatusError as e:
                status.update(profile=None,error="C411 HTTP "+str(e.response.status_code))
            except Exception:
                status.update(profile=None,error="Profile unavailable")
        else:
            status.update(profile=None,error="C411_API_KEY not configured")
        await asyncio.sleep(60)

@asynccontextmanager
async def lifespan(app):
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS history (ts INTEGER PRIMARY KEY, balance INTEGER, earned INTEGER, spent INTEGER)")
        c.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, data TEXT)")
    task = asyncio.create_task(poll())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

app = FastAPI(title="Zenarr", version="0.1.0-alpha", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

@app.get("/", dependencies=[Depends(auth)])
def home():
    return FileResponse(Path(__file__).with_name("index.html"))

@app.get("/api/status", dependencies=[Depends(auth)])
def get_status():
    return status

@app.get("/api/history", dependencies=[Depends(auth)])
def history():
    with db() as c:
        return [dict(zip(("ts","balance","earned","spent"), row)) for row in c.execute("SELECT * FROM history ORDER BY ts DESC LIMIT 2016")]

@app.get("/api/settings", dependencies=[Depends(auth)])
def get_settings():
    with db() as c:
        row = c.execute("SELECT data FROM settings WHERE id=1").fetchone()
    return Settings.model_validate_json(row[0]) if row else Settings()

@app.put("/api/settings", dependencies=[Depends(auth)])
def set_settings(s: Settings):
    if s.min_gb > s.max_gb or not s.dry_run:
        raise HTTPException(400, "Invalid size range or dry run disabled; alpha is read-only")
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES (1,?)",(s.model_dump_json(),))
    return s

@app.get("/api/qbittorrent", dependencies=[Depends(auth)])
async def qb():
    url = os.getenv("QB_URL","").rstrip("/")
    if not url:
        raise HTTPException(503,"QB_URL not configured")
    try:
        async with httpx.AsyncClient(base_url=url, timeout=15) as c:
            r = await c.post("/api/v2/auth/login",data={"username":os.getenv("QB_USERNAME",""),"password":os.getenv("QB_PASSWORD","")})
            r.raise_for_status()
            if r.text.strip() != "Ok.": raise ValueError()
            r = await c.get("/api/v2/torrents/info",params={"category":get_settings().category})
            r.raise_for_status()
            rows = r.json()
            return {"count":len(rows),"bytes":sum(int(x.get("size",0)) for x in rows),"seeding":sum(x.get("progress")==1 for x in rows)}
    except Exception:
        raise HTTPException(502,"qBittorrent connection failed")

from app.selection import Candidate, select

class ManifestEntry(BaseModel):
    infohash: str
    size: int = Field(gt=0)
    category: int
    authorized: bool = False
    freeleech: bool = False

class Simulation(BaseModel):
    candidates: list[ManifestEntry] = Field(max_length=1000)
    free_bytes: int = Field(ge=0)
    used_bytes: int = Field(ge=0)
    active_downloads: int = Field(ge=0)
    existing_hashes: list[str] = Field(default_factory=list, max_length=100000)

@app.post("/api/simulation", dependencies=[Depends(auth)])
def simulate(request: Simulation):
    profile = status.get("profile")
    if not profile:
        raise HTTPException(503, "C411 profile unavailable")
    chosen = select([Candidate(**c.model_dump()) for c in request.candidates],
                    get_settings(), existing_hashes=request.existing_hashes,
                    used_bytes=request.used_bytes, free_bytes=request.free_bytes,
                    active_downloads=request.active_downloads,
                    account_freeleech=profile["freeleech"],
                    download_allowed=profile["allowed"])
    return {"dry_run": True, "count": len(chosen),
            "bytes": sum(c.size for c in chosen),
            "selected": [c.infohash for c in chosen],
            "note": "User-supplied manifest and capacity; no live downloads."}
