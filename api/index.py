from pathlib import Path
from fastapi.responses import HTMLResponse
import os
from typing import List
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Chain Quest Full-Stack API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ADMIN_PASSKEY = os.getenv("CHAIN_QUEST_ADMIN_KEY", "CHAINADMIN2026")


class ScoreEntry(BaseModel):
    name: str = Field(..., min_length=1, max_length=24)
    stars: int = Field(..., ge=0, le=60)
    coins: int = Field(..., ge=0, le=1_000_000)
    levels: int = Field(..., ge=0, le=20)


class AdminAuthRequest(BaseModel):
    passkey: str = Field(..., min_length=1, max_length=64)


LEADERBOARD: List[dict] = [
    {"name": "Satoshi_Runner", "stars": 60, "coins": 1450, "levels": 20},
    {"name": "Vitalik_Validator", "stars": 54, "coins": 1180, "levels": 18},
    {"name": "Silvio_PPoS", "stars": 48, "coins": 960, "levels": 16},
]


@app.get("/api/health")
def health():
    return {"status": "ok", "game": "Chain Quest", "worlds": 20}


@app.post("/api/admin/verify")
def verify_admin(req: AdminAuthRequest):
    if req.passkey.strip() == ADMIN_PASSKEY:
        return {"authorized": True}
    raise HTTPException(status_code=401, detail="Invalid Admin Passkey")


@app.get("/api/leaderboard")
def get_leaderboard():
    sorted_board = sorted(
        LEADERBOARD,
        key=lambda x: (x["stars"], x["coins"], x["levels"]),
        reverse=True,
    )[:20]
    return {"leaderboard": sorted_board}


@app.post("/api/leaderboard")
def submit_score(entry: ScoreEntry):
    clean_name = entry.name.strip() or "Explorer"
    existing = next(
        (item for item in LEADERBOARD if item["name"].lower() == clean_name.lower()),
        None,
    )
    if existing:
        existing["stars"] = max(existing["stars"], entry.stars)
        existing["coins"] = max(existing["coins"], entry.coins)
        existing["levels"] = max(existing["levels"], entry.levels)
    else:
        LEADERBOARD.append(
            {
                "name": clean_name,
                "stars": entry.stars,
                "coins": entry.coins,
                "levels": entry.levels,
            }
        )
    return get_leaderboard()


@app.get("/")
@app.get("/{full_path:path}")
def serve_frontend(full_path: str = ""):
    base_dir = Path(__file__).resolve().parent.parent
    for candidate in [base_dir / "index.html", Path("index.html")]:
        if candidate.exists():
            return HTMLResponse(content=candidate.read_text(encoding="utf-8"), status_code=200)
    return HTMLResponse(content=f"<h1>index.html missing (path={full_path})</h1>", status_code=200)


# CQ_LB_HARDEN_START
import html as _cq_html
import json as _cq_json
import re as _cq_re
import time as _cq_time
from fastapi import HTTPException as _CQHTTP, Request as _CQReq
from fastapi.responses import JSONResponse as _CQJSONResp

_CQ_LAST_HIT: dict[str, float] = {}

def _cq_clean_name(val: object) -> str:
    if not isinstance(val, str):
        return "Explorer"
    s = _cq_re.sub(r"<[^>]*>", "", val)
    s = "".join(ch for ch in s if ch.isprintable())
    s = _cq_re.sub(r"\s+", " ", s).strip()
    s = _cq_html.escape(s, quote=True)[:20].strip()
    return s or "Explorer"

def _cq_validate_entry(data: dict) -> dict:
    if not isinstance(data, dict):
        raise _CQHTTP(status_code=400, detail="Invalid JSON object")
    name = _cq_clean_name(data.get("name") or data.get("explorer") or data.get("player"))
    try:
        stars = int(data.get("stars", 0))
        coins = int(data.get("coins", 0))
        world = int(data.get("world", 1))
        score = int(data.get("score", coins + stars * 1000))
    except (TypeError, ValueError):
        raise _CQHTTP(status_code=422, detail="Numeric fields must be integers")

    if not (0 <= stars <= 60):
        raise _CQHTTP(status_code=422, detail="Stars must be between 0 and 60")
    if not (1 <= world <= 20):
        raise _CQHTTP(status_code=422, detail="World must be between 1 and 20")
    max_coins = max(2500, min(150000, max(1, stars) * 2500))
    if not (0 <= coins <= max_coins):
        raise _CQHTTP(status_code=422, detail="Coins value outside plausible range")
    max_score = max(10000, min(5000000, max_coins * 10 + stars * 5000))
    if not (0 <= score <= max_score):
        raise _CQHTTP(status_code=422, detail="Score value outside plausible range")

    return {
        "name": name,
        "stars": stars,
        "coins": coins,
        "world": world,
        "score": score,
    }

try:
    @app.middleware("http")
    async def _cq_leaderboard_middleware(request: _CQReq, call_next):
        if request.method == "POST" and request.url.path.rstrip("/").endswith("/leaderboard"):
            xff = request.headers.get("x-forwarded-for", "")
            ip = xff.split(",")[0].strip() if xff else (request.client.host if request.client else "anon")
            now = _cq_time.monotonic()
            if now - _CQ_LAST_HIT.get(ip, 0.0) < 4.0:
                return _CQJSONResp(status_code=429, content={"detail": "Slow down score submissions"})
            _CQ_LAST_HIT[ip] = now
            try:
                body = await request.json()
                cleaned = _cq_validate_entry(body)
                raw = _cq_json.dumps(cleaned).encode("utf-8")
                async def _receive():
                    return {"type": "http.request", "body": raw, "more_body": False}
                request._receive = _receive
            except _CQHTTP as exc:
                return _CQJSONResp(status_code=exc.status_code, content={"detail": exc.detail})
            except Exception:
                return _CQJSONResp(status_code=400, content={"detail": "Invalid request payload"})
        return await call_next(request)
except NameError:
    pass
# CQ_LB_HARDEN_END

# CQ_HEALTH_ENDPOINT
try:
    @app.get("/api/health")
    def _cq_health():
        return {"status": "ok", "service": "chain-quest"}
except NameError:
    pass
