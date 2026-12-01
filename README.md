# CivicPulse

**One app for a city's everyday problems and its climate risks — for Hyderabad, in English, Hindi, Telugu and Urdu.**

Citizens report problems by voice or text in English, Hindi, Hinglish, Telugu or Urdu. A trained model sends each complaint to the
right department, officers resolve it with photo proof, and the citizen confirms the fix. Around that sits a
neighbourhood feed and a climate section with live weather, air quality, flood, drought, waterlogging and heatwave
risk — and alerts that reach people where they live.

**Live demo:** https://civicpulse-yl99.onrender.com
(free hosting: the first visit after 15 idle minutes takes about a minute to wake up; demo data resets on restart)

### Demo accounts

The app comes with a **made-up demo city** — fake citizens, officers and complaints created only to show how
everything works. **Every password is the same as its username**, and the sign-in page has one-tap buttons for these:

| Username = password | Role | Try |
|---|---|---|
| `lakshmi`, `bob`, `imran`, `sunita` | Citizens | Feed, report a problem, ~40 complaints each with officer replies, inbox |
| `sunitha.lights`, `ravi.roads`, `farhan.water` | Officers | Department inbox, replies, resolving with proof |
| `supervisor` | Supervisor | Review queue (unclear complaints), appeals, escalations |
| `admin` | Administrator | Dashboards, routing model, audit-log check |

All 71 accounts (12 citizens, 57 officers, supervisor, admin) and what the demo data contains are listed in
[`DEMO_ACCOUNTS.md`](DEMO_ACCOUNTS.md). Anyone can also create their own account (no email or phone needed).

### What is limited on the free live demo

The free server has only 512 MB of memory, so the large AI models are off there, and the app shows a
**"Demo server" note with an (i)** on the screens they affect:

- **Choosing the department** uses a smaller model (right about 3 times in 4) instead of the full one (about 94%).
  That smaller model is rarely confident enough to split several problems in one message, so there a message stays
  one complaint.
- **Voice input** relies on the browser's own speech recognition (Chrome or Edge); the backup speech model that works
  in every browser is not installed there.
- **Translation, photo suggestions (and the AI before/after photo check) and server read-aloud** need models that do
  not fit, so they are off there; the chat simply asks the citizen to describe a photo.

Everything else runs fully there, including Telugu and Urdu screens, status in chat, the flood replay, rumour check, heat risk, satellite ward heat, "I need help", WhatsApp sharing and open data. To use **every feature at full strength, run it locally** — see
[Run it locally](#run-it-locally) below.

---

## The problem

- Complaints get lost because citizens don't know which department handles what, and many are more comfortable in
  Hindi or Hinglish than in formal English.
- Nobody can see whether the same problem was already reported, or how long a ward's complaints take to fix.
- Climate risks (heavy rain and waterlogging, heatwaves, bad air, river floods) arrive as scattered warnings that
  are not connected to the civic problems they cause — like blocked drains before a storm.

## What it does

**Citizens**
- **Report a problem** by speaking or typing in English, Hindi, Hinglish, Telugu or Urdu (the whole app also comes in
  Telugu and Urdu, with a right-to-left layout for Urdu). A short chat asks only for missing details (at most two
  questions; say "that's all" / "बस" to stop). Emergencies (live wire, open manhole, gas leak…) are flagged instantly
  with emergency numbers.
- **Photo to complaint:** start with a photo and the app suggests what it shows ("a pothole on the road — is that
  right?") using OpenAI's open-source CLIP model, zero-shot, on the CPU. On 57 real street photos it picked the right
  department for 49 (86%), and was right 91% of the times it made a suggestion. On 14 non-civic photos (food,
  people, pets, rooms) it made one wrong suggestion: a flooded rice field read as a water problem.
- **Several problems in one message** ("no water since Monday and the street light is broken") become one ticket per
  department, after the citizen confirms. The app tries every way of grouping the message's clauses into 2–3 parts
  and keeps the grouping where every part is confidently a different department, so an "aur" inside one problem
  doesn't split it. On 174 hand-written two-problem messages, 74% were split correctly (Telugu 92%, Urdu 80%, Hindi
  70%, English 66%, Hinglish 52%); 5 of 147 single complaints were wrongly offered a split.
- **Ask about a complaint in the chat** in any of the languages ("मेरी शिकायत का क्या हुआ?", "నా ఫిర్యాదు ఏమైంది?"):
  the reply gives its status, the officer handling it and the deadline.
- **Automatic routing** to one of 11 departments by a fine-tuned multilingual model; uncertain cases go to a human.
- **Duplicates:** if neighbours already reported the same thing nearby, add a "+1 / Me too" instead of a duplicate.
  Complaints show "N people reported this", and fixing one notifies everyone in the group.
- **Track** every complaint: status, deadline, officer updates, and confirm (or reject) the fix.
- **Community feed:** post problems you flagged or solved, with photos; like and comment.
- **Translate** on every post, comment, complaint and officer message between English, Hindi, Hinglish (Hindi in
  English letters), Telugu and Urdu, using AI4Bharat's open-source IndicTrans2 models (Meta's NLLB-200 as the fallback)
  plus our own Hinglish rules, all offline.
