import os, sqlite3, asyncio, time, secrets, json
from urllib.parse import urlsplit
import socket, ssl
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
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
    destination_mode: str = Field("custom", pattern="^(default|custom)$")
    torznab_categories: list[int] = Field(default_factory=lambda: [1000,2000,3000,4000,4050,7000,8010], max_length=1000)
    discovery_mode: str = Field("new", pattern="^(new|catalog|both)$")
    dry_run: bool = True

def diagnostic(service, stage, error):
    if isinstance(error, httpx.HTTPStatusError):
        code = error.response.status_code
        hints = {401:"authentication rejected",403:"access forbidden (check permissions or WebUI host/origin restrictions)",404:"API endpoint not found",429:"rate limit reached"}
        reason = "HTTP " + str(code) + " - " + hints.get(code,"unexpected HTTP response")
    elif isinstance(error, httpx.TimeoutException):
        reason = "timeout - check Docker network and firewall"
    elif isinstance(error, httpx.ConnectError):
        causes = []
        current = error
        while current is not None and len(causes)<8:
            causes.append(current)
            current = current.__cause__
        if any(isinstance(x, ssl.SSLError) for x in causes):
            reason = "TLS certificate or handshake error"
        elif any(isinstance(x, socket.gaierror) for x in causes):
            reason = "DNS resolution failed"
        else:
            reason = "connection failed - check DNS, routing, port and firewall"
    elif isinstance(error, json.JSONDecodeError):
        reason = "response is not valid JSON (HTML or proxy response possible)"
    elif isinstance(error, (KeyError, TypeError)):
        reason = "unexpected API response structure"
    elif isinstance(error, httpx.RequestError):
        reason = "HTTP transport failure (" + type(error).__name__ + ")"
    else:
        reason = "unexpected response (" + type(error).__name__ + ")"
    return service + " / " + stage + ": " + reason

status = {"profile": None, "error": None}

async def poll():
    while True:
        key = connection("C411_API_KEY")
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
            except Exception as e:
                status.update(profile=None,error=diagnostic("C411","profile",e))
        else:
            status.update(profile=None,error="C411_API_KEY not configured")
        await asyncio.sleep(60)

@asynccontextmanager
async def lifespan(app):
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS history (ts INTEGER PRIMARY KEY, balance INTEGER, earned INTEGER, spent INTEGER)")
        c.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, data TEXT)")
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS planner (id INTEGER PRIMARY KEY, activated INTEGER, running INTEGER, last_run INTEGER)")
        c.execute("INSERT OR IGNORE INTO planner VALUES (1,NULL,0,NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS planner_log (id INTEGER PRIMARY KEY, ts INTEGER, message TEXT, count INTEGER, bytes INTEGER)")
        c.execute("CREATE TABLE IF NOT EXISTS planner_report (id INTEGER PRIMARY KEY, data TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS authorized_catalog (id INTEGER PRIMARY KEY, data TEXT)")
    task = asyncio.create_task(poll())
    planner_task = asyncio.create_task(planner_loop())
    try:
        yield
    finally:
        task.cancel()
        planner_task.cancel()
        await asyncio.gather(task, planner_task, return_exceptions=True)

