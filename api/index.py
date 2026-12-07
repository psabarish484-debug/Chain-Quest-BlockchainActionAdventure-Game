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