- **Map** of complaints and posts with ward shading.
- **City & ward scorecard — who is getting work done:** a 0–100 score for the city (shown with its mayor, deputy
  mayor and commissioner) and for each ward (shown with its councillor), over 30 days, 90 days or 12 months: your
  ward and its rank, best and worst wards, ↑/↓ trends, and a ward page with month-by-month complaints filed vs fixed.
  Computed only from the app's own complaints. **All officials' names are made up for the demo.**
- **Climate page:** live weather, air quality (with our own 24/48/72 h forecast), river-flood risk, drought index,
  Hyderabad waterlogging hotspots, heatwave check (IMD criteria), official NDMA alerts, and "complaints since the rain".
- **Share any alert on WhatsApp** as a ready message in the user's language, with what to do now (one tap, no
  messaging account or paid API).
- **Replay a real flood:** the July 2022 Godavari flood, day by day, showing what the model said before the peak.
  On 9 July 2022 the 3-day forecast crossed its warning threshold (28%), 2 days before the river passed flood level
  and 5 days before the 14 July peak; July 2022 is in the model's held-out test period.
- **"Is this true?" rumour check:** paste a forwarded message ("dam gates opened, flood tonight") and the app checks it
  against active official NDMA alerts, our flood model and the rain forecast, and answers in the user's language:
  confirmed / not confirmed / can't check. It spotted the right hazard in all 30 test messages we wrote in the five
  languages (a check of the rules, not of real-world use). "Not confirmed" never means false.
- **My heat risk:** NOAA heat index and UTCI (Universal Thermal Climate Index, official heat-stress levels) for the
  next 48 hours from live weather, computed with ECMWF's open-source thermofeel library; advice for who you are
  (outdoor worker, delivery rider, older person, child, pregnant, ill), with at-risk groups warned one level earlier.
- **"I need help" during a disaster:** anyone can say who they are (older person, child, pregnant, disabled, ill) and
  what they need (medicine, food and water, rescue, shelter); it goes to a live admin list sorted by vulnerability and
  waiting time, with each person's location and a map link.
- **Ward heat map from satellite:** ground temperature per ward from Landsat thermal images. From 10 cloud-free
  Landsat 8/9 scenes (April–May 2023–2025, Microsoft Planetary Computer), the median ward ground temperature at the ~10:30 am pass was 43.4 °C;
  Falaknuma and Charminar were about 1.3 °C above the city median and Tarnaka 1.4 °C below; greener wards were cooler
  (NDVI vs ground temperature r = −0.48 across 30 wards). Ground-surface, not air, temperature; ward boundaries are
  approximate.
- **Open data:** every public complaint as CSV/GeoJSON and through an **Open311 GeoReport v2** API, the standard
  city systems use.
- **Inbox** for likes and comments, complaint updates and climate alerts — targeted by each user's home area.
- **Points and badges** for participation (capped per day).

**Officers, supervisors, administrators**
- Department inbox with priority, deadline (SLA) and delay risk; clusters of duplicate complaints.
- Proof-of-fix photos are required; rule-based checks (location within 500 m, re-used photos) **plus an AI
  before/after check**: CLIP scores whether the problem is still visible in the officer's photo. On 17 real problem
  photos and 18 real "fixed" photos (roads, garbage, drains) it flagged all 17 as not fixed, passed 13 of the 18, and
  sent 5 to a person. Its two thresholds were chosen on these same photos, so treat this as a small check. If the
  problem still shows, a supervisor decides; the AI never closes or rejects on its own.