app = FastAPI(title="Zenarr", version="0.2.0-alpha", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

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
    if s.min_gb > s.max_gb or not s.dry_run or (s.destination_mode == "custom" and not s.category.strip()):
        raise HTTPException(400, "Invalid size range or dry run disabled; alpha is read-only")
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES (1,?)",(s.model_dump_json(),))
    return s

async def qb_login(client, username, password):
    r = await client.post("/api/v2/auth/login", data={"username":username,"password":password})
    r.raise_for_status()
    if not (r.status_code == 204 or (r.status_code == 200 and r.text.strip() == "Ok.")):
        raise HTTPException(502,"qBittorrent / login: unexpected response (HTTP "+str(r.status_code)+", "+("empty body" if not r.content else "non-success body")+")")
    version = await client.get("/api/v2/app/version")
    version.raise_for_status()
    if not version.text.strip().startswith("v"):
        raise HTTPException(502,"qBittorrent / version: unexpected response")

def destination_category(settings):
    return "" if settings.destination_mode == "default" else settings.category

@app.get("/api/qbittorrent/categories", dependencies=[Depends(auth)])
async def qb_categories():
    url = connection("QB_URL").rstrip("/")
    if not url:
        raise HTTPException(503,"QB_URL not configured")
    try:
        async with httpx.AsyncClient(base_url=url, timeout=15, follow_redirects=False, headers={"Origin":url,"Referer":url+"/"}, trust_env=False) as c:
            await qb_login(c, connection("QB_USERNAME"), connection("QB_PASSWORD"))
            r = await c.get("/api/v2/torrents/categories")
            r.raise_for_status()
            return {"categories": sorted(r.json().keys(), key=str.casefold)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502,diagnostic("qBittorrent","categories",e))

@app.get("/api/qbittorrent", dependencies=[Depends(auth)])
async def qb():
    url = connection("QB_URL").rstrip("/")
    if not url:
        raise HTTPException(503,"QB_URL not configured")
    try:
        async with httpx.AsyncClient(base_url=url, timeout=15, headers={"Origin":url,"Referer":url+"/"}, trust_env=False) as c:
            await qb_login(c, connection("QB_USERNAME"), connection("QB_PASSWORD"))
            r = await c.get("/api/v2/torrents/info")
            r.raise_for_status()
            rows = r.json()
            category = destination_category(get_settings())
            rows = [x for x in rows if x.get("category") == category]
            return {"count":len(rows),"bytes":sum(int(x.get("size",0)) for x in rows),"seeding":sum(x.get("progress")==1 for x in rows)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502,diagnostic("qBittorrent","login or torrents/info",e))

from app.selection import Candidate, select, evaluate

class ManifestEntry(BaseModel):
    infohash: str
    size: int = Field(gt=0)
    category: int
    authorized: bool = False
    freeleech: bool = False
    category_scheme: str = Field("native", pattern="^(native|torznab)$")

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

# Connection secrets are local only, protected by filesystem permissions.
CONNECTION_FILE = ROOT / "connections.json"
KEYS = ("C411_API_KEY", "QB_URL", "QB_USERNAME", "QB_PASSWORD")

def connection_values():
    saved = json.loads(CONNECTION_FILE.read_text()) if CONNECTION_FILE.exists() else {}
    return {k: saved.get(k, os.getenv(k, "")) for k in KEYS}

def connection(key):
    return connection_values()[key]

def public_connections():
    v = connection_values()
    return {"c411_configured": bool(v["C411_API_KEY"]), "qb_url": v["QB_URL"],
            "qb_username": v["QB_USERNAME"], "qb_password_configured": bool(v["QB_PASSWORD"])}

class ConnectionSettings(BaseModel):
    c411_api_key: str | None = Field(None, max_length=2048)
    qb_url: str | None = Field(None, max_length=2048)
    qb_username: str | None = Field(None, max_length=256)
    qb_password: str | None = Field(None, max_length=2048)

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(status_code=422, content={"detail":"Invalid request fields"})

@app.get("/api/connections", dependencies=[Depends(auth)])
def connections():
    return public_connections()

@app.put("/api/connections", dependencies=[Depends(auth)])
def save_connections(s: ConnectionSettings, request: Request):
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403,"Cross-site request rejected")
    v = connection_values()
    for field in ("c411_api_key","qb_url","qb_username","qb_password"):
        value = getattr(s,field)
        if value is not None:
            v[field.upper()] = value
    try:
        u = urlsplit(v["QB_URL"])
        if v["QB_URL"] and (u.scheme not in ("http","https") or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/")):
            raise ValueError()
        if v["C411_API_KEY"] and not all(33 <= ord(c) <= 126 for c in v["C411_API_KEY"]):
            raise ValueError()
    except ValueError:
        raise HTTPException(400,"Invalid connection settings")
    tmp = ROOT / ("connections-" + secrets.token_hex(8))
    try:
        fd = os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump(v,f)
        os.replace(tmp,CONNECTION_FILE)
    finally:
        tmp.unlink(missing_ok=True)
    status.update(profile=None,error="Waiting for next profile refresh")
    return public_connections()

@app.post("/api/connections/test-c411", dependencies=[Depends(auth)])
async def test_c411():
    key = connection("C411_API_KEY")
    if not key:
        raise HTTPException(400,"API key missing")
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get("https://c411.org/api/user/profile",headers={"Authorization":"Bearer "+key})
            r.raise_for_status()
            p = r.json()
            return {"ok":True,"level":p["level"]["level"]}
    except httpx.HTTPStatusError as e:
        raise HTTPException(502,"C411 HTTP "+str(e.response.status_code))
    except Exception as e:
        raise HTTPException(502,diagnostic("C411","profile",e))

# Read-only Torznab capability probe. No search or download links are exposed.
@app.post("/api/connections/test-torznab", dependencies=[Depends(auth)])
async def test_torznab():
    from xml.etree import ElementTree as ET
    key = connection("C411_API_KEY")
    if not key:
        raise HTTPException(400,"API key missing")
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as c:
            r = await c.get("https://c411.org/api",params={"t":"caps","apikey":key})
            r.raise_for_status()
        if len(r.content)>1000000 or b"<!DOCTYPE" in r.content.upper() or b"<!ENTITY" in r.content.upper():
            raise ValueError()
        root = ET.fromstring(r.content)
        if root.tag != "caps":
            raise ValueError()
        return {"ok":True,"search_modes":[{"name":x.tag,"available":x.get("available"),"supportedParams":x.get("supportedParams")} for x in root.findall("./searching/*")],
                "limits":root.find("limits").attrib if root.find("limits") is not None else {},
                "categories":[{"id":x.get("id"),"name":x.get("name")} for x in root.findall("./categories//category") + root.findall("./categories//subcat")]}
    except httpx.HTTPStatusError as e:
        raise HTTPException(502,"Torznab HTTP "+str(e.response.status_code))
    except Exception:
        raise HTTPException(502,"Torznab capabilities unavailable; endpoint or authentication may differ")

@app.get("/api/storage", dependencies=[Depends(auth)])
async def storage():
    """Read-only storage diagnostic. Default save path free space is not necessarily category free space."""
    v = connection_values()
    url = v["QB_URL"].rstrip("/")
    if not url:
        raise HTTPException(503,"QB_URL not configured")
    try:
        async with httpx.AsyncClient(base_url=url, timeout=15, follow_redirects=False, headers={"Origin":url,"Referer":url+"/"}, trust_env=False) as c:
            await qb_login(c, v["QB_USERNAME"], v["QB_PASSWORD"])
            r = await c.get("/api/v2/sync/maindata",params={"rid":0})
            r.raise_for_status()
            data = r.json()
            state = data.get("server_state",{})
            free = state.get("free_space_on_disk")
            if not isinstance(free,int) or free<0:
                free = None
            return {"default_path_free_bytes":free,
                    "category_free_bytes":None,
                    "scope":"qBittorrent default save path",
                    "note":"Category storage may be on another filesystem; not a verified quota input."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502,diagnostic("qBittorrent","storage",e))

@app.get("/api/simulation/context", dependencies=[Depends(auth)])
async def simulation_context():
    """Fetch read-only inventory; only trust capacity for the default save path."""
    v = connection_values()
    url = v["QB_URL"].rstrip("/")
    if not url:
        raise HTTPException(503,"QB_URL not configured")
    settings = get_settings()
    try:
        async with httpx.AsyncClient(base_url=url, timeout=15, follow_redirects=False,
                                     headers={"Origin":url,"Referer":url+"/"}, trust_env=False) as c:
            await qb_login(c, v["QB_USERNAME"], v["QB_PASSWORD"])
            async def read(path, params=None):
                r = await c.get(path,params=params)
                r.raise_for_status()
                return r.json()
            rows = await read("/api/v2/torrents/info")
            categories = await read("/api/v2/torrents/categories")
            preferences = await read("/api/v2/app/preferences")
            main = await read("/api/v2/sync/maindata",{"rid":0})
        import posixpath
        default_path = preferences.get("save_path") or ""
        target = destination_category(settings)
        category = categories.get(target) if target else {}
        category_path = (category or {}).get("savePath") or default_path
        if category_path and not category_path.startswith("/") and default_path.startswith("/"):
            category_path = posixpath.join(default_path,category_path)
        same_path = bool(category is not None and default_path.startswith("/") and
                         category_path.startswith("/") and
                         posixpath.normpath(default_path)==posixpath.normpath(category_path))
        free = main.get("server_state",{}).get("free_space_on_disk")
        if type(free) is not int or free < 0 or not same_path:
            free = None
        local = [x for x in rows if x.get("category")==target]
        return {"category":target,"destination_mode":settings.destination_mode,"category_exists":category is not None,
                "category_path":category_path,"default_path":default_path,
                "free_bytes":free,"used_bytes":sum(int(x["size"]) for x in local),
                "existing_hashes":[x["hash"] for x in rows],
                "active_downloads":sum(x.get("progress",0)<1 for x in rows),
                "note":"Les torrents incomplets sont comptés comme actifs. Le volume déclaré inclut tous les torrents de la destination, pas uniquement ceux de Zenarr. La capacité est inconnue si les chemins diffèrent."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502,diagnostic("qBittorrent","simulation context",e))

class CatalogEntry(ManifestEntry):
    published_at: int = Field(gt=0)
    title: str = Field(default="", max_length=300)

class CatalogImport(BaseModel):
    candidates: list[CatalogEntry] = Field(max_length=1000)

def planner_state():
    with db() as c:
        activated, running, last_run = c.execute("SELECT activated,running,last_run FROM planner WHERE id=1").fetchone()
        row = c.execute("SELECT data FROM authorized_catalog WHERE id=1").fetchone()
        report = c.execute("SELECT data FROM planner_report WHERE id=1").fetchone()
        logs = c.execute("SELECT ts,message,count,bytes FROM planner_log ORDER BY id DESC LIMIT 50").fetchall()
    return {"activated_at":activated,"running":bool(running),"last_run":last_run,
            "next_run": (last_run+get_settings().interval_minutes*60 if last_run is not None else int(time.time())) if running else None,
            "report":json.loads(report[0]) if report else None,
            "catalog_count":len(json.loads(row[0])) if row else 0,
            "logs":[dict(zip(("ts","message","count","bytes"),x)) for x in logs]}

def log_plan(message, count=0, size=0):
    with db() as c:
        c.execute("INSERT INTO planner_log(ts,message,count,bytes) VALUES (?,?,?,?)",(int(time.time()),message,count,size))
        c.execute("DELETE FROM planner_log WHERE id NOT IN (SELECT id FROM planner_log ORDER BY id DESC LIMIT 200)")

@app.get("/api/planner", dependencies=[Depends(auth)])
def planner_status():
    return planner_state()

@app.put("/api/planner/catalog", dependencies=[Depends(auth)])
def import_catalog(data: CatalogImport, request: Request):
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403,"Requête intersite refusée")
    if any(not x.authorized for x in data.candidates):
        raise HTTPException(400,"Chaque contenu doit être explicitement autorisé")
    with db() as c:
        c.execute("INSERT OR REPLACE INTO authorized_catalog VALUES (1,?)",(json.dumps([x.model_dump() for x in data.candidates]),))
        c.execute("UPDATE planner SET last_run=NULL WHERE id=1")
    log_plan("Catalogue autorisé importé",len(data.candidates))
    return planner_state()

