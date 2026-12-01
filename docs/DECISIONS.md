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
- **No paid or keyed AI APIs.** Routing uses only the trained classifier (a fine-tuned multilingual-e5-large, falling back to e5-small embeddings +
  calibrated logistic regression). Safety keywords (live wire, open manhole) override it. Below 0.5 confidence, or
  "other", the complaint goes to a human review queue; corrections are stored and the admin can retrain.
- The conversational intake is rule-based: one follow-up question at a time from the department's required
  fields, at most four, and the citizen can stop any time ("that's all", "bas", "बस इतना ही").
- Machine translation was removed, so officer replies are delivered as written and the UI says so. Fixed system
  messages come from an English/Hindi phrasebook.
- Proof-of-fix checks are rules only (photo location within 500 m, perceptual-hash reuse of the citizen's photo);
  the citizen confirms the fix.

## Speech
- Primary: the browser's Web Speech API (`hi-IN` / `en-IN`). Fallback: local faster-whisper (`large-v3-turbo`, CPU
  int8), loaded on first use; `WHISPER_MODEL=` disables it (the free Render build does). Typing always works.
- **Measured** (`ml/speech/eval_whisper.py`, `ml/speech/results.json`): 120 random clips per language from the Google
  FLEURS test split (read speech): Hindi `hi_in`, English `en_us` (FLEURS has no Indian-English set; no open Hinglish
  speech test set was found, so code-mixed speech is not measured). Word error rate (WER) / character error rate:

  | Model, settings | Hindi WER / CER | English WER / CER |
  |---|---|---|
  | small, language auto-detected | 61.1% / 32.8% | 6.0% / 2.5% |
  | small, language set, beam 5 | 54.3% / 24.8% | 6.0% / 2.5% |
  | small, language set, beam 1 | 56.0% / 26.0% | 6.6% / 2.8% |
  | small, language set, beam 5, VAD (old default) | 53.7% / 24.7% | 6.2% / 2.6% |
  | medium, language set | 38.6% / 17.1% | 5.0% / 2.3% |
  | **large-v3-turbo, language set (shipped)** | **28.6% / 10.8%** | **4.7% / 2.0%** |
  | large-v3, language set | 25.5% / 9.8% | 4.6% / 2.1% |

  On this laptop's CPU, two Hindi clips of 12.9 s and 10.4 s took 3.8–7.7 s with `small`, 10.3 / 7.8 s with
  `medium` and 7.8 / 7.2 s with `large-v3-turbo`, so turbo costs about the same time as `medium` for far fewer errors.
  `large-v3` is a little more accurate than turbo but took 1.7× as long per clip on the GPU (7.6 vs 4.6 s) and was
  not timed on CPU; turbo was kept for speed.
  Setting the language helps Hindi a lot, which is why the app passes the user's UI language. Hindi is still much
  harder than English: roughly one word in four is wrong, so the transcript is shown to the citizen and every
  complaint goes through the confirmation card before it is filed.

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
- Flood model: per horizon (24/48/72 h), XGBoost over the 12 hydro-meteorological features plus five
  persistence-type features (discharge ÷ flood level today and yesterday, days above flood level in the last 4,
  above flood level today, 1-day change ÷ flood level), stacked with a logistic regression on [flooded today, model
  logit]. Trained on 2015–2021, selected on validation 2020–2021, tested on 2022-01-01 → 2026-11-22
  (`ml/flood/hybrid.py`). Live inference rebuilds the same features from the same providers. Each prediction lists
  its top factors (TreeSHAP contributions from XGBoost) and says plainly when the river is already above flood level.
  "Medium" risk starts at each horizon's validated warning threshold (0.14 / 0.16 / 0.20), "high" at 0.60.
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
- **Checked against a real ground monitor** (`ml/aqi/station_eval.py`, `ml/models/aqi/station_eval.json`). OpenAQ's
  API needs a key, but its public S3 archive does not; the only Telangana monitor in it with recent data is the US
  consulate's PM2.5 monitor in Hyderabad (hourly, 2020 → 2026-04-06). No CPCB/TSPCB station was found in a keyless form.
  On Jul 2025 → Apr 2026 (test), CAMS reads about 27 AQI points below this monitor (r ≈ 0.92). Our forecaster vs the
  monitor: 24 h MAE 29.4, 48 h 33.3, 72 h 26.8. A seasonal linear correction (monsoon vs rest; fit 2023–2024, chosen on
  H1 2025) brings that to 16.8 / 22.1 / 19.1. Carrying the monitor's own current reading forward would do better
  still (10.7 / 15.0 / 17.7), but the monitor's public feed has stopped, so that cannot run live.
