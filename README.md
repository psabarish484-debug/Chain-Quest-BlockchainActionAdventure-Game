# Chain Quest — 20-World Blockchain Action Adventure

A single-file HTML5 Canvas action-platformer that teaches blockchain and Web3 concepts across 20 worlds, with a Python FastAPI backend for the leaderboard.

## Features

- **20 blockchain realms** from Genesis Village to ZK & Modular Citadel, each with lore, a boss and a 6-question riddle pool.
- **Learning loop**: shuffled questions and options, one-line explanations on wrong answers, missed questions stay in rotation, solved questions retire per world and persist.
- **Realm mechanics**: gas pressure, finality/reorg flicker platforms, bridge relay towers and MEV decoy loot.
- **Action combat**: double jump, slash, plasma shot, dash, weapon upgrades, boss phases.
- **Mystic Rifts**: rare pocket dimensions with the flying Sorcerer Supreme and Eldritch powers.
- **World 20 finale**: a three-phase ZK-Prover Sovereign fight and an animated PROOF VERIFIED finale.
- **Codex & achievements**: lore review, riddle mastery and badges.
- **Certificate**: 60-star Grand Champion summary with seal, chain mark and PNG download.
- **Mobile-first**: portrait layout, compact short-landscape mode, touch controls, installable PWA with offline cache.
- **Sound & settings**: procedural WebAudio SFX, mute, reduced motion, pause menu and save reset.

## Controls

- Move: `A` / `D` or arrow keys
- Jump: `W` / `Space` / `ArrowUp` (double jump)
- Slash: `J` or left click
- Shoot: `K` or right click
- Dash: `Shift`
- Interact: `E`
- Pause: `P` or `Esc`

Touch controls appear automatically on coarse-pointer devices.

## Admin

The Admin button is hidden. On desktop type `23`; on mobile long-press a Leaderboard button. Passkey: `THUNDERBOLT` (case-insensitive). Admin unlocks all worlds for the current session only.

## Project structure

- `index.html` — the game (one style block, one main script plus the certificate exporter)
- `api/index.py` — FastAPI backend: leaderboard, admin verification, health, PWA fallbacks
- `manifest.webmanifest`, `sw.js`, `icon.svg` — PWA assets
- `requirements.txt` — Python dependencies
- `vercel.json` — `/api/*` routing to the FastAPI function

## Local run

```bash
pip install -r requirements.txt
uvicorn api.index:app --reload
```

Then open http://127.0.0.1:8000/ (or open `index.html` directly; the leaderboard falls back to local mode).

## Deploy

Push to GitHub and import the repo on Vercel. The production URL is:

https://chain-quest-blockchain-action-adven.vercel.app

### Leaderboard persistence

Without a KV store the leaderboard is per server instance and resets on cold starts; the UI labels it as session-only. To persist scores, set one of these pairs in the Vercel project:

- `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN`
- `KV_REST_API_URL` + `KV_REST_API_TOKEN`

Optionally set `CHAIN_QUEST_ADMIN_KEY` (defaults to `THUNDERBOLT`) and `CHAIN_QUEST_BOARD_KEY`.