@app.post("/api/planner/verify-authorized-metadata", dependencies=[Depends(auth)])
async def verify_authorized_metadata(request: Request):
    if request.headers.get("sec-fetch-site")=="cross-site":
        raise HTTPException(403,"Requête intersite refusée")
    key = connection("C411_API_KEY")
    if not key:
        raise HTTPException(400,"Clé API manquante")
    with db() as c:
        row = c.execute("SELECT data FROM authorized_catalog WHERE id=1").fetchone()
    entries = [CatalogEntry.model_validate(x) for x in json.loads(row[0])] if row else []
    if not entries:
        return {"matched":0,"catalog_count":0,"message":"Catalogue autorisé vide"}
    try:
        async with httpx.AsyncClient(timeout=15,follow_redirects=False) as c:
            async with c.stream("GET","https://c411.org/api",
                params={"t":"search","q":"Creative Commons","limit":10,"apikey":key}) as response:
                response.raise_for_status()
                payload = bytearray()
                async for chunk in response.aiter_bytes():
                    payload.extend(chunk)
                    if len(payload)>2000000:
                        raise ValueError("Response too large")
        matches = authorized_torznab_matches(bytes(payload),entries)
    except httpx.HTTPStatusError as e:
        raise HTTPException(502,"Torznab HTTP "+str(e.response.status_code))
    except Exception as e:
        raise HTTPException(502,"Torznab : "+type(e).__name__)
    with db() as c:
        current = c.execute("SELECT data FROM authorized_catalog WHERE id=1").fetchone()
        if current != row:
            raise HTTPException(409,"Catalogue modifié pendant la vérification")
        if matches:
            updated = [matches.get(x.infohash.lower(),x) for x in entries]
            c.execute("UPDATE authorized_catalog SET data=? WHERE id=1",
                (json.dumps([x.model_dump() for x in updated]),))
            c.execute("UPDATE planner SET last_run=NULL WHERE id=1")
    log_plan("Métadonnées C411 vérifiées sur catalogue autorisé",len(matches))
    return {"matched":len(matches),"catalog_count":len(entries),
            "message":"Catalogue autorisé uniquement ; aucun ajout ni téléchargement"}

