# Decisions

Choices made while building, with the reason for each.

## Product
- **Placeholder name "CivicPulse".** Set in one place per layer: `apps/web/src/app/brand.ts`, `APP_NAME` in
  `services/api/app/core/config.py`, `index.html` and the PWA manifest in `apps/web/vite.config.ts`.
- **Languages: English and Hindi.** Code-mixed Hindi-English (Hinglish) is detected and routed. Telugu and Urdu
  were removed from the UI, data and fonts.
- **Region: Hyderabad / Telangana.** The departments, wards and officers are Hyderabad's; the flood model covers
  four Godavari-basin districts in Telangana; the air-quality model is trained on ten Telangana cities.

## Accounts
- Anyone can sign up with a username and password (scrypt hash, standard library). The session is a signed token in
  an httpOnly, SameSite=Lax cookie (30 days). Officer, supervisor and admin accounts come from the seed script; the
  sign-up endpoint can only create citizens.
- The signing secret is generated on first run into `services/api/.secret` (git-ignored).

## Complaints and routing
- **No paid or keyed AI APIs.** Routing uses only the trained classifier (multilingual-e5-small embeddings +
  calibrated logistic regression). Safety keywords (live wire, open manhole) override it. Below 0.5 confidence, or
  "other", the complaint goes to a human review queue; corrections are stored and the admin can retrain.
- The conversational intake is rule-based: one follow-up question at a time from the department's required
  fields, at most four, and the citizen can stop any time ("that's all", "bas", "बस इतना ही").
- Machine translation was removed, so officer replies are delivered as written and the UI says so. Fixed system
  messages come from an English/Hindi phrasebook.
- Proof-of-fix checks are rules only (photo location within 500 m, perceptual-hash reuse of the citizen's photo);
  the citizen confirms the fix.

## Speech
- Primary: the browser's Web Speech API (`hi-IN` / `en-IN`). Fallback: local faster-whisper (`small`, CPU),
  loaded on first use; `WHISPER_MODEL=` disables it. Typing always works.

## Community feed
- Posts are flagged / solved / update, with up to four photos (re-encoded to WebP, EXIF removed), a category, and
  an optional place name and GPS point. Only the author can change the status or remove a post.
- Likes and comments notify the author; marking a post solved notifies everyone who liked or commented, once.
- Participation points are capped per day and stored in a ledger so nothing is counted twice. They measure
  participation, not verified impact, and the UI says so.

## Climate
- Live data: Open-Meteo forecast (weather, rain), CAMS air quality (US AQI scale), GloFAS river discharge, and the
  NDMA Sachet CAP feed for official alerts. All keyless. A failed provider is shown as unavailable; nothing is
  substituted.
- Warnings on the Climate page are rules applied to the provider forecast (thunderstorm codes, IMD heavy-rain
  thresholds of 64.5 / 115.6 / 204.5 mm, gusts ≥ 62 km/h, max temperature ≥ 40 °C, US AQI > 150) and are labelled
  as forecast-based, not official.
- Flood model: XGBoost classifiers for 24/48/72 h trained on 2015–2021 and tested on 2022–2025; live inference
  rebuilds the same 12 features from the same providers. Each prediction lists its top factors (TreeSHAP
  contributions from XGBoost).
- Drought: SPI-1/SPI-3 against a 2015–2021 calendar-month gamma baseline plus a soil-moisture z-score. The
  forecast API keeps only ~2 months of past rain, so older days come from the ERA5 archive.
- Alert engine (every 30 min): high flood risk notifies every citizen, medium risk those within 100 km; forecast
  warnings and relevant active official alerts notify citizens by home area (default Hyderabad). Each alert is
  deduplicated per user.

## Air-quality model (ml/aqi)
- Target: US AQI (CAMS estimate) 24/48/72 h ahead. Only information available at forecast time is used.
- Time-based split; model selection on the validation period only; test scored once. Baselines: persistence and
  climatology (city × month × hour). Candidates: LightGBM per horizon and a GRU over the last 168 hours.
- The app serves the LightGBM models (light CPU inference). Metrics shown in the app come from `metrics.json`
  written by the training run.

## Training round 2 (GPU) — results and what was shipped
All numbers below come from the runs' own result files (`ml/models/routing_ft/results.json`,
`ml/models/flood/retrain_2026/retrain_results.json`, `ml/models/aqi/tuning/tune_results.json`).

**Complaint routing — shipped the fine-tuned MuRIL model.**
- Final test: 131 English/Hindi/Hinglish complaints (32 from `human_test.jsonl` + 99 in `handwritten_enhi.jsonl`,
  written for evaluation only). Never used for training, selection or calibration.
- Previously deployed router (e5-small + LR): accuracy 0.809 (English 0.894, Hindi 0.878, Hinglish 0.651).
- Fine-tuned MuRIL (selected on validation macro-F1): accuracy 0.886, macro-F1 0.885 (English 0.851, Hindi 0.951,
  Hinglish 0.861). Frozen e5-large + LR scored 0.893 on the test set but had lower validation scores, so it was not
  selected. Fine-tuned e5-base and XLM-R ran out of memory on the shared GPU and have no result.
- Its raw probabilities were nearly flat, so a temperature (0.0497) was fitted on the validation split. With it,
  107/131 test complaints reach confidence ≥ 0.75 (96% correct), 22 land in 0.5–0.75 (55% correct, routed with a
  flag), 2 go to human review.
- The weights (913 MB) are not committed to git; without them the app falls back to the e5 router automatically.
  Admin "retrain" still retrains the e5 head from human corrections; the fine-tuned model is retrained offline.

**Flood models — kept the shipped models.** Retrained on data through 2026-11-22 with tuned hyperparameters and
scored on the same 2022-01-01 → 2026-11-22 rows: the new models raise precision but lower recall, and their F2 (the
operational metric) is lower at every horizon (24 h 0.839 vs 0.858, 48 h 0.832 vs 0.835, 72 h 0.795 vs 0.814).
Honest caveat: at 24 h, simple persistence ("flooding today ⇒ flooding tomorrow") has an F2 of 0.883, better than
either model; the models add value mainly at 48–72 h (72 h: 0.814 vs persistence 0.768) and in ranking (ROC-AUC 0.98+).

**Air quality — kept the shipped models.** The tuning search found no meaningful gain (validation differences under
~0.5 AQI points), so the round-1 models stay.
