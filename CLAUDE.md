# Entente — notes for Claude Code

Self-hosted Diplomacy site for a friend group (Backstabbr-style UI), deployed on Fly.io.
Owner: Shravan (admin account; approves uploaded maps).

## Layout
- `backend/` — FastAPI + SQLAlchemy 2 + the `diplomacy` adjudicator (AGPL). Python 3.12.
  - `app/engine.py` — the ONLY module in `app/` that talks to the rules engine. (Dev scripts in `scripts/` and tests may use it directly; `westeros_balance.py` imports `app.engine` so its bots get the on-demand convoy search.)
  - `app/service.py` — game lifecycle (start, adjudicate, deadlines, draws, press visibility).
  - `app/api.py` — auth, friends, games, orders, press. `app/variants_api.py` — map upload/review/AI.
  - `app/stats.py` — fun stats (centers taken, convoys, builds…; deliberately no "stabs": betrayal lives in press, not orders) computed from `engine_state` history alone
    (no engine, no map, no schema), memoised per `(game id, updated_at)`. `app/stats_api.py` serves
    `GET /games/{id}/stats` (members) and `GET /stats/leaderboard` (totals only). UI: the game's Stats tab
    (`components/StatsPanel.tsx`) and the lobby's Leaderboard pane (`pages/Leaderboard.tsx`). Badges (`stats.BADGES`)
    are condition-based, go only to played powers, and some wait for the game to end; their medals are original SVG
    in `components/Medal.tsx` (shape by group, metal by difficulty, striped ribbon, engraved device).
  - `app/mapbuild.py` — uploaded map (mask PNG + spec) → engine `.map` text + render geometry + report.
  - `app/variants/` — `registry.py` (built-in + uploaded variants), `mapgeom.py` (SVG → mask), `ai_rules.py`.
  - `app/maps/<slug>/` — built-in variants, one folder each, named by its slug; all live without review. Finished
    data only, read as is: `variant.json` + `geometry.json` (+ `map.png` art). `variant.json` either names a map the
    engine ships (`"map"`: classic, ancmed, modern; regenerate with `scripts/build_builtin_maps.py`) or points at the
    folder's own `engine.map` (`"map_file"`, with victory and supply_centers).
  - `map_sources/<slug>/` — editable sources for the `engine.map` kind (`spec.yaml` + `mask.png`, plus previews). Not
    shipped; the site never reads them. After editing, `python scripts/export_map.py map_sources/<slug>` rewrites
    `app/maps/<slug>/` (same build as uploads; it refuses to write a map with errors). A Westeros-sized build peaks
    around 200 MB, mostly in `label_mask`; keep per-province work on bounding-box crops, never full-size masks.
  - `app/examples/toy-islands/` — the upload template the guide links to, not a variant (regenerate with `scripts/make_example_map.py`).
  - `app/maps/westeros-<scenario>/` — Westeros (298-7p, 298-8p, 298-9p, adwd-9p), all one geometry.
    Geometry: `scripts/make_westeros_map.py`, which writes both `map_sources/westeros-*/` and `app/maps/westeros-*/`
    (cached in `scripts/.westeros_cache/`). Game layers (homes, units,
    centers, added links, `keep_neutral` locks): `scripts/westeros_scenarios.yaml`. Balance: `scripts/westeros_balance.py`
    (static metrics in ~2s; `--sim N` greedy-bot self-play; `--try="op; op"` scores hand-made packages, e.g.
    `+home TUL TWI; +unit TUL A TWI; -sc TAR; +river trident`; `--search --apply` hill-climbs, weaker). Bots are
    greedy (nearest unowned center; convoy when clearly shorter, fleets ferry stranded armies; cover and
    support-hold threatened home centers); `--allies` adds random non-aggression pairs. Central powers still
    look worse than in human play.
    After editing the YAML, rerun `make_westeros_map.py --all` (needs DejaVu Serif: Linux has it, else set
    `WESTEROS_FONT_DIR`); `tests/test_westeros.py` checks they're in sync. Each scenario also gets `start.png`, a
    preview with homes, centers and opening units drawn in (not uploaded; the site draws those itself).
    `adjacency.png` draws every engine link (red army, blue fleet, green both; split coasts get their own NC/SC spots).
- `frontend/` — React 19 + TS + Vite, no UI framework, hand-rolled CSS in `src/styles.css`.
  - `src/orders.ts` — `MapModel` (per-variant geometry helpers), power colors, order parsing.
  - `src/components/MapView.tsx` — renders any variant (incl. the adjacency overlay); `src/orderEntry.tsx` — click-to-order state machine shared by `src/pages/GamePage.tsx` and the sandbox.
  - `src/pages/Sandbox.tsx` — private what-if board (all powers, step back/forward, saved in localStorage) + adjacency fetch/legend.
  - `src/pages/Lobby.tsx` (Classic / Variants / Review panes), `src/pages/MapPages.tsx` (upload, review, guide).