@app.post("/api/planner/{action}", dependencies=[Depends(auth)])
def planner_action(action: str, request: Request):
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403,"Requête intersite refusée")
    with db() as c:
        if action == "start":
            c.execute("UPDATE planner SET activated=COALESCE(activated,?),running=1,last_run=NULL WHERE id=1",(int(time.time()),))
        elif action == "run":
            if not c.execute("SELECT running FROM planner WHERE id=1").fetchone()[0]:
                raise HTTPException(409,"Le planificateur doit être actif")
            c.execute("UPDATE planner SET last_run=NULL WHERE id=1")
        elif action == "pause":
            c.execute("UPDATE planner SET running=0 WHERE id=1")
        elif action == "reset":
            c.execute("UPDATE planner SET activated=NULL,running=0,last_run=NULL WHERE id=1")
        else:
            raise HTTPException(400,"Action inconnue")
    log_plan({"start":"Prévisualisation activée","run":"Exécution immédiate demandée","pause":"Prévisualisation en pause","reset":"Activation réinitialisée"}[action])
    return planner_state()

def filter_catalog(rows, mode, activated):
    if activated is None:
        return []
    return [x for x in rows if x.authorized and
            (mode=="both" or (mode=="new" and x.published_at>=activated)
             or (mode=="catalog" and x.published_at<activated))]

