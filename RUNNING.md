# Running the app locally

Windows, PowerShell, from the repository root. Needs Python 3.12 and Node.js 20+.

## First time

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
```

This creates `.venv`, installs the API and web dependencies, and seeds the demo database (`services/api/app.db`).
The first seed downloads the multilingual-e5-small embedding model (~470 MB). It also creates `.venv-mt`, a second
environment for the IndicTrans2 translation helper (its model code needs transformers 4.x), and downloads the three
IndicTrans2 models; that download needs a Hugging Face login that has accepted AI4Bharat's terms. If it is skipped,
translation uses NLLB-200 instead.

## Every time

```powershell
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1
```

Open http://127.0.0.1:5173. Create your own account on the sign-up screen, or use a demo account.
Press Ctrl+C in that terminal to stop both the API and the web app.

## Demo accounts

Made-up accounts for demonstration only. **Every password is the same as the username.** The full list (12 citizens,
57 officers, supervisor, admin) and what to try with each is in [`DEMO_ACCOUNTS.md`](DEMO_ACCOUNTS.md).

| Username = password | Role |
|---|---|
| `lakshmi`, `bob`, `imran`, `sunita` | Citizens with complaints, posts and officer replies |
| `anil`, `priya`, `ayesha`, `kiran`, … | Neighbours in the feed |
| `ravi.roads`, `sunitha.lights`, `farhan.water` | Officers (roads, streetlights, water) |
| `<department>.<zone>` e.g. `drainage.chr` | One officer per department and zone |
| `supervisor` | Review queue, appeals, escalations |
| `admin` | Dashboards, routing model, audit log |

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
npm run typecheck; npm run lint; npm run test:i18n; npm run build
```

```powershell
.venv\Scripts\python -m ruff check .
```

## Optional settings

See `services/api/.env.example` and `apps/web/.env.example`. Nothing needs an API key. Models are downloaded on
first use and each can be switched off there:

| Feature | Model | Size | Setting to turn it off |
|---|---|---|---|
| Speech-to-text fallback (the browser's speech input comes first) | Whisper `large-v3-turbo` | ~1.6 GB | `WHISPER_MODEL=` |
| Photo to complaint, before/after fix check | CLIP ViT-B/32 | ~600 MB | `PHOTO_MODEL=` |
| Translation | IndicTrans2 (helper process) | ~3.3 GB | `INDICTRANS=false` |
| Translation fallback | NLLB-200 600M | ~2.5 GB | `TRANSLATE_MODEL=` |
| Read-aloud when the browser has no voice | MMS-TTS (one per language) | ~145 MB each | `TTS=false` |

The MMS-TTS voices are licensed CC BY-NC 4.0 (non-commercial use only).

## Routing model weights
The fine-tuned routers are too large for git: `ml/models/routing_ft_e5l/model.safetensors` (multilingual-e5-large,
2.2 GB, the best one) and `ml/models/routing_ft/model.safetensors` (MuRIL, 913 MB). The app uses the first one it
finds in that order, then falls back to the e5-small router automatically. To use one, copy the file into its folder.
