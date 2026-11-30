# Running the app locally

Windows, PowerShell, from the repository root. Needs Python 3.12 and Node.js 20+.

## First time

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
```

This creates `.venv`, installs the API and web dependencies, and seeds the demo database (`services/api/app.db`).
The first seed downloads the multilingual-e5-small embedding model (~470 MB).

## Every time

```powershell
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1
```

Open http://127.0.0.1:5173. Create your own account on the sign-up screen, or use a demo account.

## Demo accounts

All demo accounts use the password `Demo@2026` (local demo data only).

| Username | Role | What to try |
|---|---|---|
| `lakshmi`, `imran` | Citizen | Feed, report a problem, track complaints, inbox |
| `anil.rao`, `priya.s`, `ayesha.k`, … | Citizen (neighbours) | Posts, likes and comments in the feed |
| `ravi.roads` | Roads officer (Kukatpally, Serilingampally) | Department inbox, status updates, proof of work |
| `sunitha.lights` | Streetlights officer | |
| `farhan.water` | Water officer (Charminar) | |
| `power.kkp`, `roads.chr`, … | One officer per department and zone (`<department>.<zone code>`) | |
| `supervisor` | Supervisor | Review queues, emergencies, appeals |
| `admin` | Administrator | Dashboards, routing model, audit chain |

Zone codes: `slp` Serilingampally, `kkp` Kukatpally, `khb` Khairatabad, `sec` Secunderabad, `chr` Charminar, `lbn` LB Nagar.

## Reset the demo data

Stop the app, then:

```powershell
Remove-Item services/api/app.db*; .venv\Scripts\python ml/seed_db.py
```

## Checks

```powershell
.venv\Scripts\python -m pytest services/api/tests -q
```

```powershell
npm run typecheck; npm run test:i18n; npm run build
```

## Optional settings

See `services/api/.env.example` and `apps/web/.env.example`. Nothing needs an API key. Speech-to-text uses the
browser's speech input; a local Whisper model (`WHISPER_MODEL`, default `large-v3-turbo`, ~1.6 GB) is the fallback and is downloaded
on its first use.

## Routing model weights
The fine-tuned routers are too large for git: `ml/models/routing_ft_e5l/model.safetensors` (multilingual-e5-large,
2.2 GB, the best one) and `ml/models/routing_ft/model.safetensors` (MuRIL, 913 MB). The app uses the first one it
finds in that order, then falls back to the e5-small router automatically. To use one, copy the file into its folder.