- The app shows the corrected value next to the CAMS forecast only within 30 km of that monitor and only for the model
  kind it was evaluated with; elsewhere it shows the CAMS forecast alone, labelled "CAMS model estimate".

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

**Complaint routing — round 3: shipped a fine-tuned multilingual-e5-large** (`ml/routing/train_routing_v2.py`,
`ml/routing/results_round3.json`, `ml/routing/served_cpu_check.json`).
- New training data: `data/routing_paraphrases.jsonl`, 695 hand-written English/Hindi/Hinglish complaints, none taken
  from the test set (rows too similar to any test complaint were dropped). Validation is now the old template
  hold-out (225) plus 191 held-out paraphrase groups (a group = one complaint and its translations).
- Fine-tuning used batch 16 × 2 accumulation steps and bf16, so e5-base, XLM-R and e5-large now fit. Validation
  macro-F1: ft e5-large 0.967, ft MuRIL (new data) 0.916, frozen e5-large 0.911, ft e5-base 0.903, ft XLM-R 0.855;
  the shipped MuRIL scores 0.904 on the same validation set. Ensembles (weights chosen on validation) gave no gain
  over e5-large alone, so none ship.
- Test (131 complaints, as served on CPU): 0.939, macro-F1 0.939 (English 0.915, Hindi 1.000, Hinglish 0.907), against
  0.886 for MuRIL and 0.809 for e5-small + LR. On the GPU it scored 0.947; one complaint flips between bf16 and fp32.