- **Repair cost range on pothole work orders**, from GHMC's own figures (about ₹1,600 budgeted and ₹7,396 actually
  spent per pothole, as stated to a court in 2021), times the number of potholes reported. Other repairs show no
  estimate, because no published rate was found.
- **Rain pre-alert:** when heavy rain is forecast, wards are ranked by past drainage/waterlogging complaints and the
  waterlogging index, so crews clear drains before complaints arrive (priority = 0.6 × waterlogging risk + 0.4 × rank
  of open drain complaints within 1 km; a planning ranking, not a flood prediction).
- **People who need help:** admin list of "I need help" requests during disasters, most vulnerable first.
- **What-if (advanced):** sliders for rainfall, river flow and soil moisture show how the flood model's risk changes —
  under Climate → Advanced, meant for officers.
- Automatic escalation when deadlines pass; human review queue for low-confidence routing.
- Dashboards, analytics, and a tamper-evident (hash-chained) audit log anyone with access can verify.

## How it fits together

```mermaid
flowchart LR
  subgraph Web["Web app (React, EN/HI/TE/UR, works on phones)"]
    F[Feed] --- R[Report: voice/text chat] --- C[Climate] --- I[Inbox] --- M[Map & scorecard]
  end
  Web -- "REST /api/v1 (cookie session)" --> API[FastAPI server]
  API --> DB[(SQLite)]
  API --> P["Complaint pipeline:\nlanguage · PII masking · emergency rules\n→ routing model → priority & SLA\n→ duplicates → officer assignment"]
  API --> CL["Climate engine:\nweather · air · river · official alerts\nflood / AQI / drought / waterlogging / heat"]
  CL --> EXT["Open-Meteo · CAMS · GloFAS · NDMA Sachet\n(keyless public data)"]
  S["Scheduler: escalations (2 min),\nspike detection (10 min), climate alerts (30 min)"] --> API
  API --> N[Notifications → Inbox]
```

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, react-i18next (English/Hindi/Telugu/Urdu), Leaflet maps, Recharts |
| Backend | Python, FastAPI, SQLAlchemy, SQLite (WAL mode), APScheduler, slowapi rate limits |
| Accounts | Username + password (scrypt hashing), signed session token in an httpOnly cookie, role-based access |
| Machine learning | PyTorch / Hugging Face Transformers (routing), CLIP (photos and before/after checks, zero-shot), IndicTrans2 + NLLB-200 fallback (translation), XGBoost + TreeSHAP (floods), LightGBM + a GRU (air quality), faster-whisper (speech), scikit-learn |
| Climate science | thermofeel (NOAA heat index, UTCI), SPI drought index, Landsat 8/9 land-surface temperature via Microsoft Planetary Computer (STAC) |
| Open standards | Open311 GeoReport v2, CSV/GeoJSON open data |
| Speech | Browser speech recognition first; local Whisper (`large-v3-turbo`) as the fallback; read-aloud with the browser's voice, else Meta's MMS-TTS on the server |
| Testing | pytest (246 backend tests), Playwright end-to-end tests (desktop + phone), ruff + ESLint + TypeScript checks, an i18n/RTL check, a load-test script |
| Hosting | Docker on Render (free plan) |

No paid or keyed APIs are used anywhere.

## The models — and how well they do

Every number below comes from a held-out test set that was never used for training or model selection.
Details and the full comparison tables are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