async def planner_loop():
    while True:
        try:
            state = planner_state()
            settings = get_settings()
            now = int(time.time())
            if state["running"] and (state["last_run"] is None or now-state["last_run"]>=settings.interval_minutes*60):
                with db() as c:
                    c.execute("UPDATE planner SET last_run=? WHERE id=1",(now,))
                    row = c.execute("SELECT data FROM authorized_catalog WHERE id=1").fetchone()
                entries = [CatalogEntry.model_validate(x) for x in json.loads(row[0])] if row else []
                remote = {"checked":0,"matched":0,"error":None}
                if entries:
                    try:
                        matches, checked = await refresh_authorized_entries(entries)
                        remote.update(checked=checked,matched=len(matches))
                        entries = [matches.get(x.infohash.lower(),x) for x in entries]
                    except Exception as e:
                        remote["error"] = "HTTP "+str(e.response.status_code) if isinstance(e,httpx.HTTPStatusError) else type(e).__name__
                eligible_indices = [i for i,x in enumerate(entries) if filter_catalog([x],settings.discovery_mode,state["activated_at"])]
                eligible = [entries[i] for i in eligible_indices]
                profile = status.get("profile")
                reasons = ["Hors période de découverte" if x.authorized else "Partage non autorisé" for x in entries]
                chosen = []
                message = "Aucun contenu autorisé correspondant au mode choisi"
                if remote["error"]:
                    message = "Actualisation C411 indisponible : "+remote["error"]
                    for i in eligible_indices:
                        reasons[i] = message
                elif eligible and not profile:
                    message = "Profil C411 indisponible"
                    for i in eligible_indices:
                        reasons[i] = message
                elif eligible:
                    try:
                        context = await simulation_context()
                        chosen, decisions = evaluate([Candidate(**x.model_dump(exclude={"published_at","title"})) for x in eligible],
                                    settings,existing_hashes=context["existing_hashes"],
                                    used_bytes=context["used_bytes"],free_bytes=context["free_bytes"],
                                    active_downloads=context["active_downloads"],account_freeleech=profile["freeleech"],
                                    download_allowed=profile["allowed"])
                        for i,reason in zip(eligible_indices,decisions):
                            reasons[i] = reason
                        message = "Prévisualisation terminée — aucun téléchargement"
                    except Exception:
                        message = "Inventaire qBittorrent indisponible"
                        for i in eligible_indices:
                            reasons[i] = message
                report = {"ts":now,"mode":settings.discovery_mode,"remote":remote,"count":len(chosen),
                          "bytes":sum(x.size for x in chosen),"entries":[
                          {"title":x.title,"infohash":x.infohash,"size":x.size,"published_at":x.published_at,
                           "reason":reason,"selected":reason=="Sélectionné"} for x,reason in zip(entries,reasons)]}
                with db() as c:
                    current = c.execute("SELECT activated,running,last_run FROM planner WHERE id=1").fetchone()
                    if current == (state["activated_at"],1,now) and c.execute("SELECT data FROM authorized_catalog WHERE id=1").fetchone() == row:
                        c.execute("INSERT OR REPLACE INTO planner_report VALUES (1,?)",(json.dumps(report),))
                        c.execute("INSERT INTO planner_log(ts,message,count,bytes) VALUES (?,?,?,?)",(int(time.time()),message,report["count"],report["bytes"]))
                        c.execute("DELETE FROM planner_log WHERE id NOT IN (SELECT id FROM planner_log ORDER BY id DESC LIMIT 200)")
        except Exception as e:
            log_plan("Prévisualisation indisponible : "+type(e).__name__)
        await asyncio.sleep(5)