- Confidence: 128/131 test complaints reach ≥ 0.75 (96% correct), so the 0.5–0.75 band shrank from 22 complaints to 2.
  Both of those 2 were wrong, so the review flag for that band stays. The live miss ("naali jaam, ganda paani
  sadak par") now goes to drainage at 0.98.
- `classifier.py` tries `routing_ft_e5l` first, then MuRIL (`routing_ft`), then e5-small + LR, then TF-IDF. The
  weights (2.2 GB) are git-ignored. Caveats: one training seed per model, and CPU inference takes about 0.1 s per complaint.

**Flood models — kept the shipped models (round 2).** Retrained on data through 2026-11-22 with tuned hyperparameters and
scored on the same 2022-01-01 → 2026-11-22 rows: the new models raise precision but lower recall, and their F2 (the
operational metric) is lower at every horizon (24 h 0.839 vs 0.858, 48 h 0.832 vs 0.835, 72 h 0.795 vs 0.814).
At 24 h, simple persistence ("flooding today ⇒ flooding tomorrow") had an F2 of 0.883, better than either model.

**Flood models — round 3: replaced by an XGBoost + persistence stack** (`ml/flood/hybrid.py`,
`ml/models/flood/retrain_2026/hybrid_results.json`). Candidates per horizon: persistence; XGBoost (shipped recipe)
at 0.5, with a tuned threshold, "flooded today OR p ≥ t", two thresholds (flooded / not flooded), and a logistic
stack on [flooded today, logit p]; each with the 12 base features and with five added persistence-type features.
Thresholds and the stacker were tuned on forward-chained out-of-fold predictions for 2017–2019, the candidate was
chosen on validation 2020–2021 F2, then refit on 2015–2021 (rule re-tuned on OOF 2017–2021) and every candidate
scored once on the same test rows. The stack with the added features won validation at every horizon:

| Horizon | Validation F2: stack / persistence | Test F2: stack | previous XGBoost | persistence |
|---|---|---|---|---|
| 24 h | 0.899 / 0.835 | **0.919** (P 0.81, R 0.95) | 0.858 | 0.883 |
| 48 h | 0.834 / 0.737 | **0.895** (P 0.78, R 0.93) | 0.835 | 0.823 |
| 72 h | 0.799 / 0.671 | **0.866** (P 0.77, R 0.89) | 0.814 | 0.768 |

Most of the gain comes from the added features (discharge relative to each district's flood level lets one model
pool districts whose thresholds differ by 12×); the stack adds a little on top. A few other candidates scored a
slightly higher test F2 (e.g. 24 h plain XGBoost+features at 0.5: 0.920) but lost on validation, so they were not
picked. Test events are few (≈ 500–620 positive district-days, concentrated in a handful of monsoon floods), so
differences of ±0.01 are within noise. The previous `flood_{h}.joblib` files stay in the folder; the app loads
`flood_{h}_plus.joblib` + `decision_rules.json`.

**Air quality — kept the shipped models.** The tuning search found no meaningful gain (validation differences under
~0.5 AQI points), so the round-1 models stay.

## Map, duplicate clusters and ward scorecard
- **Citizen map (`/app/map`, `GET /public/civic-map`).** Complaints and feed posts from the last 90 days on one map,
  filtered by department and status (open / in progress / resolved), with wards shaded by report count. Same privacy as
  `/public/map`: private complaints are left out, no reporter names or descriptions (masked title only), and each
  complaint dot is moved by a stable, secret-keyed offset of up to ~75 m. Feed posts are already public; they are
  rounded to 4 decimals (~11 m) and shown without the author. Tapping a dot opens the complaint or the post.
- **Clusters (`pipeline/clusters.py`).** Same department, within **200 m** of the cluster's first complaint, filed within
  **14 days** of it. Text-based duplicate search keeps 500 m / 30 days because it also needs similar wording; without
  that signal we stay tighter (about one street stretch; about how long a fault stays open before it is fixed or
  reported again). Computed on the fly from existing columns, so there is **no schema change** and old databases work.
  "N people reported this" = sum of `support_count` over members that are not merged (a merge already adds into the parent).
  Duplicate suggestions themselves are unchanged (text score); they now carry the cluster's people count.
- **Fan-out.** When an officer submits a resolution for a cluster's first complaint, every other member's citizen and
  every signed-in "+1 / me too" supporter gets one notification (deduplicated per resolution). Merged members are still
  told by the incident fan-out. Officers see clusters on the Incidents tab and can merge them with the existing bulk merge.
- **Scorecard (`/app/scorecard`, `GET /public/scorecard`).** Public, because `/public/*` endpoints already exist. Per ward
  or department over the last 30 or 90 days of complaints *filed* in the app (private and rejected left out, merged
  counted once): open, resolved, median hours to resolve, % resolved by the SLA due time, % reopened, % appealed.
  Groups under 5 complaints are flagged. The page says the numbers come only from this app's data.
- **City & ward score (who is getting work done).** Each ward shows its councillor and a 0-100 score; the city shows
  the mayor, deputy mayor and commissioner. Every name is made up (`data/civic_officials.json`). Score = 40% share
  fixed + 35% share fixed on time + 15% speed (100 at a typical fix of 2 days or less, 0 at 14 days) + 10% share not
  reopened. Shares rather than counts so busy wards are not punished for volume; no score under 5 complaints; grades
  80+ / 70-79 / below 70 (cut-offs picked so the demo city is not all "good": 11 / 15 / 4 wards over 12 months);
  trend = change of 5+ points against the previous period of the same length. Deliberately left out: parties,
  photos, opinion ratings of people, zonal officers, and officer names in public. `GET /public/scorecard?days=365`
  and `GET /public/scorecard/wards/{id}` (month-by-month filed vs fixed, top problems, oldest open complaint).

## Robustness (load and end-to-end tests)
- **Load test** (`scripts/loadtest.py`): virtual citizens sign up, then read the feed, climate and inbox, like, comment
  and file text complaints. One API process on a laptop CPU with SQLite, the fine-tuned e5-large router on CPU, rate
  limits switched off for the run (`RATE_LIMITS=false`). Results with zero errors after the fix below:

  | Users at once | Requests/s | Feed p50 / p95 | Complaint analysis p50 / p95 | Sign-up p50 |
  |---|---|---|---|---|
  | 10 | 77 | 39 / 71 ms | 0.48 / 0.60 s | 0.8 s |
  | 25 | 75 | 112 / 250 ms | 0.75 / 1.1 s | 2.2 s |
  | 50 | 65 | 295 / 807 ms | 1.0 / 2.1 s | 4.1 s |

  Sign-up is slowest because password hashing (scrypt) is deliberately expensive. The free Render instance has far
  less CPU than this laptop, so expect slower numbers there.
- **Bug found by the load test and fixed:** two complaints submitted at the same moment got the same id and the second
  failed. Ids now come from a locked per-process counter; `tests/test_concurrency.py` fails on the old code and passes
  on the new one. SQLite now waits up to 15 s for a writer instead of failing with "database is locked".
- **End-to-end tests** (`apps/web/e2e`, Playwright, desktop and phone sizes; `npm run e2e`): sign-up form, post / like
  / comment, filing a complaint through the chat (including the duplicate "+1 / Me too" path), climate / map /
  scorecard pages, no sideways scrolling on the main pages at phone width, and switching to Hindi.

## Live deployment (Render free plan)
- Light build (`deploy/render/`): TF-IDF router instead of the fine-tuned model, no server-side Whisper, 512 MB RAM.
- Render's free plan shares one outgoing IP between many apps, and `api.open-meteo.com` answered it with HTTP 429.
  The app now retries briefly, then asks Open-Meteo's `previous-runs-api` / `historical-forecast-api` hosts with the
  same query (values checked identical), and only then serves the last real reading (<= 6 h, marked stale).
- Checked on the live link: 51 API checks across citizen, officer, supervisor and admin, plus the full complaint loop
  (file → auto-route → officer proof photo → resolve → citizen confirms → closed).

## Translate, auto-detect voice, civic-only demo data
- **Translate (English / Hindi / Hinglish), `POST /translate`.** English <-> Hindi with Meta's NLLB-200 distilled 600M
  (open source, CPU, loaded on first use ~10 s, then ~2 s per sentence), one sentence at a time because NLLB dropped a
  sentence when given two. OPUS-MT (MarianMT) was tried first: 0.3 s per sentence but not usable ("Charminar" ->
  "Fourminar", "the drain is blocked" -> "the street's a drink"). NLLB cannot read Hinglish, so Hinglish goes through
  our own rules (`app/ml/translit.py`: a dictionary of common words + letter groups) into Hindi script first; Hindi ->
  Hinglish is rules only (with schwa deletion: कमला -> kamla). Results are labelled "Translated by the app". The light
  live build sets `TRANSLATE_MODEL=""`: only Hindi <-> Hinglish works there and `/meta/deployment` lists `translate`.
  The old `/translate` placeholder (always "not available") is replaced; Telugu / Urdu etc. get 422.
- **Voice language: Auto-detect by default** where Whisper runs (it identifies English / Hindi per turn); the free
  live demo has no Whisper, so it starts in the app language there.
- **Demo data is civic-only:** the seed pool skips the "other" category (pensions, ration cards, a rude bus conductor,
  a neighbour's dog). 11 made-up issues sit around the place the demo video is recorded so "Issues near you" works
  there (1 / 5 / 9 within 250 m / 1 km / 2 km); they have their own area id, so the Hyderabad scorecard leaves them out.

## Telugu and Urdu, photo to complaint, several problems in one message, status in the chat
- **Telugu and Urdu everywhere.** Screens: our English text, with Telugu/Urdu from earlier hand translations where the
  English was unchanged (about 1,230 strings each) and NLLB-200 machine translation for the rest (about 460), then
  about 60 short labels corrected by hand (NLLB turned "Feed" into "fertilizer" in Urdu). Long machine-translated
  sentences were not all reviewed by a native speaker. Urdu uses a right-to-left layout. Chat questions, emergency
  numbers and department names come from hand-written Telugu/Urdu data. Climate alert texts still fall back to English.
- **Routing Telugu / Urdu needs no new training:** the fine-tuned multilingual-e5-large router (trained on English,
  Hindi and Hinglish) got 23/23 hand-written Telugu/Urdu complaints and 120/120 template ones right. Translating to
  English first with NLLB did worse (94.4% overall), so complaints are routed as written. 23 is a small test set.
- **Photo to complaint:** CLIP ViT-B/32 (`openai/clip-vit-base-patch32`), zero-shot with prompt ensembling over 7
  problem types plus 6 "not a civic problem" descriptions; a suggestion needs >= 0.45. The descriptions were written
  before scoring. Test: 57 freely licensed Wikimedia Commons photos picked by hand (search results that did not show
  the problem were dropped): 48 right (84%), 3 no suggestion, 6 wrong (mostly water leaks read as drains or potholes);
  89% right when it suggests. 11 non-civic photos: no suggestion for any. ~54 ms per photo on CPU after a ~12 s load.
  Off on the 512 MB live demo (`PHOTO_MODEL=""`), where the chat just asks the citizen to describe the photo.
- **Several problems in one message** (`pipeline/multi.py`): the message is cut at sentence ends and joining words in
  all five languages; a clause becomes its own problem only if the router is >= 0.95 sure about it and the whole-message
  prediction gives that department >= 0.002. Thresholds were picked on template complaints (150 single, 68 pairs),
  then measured on the hand-written test complaints: 121/174 two-problem messages split correctly (Telugu 92%, Urdu
  80%, English 69%, Hindi 61%, Hinglish 34%), 6/147 single complaints wrongly offered a split. The citizen always
  confirms and can untick a part. Fixed a page bug where the single confirmation card hid the split view.
- **Status in the chat** (`pipeline/status_chat.py`): status questions recognised by phrase lists in English, Hindi,
  Hinglish, Telugu and Urdu; "my water complaint" puts water complaints first; the answer (status, officer, deadline or
  "past its deadline", or "please check and confirm") is a fixed sentence in the citizen's language, no model.


## Disaster response, open data and model upgrades (2026-12-01)

- **Flood replay** (`climate/replay.py`): the July 2022 Godavari flood at Bhadradri Kothagudem replayed day by day
  through the live flood model, each day using only data up to that day (stored ERA5 + GloFAS daily series). July 2022
  is in the model's held-out test period. Result: the 72 h probability first crossed the 72 h warning threshold (0.20)
  on 9 July (0.28), 2 days before modelled discharge passed the flood level (11 July) and 5 days before the peak
  (14 July). The "high" band (0.60) was only reached once the river was already above flood level, so we claim the
  5-day warning, not more. GloFAS is a ~5 km modelled grid, not the gauge.
- **What-if** (same file): scales a real day's rain, river flow and soil wetness and reruns the model. River flow
  dominates the model's response; rain alone on a dry day barely moves it. Shown under Climate → Advanced, for officers.
- **Rain pre-alert** (`climate/prealert.py`): priority = 0.6 × waterlogging risk score + 0.4 × percentile rank of open
  drainage/sanitation complaints within 1 km; active when today or tomorrow is forecast >= 15.6 mm (IMD "moderate") or
  the heavy-rain trigger fires. Drainage and sanitation officers get one notification per rain day. A planning ranking;
  no test of whether it reduces waterlogging was possible.
- **Before/after photo check** (`pipeline/workflow.py::_vision_check`): CLIP compares each problem's descriptions with
  "fixed" descriptions (two-way softmax). Proof photo >= 0.70 "still visible" → supervisor review (never an automatic
  rejection); < 0.30 → looks fixed; otherwise unclear. On 17 real problem photos (roads, garbage, drains) and 18 real
  "fixed" photos (repaved roads, swept streets, clear drain grates, checked by eye) it flagged all 17 problem photos,
  passed 13 of 18 fixed ones and sent 5 to a person, with no fixed photo flagged. The thresholds were chosen on these
  same 35 photos, so this is a small check, not a held-out result.
- **Pothole size model: tried and dropped.** A public YOLOv8 pothole-segmentation model (no licence on its model card)
  found "potholes" in 6 of 6 power-line photos and 5 of 7 freshly paved roads at its default threshold, and missed most
  real potholes at a stricter one. Not shipped.
- **Repair cost range** (`pipeline/repair_cost.py`, `data/repair_costs.json`): only for potholes, from GHMC's own
  figures as reported by Deccan Chronicle (27 July 2021): about Rs 1,600 budgeted and Rs 7,396 actually spent per
  pothole. No published rates were found for other repairs, so they show no estimate.
- **"I need help"** (`routers/help.py`): anyone can ask; who (older person, child, pregnant, disabled, ill, alone) and
  what (rescue, medical, food and water, shelter, power for a device). Staff list sorted by: most vulnerable "who" +
  most urgent "need" + 0.5 × people (max 6) + 0.25 × hours waiting (max 6). Sorting only. Phone and name staff-only.
- **Rumour check** (`climate/rumour.py`): keyword rules in five languages find the claimed hazard; verdict from active
  official NDMA Sachet alerts for the area, then our forecasts. Dam-gate and earthquake claims are "can't check". On
  30 messages we wrote (6 per language) the hazard was found correctly in all 30; this tests the rules, not real use.
- **Personal heat risk** (`climate/heat_risk.py`): NOAA heat index and UTCI (shade, MRT = air temperature) from
  ECMWF's thermofeel 2.3. Level from the hottest hour's UTCI against the official stress lines (32/38/46 °C); at-risk
  groups one category earlier (26/32/38 °C), an app choice. A simple WBGT was tried and dropped: without sun and wind
  terms it gave 27 °C WBGT on a 26 °C December day.
- **Ward heat from satellite** (`ml/heat/build_ward_lst.py` → `data/climate/ward_lst.json`): Landsat 8/9 Collection 2
  Level-2 surface temperature via Microsoft Planetary Computer STAC; 10 scenes, 1 April – 31 May 2023–2025, cloud
  < 5 %, QA cloud/shadow/water masked; clear-pixel mean per ward per scene, median across scenes. City median ward
  43.4 °C at the ~10:30 am pass; hottest Falaknuma +1.3 °C, coolest Tarnaka −1.4 °C; NDVI vs LST r = −0.48 over 30
  approximate ward polygons.
- **Open data + Open311** (`routers/opendata.py`): CSV, GeoJSON and a read-only Open311 GeoReport v2 API (services,
  requests with service_code/status/date filters). Private complaints excluded, no names or citizen text, coordinates
  rounded to 3 decimals. No POST: complaints are filed in the app, where safety and duplicate checks run.
- **WhatsApp sharing of alerts**: a wa.me link with the alert, what to do now (four languages) and the official
  sources. No WhatsApp Business account or paid API.
- **Splitter upgrade** (`pipeline/multi.py`): clauses are now only candidate cut points; every grouping into 2–3
  consecutive parts is routed in one batch, and the grouping whose weakest part is most confident wins (all parts
  >= 0.95, different departments, share >= 0.002 — same thresholds as before). Same 174 hand-written messages:
  121 → 128 correct (70% → 74%; Hinglish 34 → 52%, Hindi 61 → 70%, English 69 → 66%, Telugu 92%, Urdu 80%); false
  splits 6 → 5 of 147. Six Hinglish test messages were looked at while finding the cause; no thresholds were re-tuned.
  About 0.55 s per long message on CPU.
- **Photo prompts for water leaks**: chosen on 7 separately downloaded photos (5 leaks, 2 drains: 3/7 → 5/7), then
  checked on the unchanged 57-photo test: 48 → 49 right (84% → 86%), wrong department 6 → 5, right when it suggests
  89% → 91%. On 14 new non-civic photos both the old and new prompts made one suggestion (a flooded rice field).
- **Not done:** a smaller router for the live server (only matters for the live demo, which is not being updated now).

## Translation: IndicTrans2 replaces NLLB-200 (2026-12-01)

- **Test:** 100 sentences per direction from Google FLEURS (the FLORES sentences with their human translations in
  English, Hindi, Telugu and Urdu, matched by sentence id; 261 exist in all four). FLORES itself and IN22 are gated, so
  they were not used. Neither model was trained on these. Both models: beam size 4, max length 256; score chrF++
  (sacrebleu, word order 2); time = one sentence at a time on this laptop's CPU.

  | Direction | NLLB-200 600M | IndicTrans2 (dist.) | ms/sentence NLLB → IT2 |
  |---|---|---|---|
  | en → hi | 55.2 | **59.2** | 2104 → 870 |
  | en → te | 54.3 | **59.5** | 2360 → 849 |
  | en → ur | 46.6 | **50.2** | 2355 → 945 |
  | hi → en | 63.4 | **66.6** | 1876 → 552 |
  | te → en | 63.4 | **66.1** | 1779 → 554 |
  | ur → en | 58.6 | **59.9** | 1978 → 615 |
  | te → hi | 47.5 | **48.5** | 2306 → 945 |
  | ur → te | 44.6 | **45.6** | 2805 → 967 |

  IndicTrans2 is better in all 8 directions (+1.0 to +5.2) and 2–3× faster. 100 sentences per direction is a modest
  sample; the Indian↔Indian gains (+1.0) are small.
- **Models:** indictrans2-en-indic-dist-200M, indic-en-dist-200M and indic-indic-dist-320M (gated on Hugging Face;
  the project owner accepted AI4Bharat's terms).
- **How it runs:** the models' own code needs transformers 4.x; the app uses transformers 5. A port to transformers 5
  (own tokenisation + a tie_weights fix) was tried and rejected: beam search over a batch ran away, and even one
  sentence at a time 0 of 20 outputs matched the 4.x outputs and quality visibly dropped. So IndicTrans2 runs in a
  helper process with its own environment (`.venv-mt`: torch CPU + transformers 4.46.3,
  `services/api/indictrans_worker/`); the API starts it on first use and talks to it with one JSON line per request.
  Its output was checked identical to the benchmarked setup on 100/100 sentences (5 directions × 20).
- **Pre/post-processing:** IndicTrans2's IndicProcessor (normalisation, script unification, placeholders) converted from
  Cython to plain Python (`indictrans_worker/indic_processor.py`, MIT licence notice kept as its licence requires), because the
  toolkit needs a C++ compiler to install on Windows. Urdu input uses urduhack's character normaliser; its package
  start-up imports TensorFlow, so only its plain cleaning modules are loaded.
- **Fallback:** without `.venv-mt` or the model downloads, or if the helper fails, translation uses NLLB-200 as before.
  Off in tests and on the 512 MB live demo (`INDICTRANS=false`).

## Chat fixes from a real voice test (2026-12-01)

- **Place names said or spelled differently** (`refdata.ward_by_mention`): after exact names and aliases, a
  spelling-tolerant match compares consonant skeletons (spaces, vowel signs, nukta, anusvara, virama, Latin vowels and
  doubled letters ignored), on 1–3 whole words only, skeletons of 4+ letters. "चार मिनार" (speech recognition's split),
  "चारमिनार", "Char Minar", "Kukatpalli" now match. "complaint" no longer risks matching Kompally. On the 147
  hand-written test complaints it found 2 extra wards, both correct spellings (Malkajgiri, Mehdipatnam), and no false ones.
- **Replies follow the screen language** (`routers/citizen.py`): an English screen gets English replies and buttons
  even to Hindi speech (the user found tapping "Show in English" every time tiring). The complaint keeps the language
  it was said in, and Telugu/Urdu/Hindi screens still get replies in that language.
- **Fewer questions** (`pipeline/intake.py`): at most 2 follow-ups (place if missing, then a photo, then other missing
  details); yes/no details such as "blocking traffic?" or "water entering homes?" are not asked in the chat: danger is
  caught by the emergency check on what was said, and the confirmation form still has those fields. A missing place
  is still asked, even past the limit. The screenshot's message now gets 2 questions (photo, since when) instead of 4.
- **Server read-aloud** (`ml/tts.py`, `/speech/tts`): was a stub that always answered "not configured", so the Listen
  button showed "No voice" wherever the browser lacked a Hindi/Telugu/Urdu voice. Now Meta's MMS-TTS voices (VITS,
  offline, CPU; about 0.5–1 s per sentence, ~5 s first load per language) read English, Hindi (and Hinglish via
  Devanagari), Telugu and Urdu. The browser's own voice is still tried first. Voice licence: CC BY-NC 4.0
  (non-commercial). Off in tests and on the 512 MB live demo.