| Model | What it does | Result |
|---|---|---|
| Complaint router (fine-tuned multilingual-e5-large) | Sends a complaint to one of 11 departments | **93.9%** accuracy on 131 held-out English/Hindi/Hinglish complaints (English 91.5%, Hindi 100%, Hinglish 90.7%); previous model 88.6%, original 80.9%. 128 of 131 reach high confidence, 96% of those correct. |
| Flood forecaster (XGBoost + persistence stack) | Probability of abnormally high river flow in 24/48/72 h, four Godavari-basin districts | F2 score 0.919 / 0.895 / 0.866 on 2022–2026 — beats both the previous model and the "flooding today ⇒ flooding tomorrow" baseline at every horizon. Each forecast lists its top reasons. |
| Air-quality forecaster (LightGBM / GRU) | US AQI 24/48/72 h ahead for ten Telangana cities | Mean error 10.4 / 16.8 / 17.9 AQI points (baseline 12.6 / 18.1 / 21.1). Checked against the Hyderabad US-consulate ground monitor; a seasonal correction cuts the 24 h error vs that monitor from 29 to 17 points. |
| Translation (IndicTrans2, distilled 200M/320M) | English ↔ Hindi / Telugu / Urdu and between them | Better than NLLB-200 600M in all 8 directions tested (chrF++ on 100 FLEURS sentences each, e.g. English→Telugu 54.3 → 59.5, Hindi→English 63.4 → 66.6, Telugu→Hindi 47.5 → 48.5) and 2–3× faster on a CPU (about 0.3–1 s per sentence). |
| Speech (Whisper large-v3-turbo) | Voice → text | Word error rate 28.6% Hindi, 4.7% English on Google FLEURS test clips (the older `small` model: 53.7% / 6.2%). |
| Drought index | SPI-1/SPI-3 + soil-moisture anomaly | Standard method; indicative, not an official declaration. |
| Waterlogging risk index | Ranks 30 Hyderabad localities | Built from terrain, past heavy rain, the GHMC list of waterlogging areas and local drainage complaints. The terrain part alone did **not** pass its check against the GHMC list, so this is a ranking, not a prediction. |

## Run it locally

Windows, PowerShell, from the repository root. Needs Python 3.12 and Node.js 20+.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup.ps1   # first time: installs everything, seeds demo data
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1     # every time: starts the API and the web app
```

Open http://127.0.0.1:5173. More detail (demo accounts, resetting data, model weights) is in [`RUNNING.md`](RUNNING.md).

**Checks**

```powershell
.venv\Scripts\python -m pytest services/api/tests -q      # backend tests
npm run typecheck; npm run lint; npm run test:i18n; npm run build   # frontend checks
.venv\Scripts\python -m ruff check .                     # Python lint
npm run e2e                                                 # end-to-end browser tests
.venv\Scripts\python scripts/loadtest.py                    # load test (against a server started with RATE_LIMITS=false)
```

The best routing model's weights (2.2 GB) are not in git; without them the app automatically uses a smaller router.
IndicTrans2 runs in its own small Python environment (`.venv-mt`, made by `setup.ps1`) because its model code needs an
older transformers; its models need a Hugging Face login that has accepted AI4Bharat's terms. Without them,
translation uses NLLB-200.

## Repository layout

```
apps/web/            React web app (citizen, officer and admin screens)
services/api/        FastAPI server: routers, complaint pipeline, climate engine, tests
ml/                  Training and evaluation code: routing, flood, air quality, waterlogging, speech, seed data
ml/models/           Trained model files and their metrics
data/                Departments, SLAs, emergency keywords, evaluation sets, climate reference data
deploy/              Docker files for hosting
docs/DECISIONS.md    Every design choice and every measured result, with the reasoning
```

## Honest limitations

- The live demo runs a **light build** to fit the free plan's 512 MB of memory: a simpler router (about 73–77% on the
  same test set instead of 93.9%) and no server-side speech fallback (browser speech still works).
- Hindi speech recognition is still error-prone (about one word in four), so every complaint is shown to the citizen
  for confirmation before it is filed.
- The routing test set is small (131 complaints) and part of the training and test text was written for this project,
  so real-world accuracy may be lower.
- Flood forecasts cover four river districts, not urban flooding inside Hyderabad; the waterlogging index is a ranking.
- The air-quality model forecasts the CAMS model estimate; only one keyless ground monitor was available to check it.
- Ward boundaries on the map are approximate, and the scorecard reflects only complaints filed in this app.
- The rumour check finds hazards with keyword rules in five languages and compares them with official alerts and our
  forecasts; it cannot check dam-gate operations or earthquakes, and "not confirmed" never means "false".
- The before/after photo check and the ward heat map were checked on small samples (35 photos; 30 approximate wards).

## Data sources

Weather, air quality (CAMS), river discharge (GloFAS) and historical reanalysis (ERA5) via
[Open-Meteo](https://open-meteo.com) (CC BY 4.0) · official alerts from the NDMA Sachet CAP feed · map tiles ©
OpenStreetMap contributors · ground PM2.5 from the OpenAQ public archive · speech evaluation clips from Google FLEURS
(CC BY 4.0) · Landsat 8/9 Collection 2 surface temperature (USGS) via Microsoft Planetary Computer · translation test
sentences from Google FLEURS (CC BY 4.0) · waterlogging areas from a 2019 public GHMC list (source link kept in
`data/climate/`).