def summarize_torznab_metadata(payload):
    """Inspect RSS metadata without exposing titles, links, or credentials."""
    from xml.etree import ElementTree as ET
    from email.utils import parsedate_to_datetime
    if len(payload)>2000000 or b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper():
        raise ValueError("Invalid XML")
    root = ET.fromstring(payload)
    if root.tag != "rss" or root.find("./channel") is None:
        raise ValueError("Expected RSS")
    items = root.findall("./channel/item")
    fields, attributes = set(), set()
    counts = dict(size=0, publication=0, infohash=0, category=0, freeleech=0, license=0)
    for item in items:
        fields.update(x.tag.rsplit("}",1)[-1] for x in item)
        attrs = {}
        for x in item:
            if x.tag.rsplit("}",1)[-1] == "attr" and x.get("name"):
                name = x.get("name").lower()
                attrs[name] = x.get("value","")
                attributes.add(name)
        try:
            if int(attrs.get("size") or item.findtext("size") or "") > 0:
                counts["size"] += 1
        except ValueError:
            pass
        try:
            if parsedate_to_datetime(item.findtext("pubDate") or "").tzinfo is not None:
                counts["publication"] += 1
        except (ValueError,TypeError,OverflowError):
            pass
        h = attrs.get("infohash","").lower()
        if len(h) in (40,64) and all(c in "0123456789abcdef" for c in h):
            counts["infohash"] += 1
        if attrs.get("category") or item.findtext("category"):
            counts["category"] += 1
        if any(k in attrs for k in ("freeleech","downloadvolumefactor","downloadvolume factor")):
            counts["freeleech"] += 1
        if any(k in attrs for k in ("license","licence","rights")) or any(x.tag.rsplit("}",1)[-1].lower() in ("license","licence","rights") for x in item):
            counts["license"] += 1
    return {"ok":True,"sample_count":len(items),"fields":sorted(fields),"attributes":sorted(attributes),
            "coverage":counts,"authorized_count":0,
            "note":"Diagnostic de structure uniquement. Une mention de licence ne constitue pas une vérification des droits. Aucun lien ni fichier torrent récupéré."}

