"""Chain Quest API: serves the single-file game and a validated leaderboard.

Leaderboard persistence is honest:
- If a KV REST store is configured (Upstash/Vercel KV env vars), scores persist.
- Otherwise the board lives in this server instance and resets on cold starts;
  the API says so via `storage` / `persistent` fields.
"""

from pathlib import Path
import hmac
import json
import os
import re
import time
import urllib.parse
import urllib.request
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

app = FastAPI(title="Chain Quest Full-Stack API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _restore_rewritten_path(request: Request, call_next):
    # Vercel rewrites /api/<route> to /api/index.py?cq_path=<route>.
    # Restore the original path before FastAPI routing matches it.
    if request.url.path.endswith("/api/index.py"):
        cq_path = request.query_params.get("cq_path")
        if cq_path:
            original = "/api/" + cq_path.lstrip("/")
            request.scope["path"] = original
            request.scope["raw_path"] = original.encode()
    return await call_next(request)

ADMIN_PASSKEY = os.getenv("CHAIN_QUEST_ADMIN_KEY", "THUNDERBOLT")
BOARD_KEY = os.getenv("CHAIN_QUEST_BOARD_KEY", "chain-quest:leaderboard")
RATE_WINDOW_SECONDS = 4.0
MAX_BOARD_ENTRIES = 100

_MEMORY_BOARD: List[dict] = [
    {"name": "Satoshi_Runner", "stars": 60, "coins": 1450, "levels": 20, "world": 20, "score": 61450},
    {"name": "Vitalik_Validator", "stars": 54, "coins": 1180, "levels": 18, "world": 18, "score": 55180},
    {"name": "Silvio_PPoS", "stars": 48, "coins": 960, "levels": 16, "world": 16, "score": 48960},
]
_LAST_HIT: dict[str, float] = {}


class ScoreEntry(BaseModel):
    name: str = Field(default="Explorer", max_length=200)
    stars: int = Field(..., ge=0, le=60)
    coins: int = Field(0, ge=0)
    levels: int = Field(0, ge=0, le=20)
    world: int = Field(1, ge=1, le=20)
    score: Optional[int] = Field(default=None, ge=0)


class AdminAuthRequest(BaseModel):
    passkey: str = Field(..., min_length=1, max_length=64)


# ---------------------------------------------------------------- helpers

_TAG_RE = re.compile(r"<[^>]*>")


def _clean_name(value: object) -> str:
    if not isinstance(value, str):
        return "Explorer"
    text = re.sub(r"(?is)<script.*?</script>", "", value)
    text = _TAG_RE.sub("", text)
    text = "".join(ch for ch in text if ch.isprintable())
    text = re.sub(r"\s+", " ", text).strip()
    return text[:20] or "Explorer"


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "anon"


def _rate_limited(ip: str, window: float = RATE_WINDOW_SECONDS) -> bool:
    now = time.monotonic()
    # Prune old entries so the dict cannot grow forever.
    for key, stamp in list(_LAST_HIT.items()):
        if now - stamp > 60:
            _LAST_HIT.pop(key, None)
    if now - _LAST_HIT.get(ip, 0.0) < window:
        return True
    _LAST_HIT[ip] = now
    return False


def _kv_config() -> tuple[str, str]:
    url = (os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL") or "").rstrip("/")
    token = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN") or ""
    return (url, token) if url and token else ("", "")


def _kv_get() -> Optional[List[dict]]:
    url, token = _kv_config()
    if not url:
        return None
    key = urllib.parse.quote(BOARD_KEY, safe="")
    request = urllib.request.Request(
        f"{url}/get/{key}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=2.5) as response:
        payload = json.loads(response.read().decode("utf-8"))
    raw = payload.get("result")
    if raw is None:
        return []
    data = json.loads(raw)
    return data if isinstance(data, list) else []


def _kv_set(board: List[dict]) -> bool:
    url, token = _kv_config()
    if not url:
        return False
    key = urllib.parse.quote(BOARD_KEY, safe="")
    request = urllib.request.Request(
        f"{url}/set/{key}",
        data=json.dumps(board).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    urllib.request.urlopen(request, timeout=2.5).read()
    return True


def _load_board() -> tuple[List[dict], str]:
    try:
        stored = _kv_get()
        if stored is not None:
            return stored, "kv"
    except Exception:
        pass
    return list(_MEMORY_BOARD), "memory"


def _save_board(board: List[dict], storage_hint: str) -> str:
    global _MEMORY_BOARD
    _MEMORY_BOARD = list(board)
    # Only write to KV if this request successfully read from it, so a read
    # outage can never clobber persisted scores with in-memory seeds.
    if storage_hint == "kv":
        try:
            if _kv_set(board):
                return "kv"
        except Exception:
            pass
    return "memory"


def _ranked(rows: List[dict], limit: int = 20) -> List[dict]:
    return sorted(
        rows,
        key=lambda row: (row.get("stars", 0), row.get("coins", 0), row.get("levels", 0)),
        reverse=True,
    )[:limit]


def _board_payload(board: List[dict], storage: str) -> dict:
    return {
        "leaderboard": _ranked(board),
        "storage": storage,
        "persistent": storage == "kv",
    }


def _validate_plausibility(entry: ScoreEntry) -> dict:
    max_coins = max(2500, min(150000, max(1, entry.stars) * 2500))
    if entry.coins > max_coins:
        raise HTTPException(status_code=422, detail="Coins value outside plausible range")
    if entry.stars > 0 and entry.levels == 0:
        raise HTTPException(status_code=422, detail="Levels must match earned stars")
    if entry.levels * 3 < entry.stars:
        raise HTTPException(status_code=422, detail="Too many stars for completed worlds")
    score = entry.score if entry.score is not None else entry.coins + entry.stars * 1000
    max_score = max(10000, min(5000000, max_coins * 10 + entry.stars * 5000))
    if not (0 <= score <= max_score):
        raise HTTPException(status_code=422, detail="Score value outside plausible range")
    return {
        "name": _clean_name(entry.name),
        "stars": entry.stars,
        "coins": entry.coins,
        "levels": entry.levels,
        "world": entry.world,
        "score": score,
    }


# ---------------------------------------------------------------- API

@app.get("/api/health")
def health():
    return {"status": "ok", "game": "Chain Quest", "worlds": 20}


@app.post("/api/admin/verify")
def verify_admin(req: AdminAuthRequest, request: Request):
    if _rate_limited(_client_ip(request)):
        raise HTTPException(status_code=429, detail="Slow down")
    if hmac.compare_digest(req.passkey.strip().upper(), ADMIN_PASSKEY.upper()):
        return {"authorized": True}
    raise HTTPException(status_code=401, detail="Invalid Admin Passkey")


@app.get("/api/leaderboard")
def get_leaderboard():
    board, storage = _load_board()
    return _board_payload(board, storage)


@app.post("/api/leaderboard")
def submit_score(entry: ScoreEntry, request: Request):
    if _rate_limited(_client_ip(request)):
        raise HTTPException(status_code=429, detail="Slow down score submissions")
    clean = _validate_plausibility(entry)

    board, storage = _load_board()
    existing = next(
        (item for item in board if str(item.get("name", "")).lower() == clean["name"].lower()),
        None,
    )
    if existing:
        existing["stars"] = max(int(existing.get("stars", 0)), clean["stars"])
        existing["coins"] = max(int(existing.get("coins", 0)), clean["coins"])
        existing["levels"] = max(int(existing.get("levels", 0)), clean["levels"])
        existing["world"] = max(int(existing.get("world", 1)), clean["world"])
        existing["score"] = max(int(existing.get("score", 0)), clean["score"])
    else:
        board.append(clean)

    board = _ranked(board, MAX_BOARD_ENTRIES)
    storage = _save_board(board, storage)
    return _board_payload(board, storage)


# ---------------------------------------------------------------- PWA

@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({
        "name": "Chain Quest - Blockchain Action Adventure",
        "short_name": "Chain Quest",
        "description": "A 20-world blockchain and Web3 action-platformer.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#070b14",
        "theme_color": "#38bdf8",
        "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}],
    })


@app.get("/icon.svg")
def icon():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<rect width="128" height="128" rx="24" fill="#070b14"/>'
        '<circle cx="64" cy="64" r="42" fill="none" stroke="#38bdf8" stroke-width="6"/>'
        '<circle cx="64" cy="64" r="24" fill="none" stroke="#fbbf24" stroke-width="6"/>'
        '<path d="M64 22v84M22 64h84" stroke="#38bdf8" stroke-width="4" opacity="0.6"/>'
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/sw.js")
def service_worker():
    js = """
const CACHE = "chain-quest-v1";
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(["/", "/manifest.webmanifest", "/icon.svg"])).catch(() => {}));
  self.skipWaiting();
});
self.addEventListener("activate", (event) => { event.waitUntil(self.clients.claim()); });
self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  if (url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(event.request, copy)).catch(() => {});
        return response;
      })
      .catch(() => caches.match(event.request).then((hit) => hit || caches.match("/")))
  );
});
"""
    return Response(content=js.strip(), media_type="application/javascript")


# ---------------------------------------------------------------- frontend

@app.get("/")
@app.get("/{full_path:path}")
def serve_frontend(full_path: str = ""):
    base_dir = Path(__file__).resolve().parent.parent
    for candidate in [base_dir / "index.html", Path("index.html")]:
        if candidate.exists():
            return HTMLResponse(content=candidate.read_text(encoding="utf-8"), status_code=200)
    return HTMLResponse(content=f"<h1>index.html missing (path={full_path})</h1>", status_code=200)