## Commands
```bash
cd backend && pip install -r requirements-dev.txt && pytest -q          # API tests + Westeros map checks
cd backend && uvicorn app.main:app --reload --port 8000
cd frontend && npm install && npm run dev                               # :5173, proxies /api and /ws
cd frontend && npx tsc -b && npm run build                              # FastAPI serves frontend/dist
fly deploy                                                              # see README for secrets
```
Always run `pytest -q` and `npx tsc -b` before deploying.
CI (`.github/workflows/ci.yml`) runs the same checks on every push to `main` and every PR. After a merge to `main` passes them, it runs `flyctl deploy --remote-only` (needs the `FLY_API_TOKEN` repo secret). A newer merge cancels an older run, deploy included, so only the newest `main` deploys. A manual `fly deploy` still works.

## Design decisions to keep
- **Single instance only.** WebSocket fan-out (`hub.py`) and the deadline scheduler run in-process. Fly machine must stay always-on (`auto_stop_machines = "off"`).
- **No AI during play.** `ai_rules.py` only proposes map changes at review time; a human applies them. Adjudication stays deterministic.
- **Games snapshot custom maps** (`games.map_text`, `games.geometry_json`) at start, so editing/unpublishing a variant never breaks a running game. Generated `.map` files are content-addressed under `DATA_DIR/maps/`.
- Orders are private until the phase resolves; press is revealed to everyone when a game ends.
- **Missed orders** (`games.missed_orders`, set at creation or in the Timer modal): `process` (default) resolves at
  the deadline with missing units holding; `wait` leaves an overdue phase due until everyone owing orders has saved
  some or marked ready (`service.missing_orders`). The scheduler retries it every tick; switching to `process` frees it.
- **Legality of convoys is the player's job.** Order entry (click or dropdown) offers moves/supports from the
  engine, plus convoys from any coast to any coast (`engine.convoy_options`). Nothing checks for a route before
  adjudication; the engine refuses a routeless order, and `engine.process` records it as `void` in the history.
- **Maps in code are built-ins.** Export a folder into `app/maps/` and merge: no upload, no review, no database row,
  and nothing is built at runtime. The folder name is the slug. Games on them snapshot `map_text`/`geometry_json` like
  uploads, so a later change to the folder can't break a running game. The art isn't snapshotted: if a deploy changes
  a map's province shapes, running games on it are drawn without art and show a notice (`registry.geometry_for_game`),
  the server logs them at startup, and `export_map.py` warns when an export changes the shapes. Each export records
  `source_sha1`; `tests/test_variants.py` fails if `map_sources/` changed without a re-export.
  Maps people upload on the site still go through review (`variants` table).
- **Token style per map.** A spec's optional `tokens: heraldic` (set for every Westeros scenario in `make_spec`) lands in
  geometry as `"tokens"`; `MapView` then draws shields/longships with per-power emblems from `src/heraldry.tsx`
  (keyed by power name; unknown powers get a plain field). Games saved before a built-in gained it pick it up in
  `registry.geometry_for_game`. Emblems are original SVG paths, not show art.
- **Adjacency overlay** (`GET /games/{id}/adjacency`) is derived from the game's engine map (`engine.adjacency`), so every variant, uploaded ones included, gets it automatically.
- **Sandbox** (`POST /games/{id}/sandbox`) is stateless: the client holds a one-phase engine snapshot and sends it back with orders; the server forces map + rules and saves nothing.
- Auth is deliberately light: username/password + optional `SIGNUP_CODE`. Admin = `ADMIN_USERNAMES` or the first account.
- **Password reset without email.** Accounts have no email, so a site admin makes a one-time link
  (`POST /admin/users/{username}/reset-link`, 24 h, only its SHA-256 stored in `password_resets`; a new link replaces
  the old one) and sends it by hand; `#/reset/<token>` sets the password and signs in. Any password change signs out
  every other session and spends pending links. Signed-in users change theirs with `POST /auth/password`.
- Schema changes: there's no Alembic yet; `db._add_missing_columns()` does tiny forward-only ALTERs. Add new columns there.

## Engine gotchas
- **Convoys are searched when needed, never precomputed.** Out of the box the engine's first load of a map lists
  every convoy chain on the map with one process per CPU (over 1 GB for Westeros; it OOM-killed the 512 MB server).
  `engine.py` turns that off and replaces `Game._build_list_possible_convoys` with `convoy_routes`, a search over
  the seas that hold fleets (same results; `tests/test_convoys.py` checks it against the engine's shipped tables).
  Load maps through `engine.load_map`/`new_game`/`load` so the patch is in place.
- Province codes must be exactly 3 letters (engine slices `[:3]`). Power names must NOT be 1 or 3 letters.
- `.map` adjacency case: `UPPER` = armies+fleets, `lower` = armies only, `Title` = fleets only. Split-coast parent rows use a lowercase code (`COAST spa ABUTS …`).
- `game.victory[0]` is the solo threshold (defaults to >50% of centers).
- Built-in variant geometry uses the jDip SVG coordinate space; `scale` in render JSON sizes tokens (1.0 = classic).

## User context
- Shravan is a software engineer (Go/Postgres background); fine with technical detail, prefers concise updates.
- Next likely work: deploy to Fly, gather friends' feedback, iterate (notifications, password reset, UX polish).