@app.post("/api/connections/test-torznab-metadata", dependencies=[Depends(auth)])
async def test_torznab_metadata(request: Request):
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403,"Requête intersite refusée")
    key = connection("C411_API_KEY")
    if not key:
        raise HTTPException(400,"Clé API manquante")
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as c:
            async with c.stream("GET","https://c411.org/api",
                params={"t":"search","q":"Creative Commons","limit":10,"apikey":key}) as r:
                r.raise_for_status()
                payload = bytearray()
                async for chunk in r.aiter_bytes():
                    payload.extend(chunk)
                    if len(payload)>2000000:
                        raise ValueError("Response too large")
        return summarize_torznab_metadata(bytes(payload))
    except httpx.HTTPStatusError as e:
        raise HTTPException(502,"Torznab HTTP "+str(e.response.status_code))
    except Exception as e:
        raise HTTPException(502,"Torznab métadonnées : "+type(e).__name__)

def authorized_torznab_matches(payload, entries):
    """Only update explicitly authorized hashes. Never import new search hits."""
    from xml.etree import ElementTree as ET
    from email.utils import parsedate_to_datetime
    from decimal import Decimal
    summarize_torznab_metadata(payload)
    allowed = {x.infohash.lower():x for x in entries if x.authorized}
    matched = {}
    for item in ET.fromstring(payload).findall("./channel/item"):
        attrs = {}
        for node in item:
            if node.tag.rsplit("}",1)[-1]=="attr" and node.get("name"):
                attrs.setdefault(node.get("name").lower(),[]).append(node.get("value",""))
        h = (attrs.get("infohash") or [""])[0].lower()
        if h not in allowed or h in matched:
            continue
        try:
            categories = {int(v) for v in attrs.get("category",[])}
            if len(categories)!=1:
                continue
            category = next(iter(categories))
            if 6000 <= category < 7000:
                continue
            size = int((attrs.get("size") or [item.findtext("size")])[0])
            published = parsedate_to_datetime(item.findtext("pubDate"))
            if published.tzinfo is None:
                continue
            old = allowed[h]
            if size != old.size:
                continue
            factor = Decimal((attrs.get("downloadvolumefactor") or ["1"])[0])
            matched[h] = CatalogEntry(infohash=h,size=size,category=category,
                category_scheme="torznab",authorized=True,freeleech=factor==0,
                published_at=int(published.timestamp()),title=old.title)
        except (ValueError,TypeError,ArithmeticError,OverflowError):
            continue
    return matched


class MetadataCheck(BaseModel):
    title: str = Field(min_length=1,max_length=200)
    infohash: str = Field(pattern=r"^(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})$")

def inspect_known_metadata(payload, expected_hash):
    """Report metadata for a single already-known hash; never expose retrieval URLs."""
    from xml.etree import ElementTree as ET
    from email.utils import parsedate_to_datetime
    from decimal import Decimal
    summary = summarize_torznab_metadata(payload)
    for item in ET.fromstring(payload).findall("./channel/item"):
        attrs = {}
        for node in item:
            if node.tag.rsplit("}",1)[-1]=="attr" and node.get("name"):
                attrs.setdefault(node.get("name").lower(),[]).append(node.get("value",""))
        hashes = {v.lower() for v in attrs.get("infohash",[])}
        if hashes != {expected_hash.lower()}:
            continue
        def number(name, fallback=None):
            try:
                value = int((attrs.get(name) or [fallback])[0])
                return value if value >= 0 else None
            except (TypeError,ValueError):
                return None
        published = None
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "")
            if date.tzinfo is not None:
                published = int(date.timestamp())
        except (ValueError,TypeError,OverflowError):
            pass
        freeleech = None
        try:
            factor = Decimal((attrs.get("downloadvolumefactor") or ["NaN"])[0])
            if factor.is_finite() and factor >= 0:
                freeleech = factor == 0
        except ArithmeticError:
            pass
        categories = sorted({int(x) for x in attrs.get("category",[]) if x.isascii() and x.isdigit() and len(x)<=8})
        return {"matched":True,"sample_count":summary["sample_count"],
                "infohash":expected_hash.lower(),"size":number("size",item.findtext("size")),
                "categories":categories,"published_at":published,"freeleech":freeleech,
                "authorized":False}
    return {"matched":False,"sample_count":summary["sample_count"],"authorized":False}

@app.post("/api/connections/check-known-metadata", dependencies=[Depends(auth)])
async def check_known_metadata(data: MetadataCheck, request: Request):
    if request.headers.get("sec-fetch-site")=="cross-site":
        raise HTTPException(403,"Requête intersite refusée")
    key = connection("C411_API_KEY")
    if not key:
        raise HTTPException(400,"Clé API manquante")
    try:
        async with httpx.AsyncClient(timeout=15,follow_redirects=False) as c:
            async with c.stream("GET","https://c411.org/api",
                params={"t":"search","q":data.title,"limit":10,"apikey":key}) as response:
                response.raise_for_status()
                payload = bytearray()
                async for chunk in response.aiter_bytes():
                    payload.extend(chunk)
                    if len(payload)>2000000:
                        raise ValueError("Response too large")
        return inspect_known_metadata(bytes(payload),data.infohash)
    except httpx.HTTPStatusError as e:
        raise HTTPException(502,"Torznab HTTP "+str(e.response.status_code))
    except Exception as e:
        raise HTTPException(502,"Torznab : "+type(e).__name__)

async def refresh_authorized_entries(entries):
    """Bounded refresh of the locally authorized catalog; no discovery or transfer."""
    key = connection("C411_API_KEY")
    if not key:
        raise ValueError("Missing API key")
    # Keep requests bounded regardless of catalog size; rotate the checked slice.
    known = [x for x in entries if x.authorized and x.title.strip()]
    if not known:
        return {},0
    interval = max(15,get_settings().interval_minutes)*60
    offset = (int(time.time())//interval*5)%len(known)
    batch = (known+known)[offset:offset+min(5,len(known))]
    matches = {}
    async with httpx.AsyncClient(timeout=15,follow_redirects=False) as client:
        for entry in batch:
            async with client.stream("GET","https://c411.org/api",
                params={"t":"search","q":entry.title[:200],"limit":10,"apikey":key}) as response:
                response.raise_for_status()
                payload = bytearray()
                async for chunk in response.aiter_bytes():
                    payload.extend(chunk)
                    if len(payload)>2000000:
                        raise ValueError("Response too large")
            matches.update(authorized_torznab_matches(bytes(payload),[entry]))
    return matches,len(batch)
