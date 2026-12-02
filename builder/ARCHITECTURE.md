# Green Bull Algo Builder — কোড-মানচিত্র

**নিয়ম:** `algo_builder.py` জেনারেটেড, হাতে এডিট করবেন না। এডিট করুন `src_py/` ও `ui/`-এর ছোট ফাইলে, তারপর `python make.py`।
ফাইল সাজানো ক্রমে (নামের সংখ্যা) জোড়া লাগে; প্রতিটি ফাইল একটাই কাজ করে।

## Python — `src_py/`
| ফাইল | কাজ |
|---|---|
| 00_head, 10_data | ইমপোর্ট/কনস্ট্যান্ট; CSV/SQLite ডেটা লোড, ক্যাশ |
| 20_indicators, 30_conditions | ইন্ডিকেটর; এন্ট্রি/এক্সিট কন্ডিশন |
| 40_settings, 50_stats | সেটিংস স্কিমা ও মাইগ্রেশন; পরিসংখ্যান |
| 60_engine, 70_selling | BUY ইঞ্জিন; SELL/মাল্টি-লেগ ইঞ্জিন |
| 80_copilot, 82_portfolio, 85_tuning | LLM কো-পাইলট; পোর্টফোলিও ব্যাকটেস্ট; স্টেপ/স্ইপ |
| 90a–90h_ai_* | GB-QAI v4 AI কোর (নিচে বিস্তারিত) |
| 94_charts, 95_presets, 96_server, 96_vault | চার্ট-ডেটা; প্রিসেট; HTTP-হেল্পার; ফাইল-ভল্ট (পুরনো) |
| 97_livechart | লাইভ-চার্ট ফিড-অ্যাডাপ্টার + SSE + টিকার |
| 97a–97d_store_* | AppStore: কোর/SecretBox · SQLite · MongoDB · অ্যালার্ট+প্রোফাইল API |
| 98a_paper_core … 98c_paper_run | পেপার/লাইভ সেশন, Upstox ফিড |
| 98d_jobs_server, 98e_main | জব-রানার ও HTTP হ্যান্ডলার; `main()` + HTML স্লট |

## UI — `ui/`
`index.html` (শেল) · `css/10_base, 90_theme` · `js/`: 00_core (হেল্পার) · 10_build · 20_jobs · 30_results · 32_analytics · 34_tradechart · 40_tune · 45_library · 47_data · 48_tune_viz · 50_sell_lab · 60_ai · 61_ai_v4 · 64_screenai · 65_ai_inline · 70_paper · 75_tabs · 80_livechart · 85_home · 88_profile · 99_init

## নতুন স্ক্রিন যোগ করতে
১) `ui/js/NN_নাম.js` (renderXxx) ২) `75_tabs.js`-এ ট্যাব-নাম ৩) দরকারে `src_py/` নতুন মডিউল ও `98d`-এ রুট ৪) `python make.py`।

## মার্কেট স্ক্রিন (Scanner / Charts / Intel / Fundamental / Portfolio / Screen AI)
- `84a_mdata_core.py` — ইউনিভার্স, অ্যাডাপ্টার (Yahoo, DEMO), ক্যাশ + সার্কিট-ব্রেকার। নতুন উৎস: `register_mdata(name, obj)`।
- `84b_scanner.py` — ইন্ডিকেটর, স্ক্যান, সিগন্যাল, নিয়ম-ভিত্তিক ডায়াগনসিস (bn/en/hi)।
- `84c_mkt_api.py` — `/api/mkt/*` ডিসপ্যাচ (scan, chart, global, news, fund, portfolio, ai, source, universe)।
- UI: `52_mkt_common.js` (সাধারণ উপাদান), `54_scanner`, `56_mchart`, `58_intel`, `60_fund`, `62_portana`, `64_screenai` (এখন Omni-AI); CSS `92_market.css`।
- ডেটা আসল উৎস থেকে না এলে ডেমোতে নামে এবং UI-তে "DEMO ডেটা" ব্যাজ দেখায়।

## ডিজাইন-সিস্টেম ও শেল (2050 রিডিজাইন)
- `ui/css/95_system.css` — টোকেন (:root), হেডার, সাইডবার/ড্রয়ার/নিচের নেভ, কম্পোনেন্ট (card, badge, toggle, empty, kpi), পেজ-নির্দিষ্ট স্টাইল।
- `ui/js/01_icons.js` — SVG আইকন সেট `ic(name)`; `deemoji()` + MutationObserver যেকোনো ইমোজিকে আইকনে বদলায়।
- `ui/js/75_tabs.js` — `PAGES` রেজিস্ট্রি (১৯ পেজ) + `showTab`। নতুন পেজ = রেজিস্ট্রিতে এক লাইন + `renderXxx` ফাংশন + `index.html`-এ `<section id="t-xxx">`।
- `ui/js/76_shell.js` — সাইডবার/ড্রয়ার/বটম-নেভ/সার্চ/বেল। কমন কম্পোনেন্ট: `52_mkt_common.js`।
- নতুন পেজ: `89_alerts` (+ ব্যাকএন্ড `84d_alerts_engine.py`, `gb_alerts.db`), `91_settings`, `92_profilepage`, `93_stock`, `62_portana` (Portfolio + Analytics)।

## Paper Trading ও Data Manager ওয়ার্কস্পেস
- `84e_paper_manual.py` (`/api/pm/*`) + UI `72_paper_page.js`: ম্যানুয়াল ভার্চুয়াল অ্যাকাউন্ট (MARKET/LIMIT/SL/SL-M, MIS/CNC, পজিশন-সাইজ, জার্নাল, অ্যানালিটিক্স); স্ট্র্যাটেজি রিপ্লে/লাইভ আলাদা ট্যাবে (`70_paper.js`, `PP_ROOT`)।
- `84f_datamgr.py` (`/api/dm/*`) + UI `47a_data_manager.js`: ডেটা-গুণমান, প্রোভাইডার স্ট্যাটাস, স্টোরেজ, CSV যাচাই/এক্সপোর্ট, লগ।
- `31_results_tabs.js`: Backtest Results-কে ৬ ট্যাবে গ্রুপ করে (রেন্ডার-পরবর্তী)।

## গ্রাফিক্স
- `assets/*.webp` (লোগো, হেডার-ষাঁড়, রোবট — ব্যবহারকারীর ডিজাইন-ডেমো থেকে) → `python3 gen_assets.py` → `ui/css/05_assets.css` (CSS ভ্যারিয়েবল `--art-*`)। নতুন আর্ট = ফাইল যোগ + gen_assets চালানো।
- `ui/css/96_art.css`: আর্ট ব্যবহার, KPI আইকন-টাইল, AI প্যানেল, মসৃণতা (ট্রানজিশন, স্কেলেটন, মোবাইলে blur বন্ধ)।
- লাইভ চার্ট: LW বার/ইন্ডিকেটর যাচাই (`okBar`), আঁকতে না পারলে অটো ক্যানভাস-ফলব্যাক (`probe`/`dump`)।

## ব্র্যান্ড-গ্রাফিক্স
- `ui/assets/*.webp` (bull_head, logo_full, ai_head, hero, hero_bull) — `make.py` এগুলোকে `--img-<নাম>` CSS ভ্যারিয়েবলে (data URI) এমবেড করে; `97_art_img.css` ব্যবহার করে (হিরো ব্যানার, পেজ-শিরোনাম আর্ট, AI অবতার, স্প্ল্যাশ, আইকন-রেইল)।
- ছবি বদলাতে চাইলে শুধু `ui/assets/` ফাইল বদলে `python make.py`।


## GB-QAI v4 (AI কোর)
**নীতি:** সব সংখ্যা ইঞ্জিনের; LLM (ঐচ্ছিক) শুধু সারাংশের ভাষা মার্জিত করে এবং ইঞ্জিন-তথ্যে নেই এমন সংখ্যা আনলে তার উত্তর বাতিল হয়। বাছাই শুধু TRAIN-ডেটায়। মার্কেট-ডেটা `demo` হলে সব রায় বন্ধ (`demo_blocked: true`)। AI কখনও ব্রোকার-অর্ডার পাঠায় না।

| ফাইল | কাজ |
|---|---|
| `90a_ai_exec_plan.py` | ইকুইটি/F&O এক্সিকিউশন-প্ল্যান: Entry, SL, T1, T2, TG, ব্রেকইভেন, ট্রেইল, হোল্ড-শর্ত, টাইম-স্টপ, প্রস্থান-ট্রিগার, ঝুঁকি-ভিত্তিক সাইজ; পজিশন-রায় |
| `90b_ai_fno_quant.py` | Yang-Zhang ভোল, Variance Ratio, Kaufman ER, ফিউচার-ভলিউম ফ্লো, ভোল-সারফেস, VRP z, OI Tier-2, রেজিম (`analyze_fno_state`) |
| `90c_ai_equity_quant.py` | রেসিডুয়াল মোমেন্টাম, OU হাফ-লাইফ, VCP, ৩-অবস্থার রেজিম, সুইং/দীর্ঘমেয়াদি স্কোর (`score_universe_quant`, `analyze_equity_full`) |
| `90d_ai_advisor.py` | Advisor v1–v3 একত্র + `advise_v4`: Q-স্কোর, DSR, ব্লক-বুটস্ট্র্যাপ MC, ৩০-রান অ্যাসিড টেস্ট, Promotion Gate (VERIFIED/SANDBOX/REJECTED) |
| `90e_ai_portfolio.py` | ইকুইটি-পোর্টফোলিও কোয়ান্ট (ঝুঁকি-অবদান, টেইল-কোরিলেশন, স্ট্রেস, রিব্যালান্স, হোল্ডিং-সিদ্ধান্ত), অ্যালগো-পোর্টফোলিও ও ওভারল্যাপ-যাচাই |
| `90f_ai_psychology.py` | ছয়টি আচরণ-ডিটেক্টর, আচরণগত স্কোর, কুলডাউন, অটো-পোস্টমর্টেম → মেমরি |
| `90g_ai_manual.py` | ১৯টি ট্যাবের কাঠামোবদ্ধ ম্যানুয়াল (`AI_MANUAL`), বাংলা/English/Banglish `search_manual`, যাচাই-করা `build_ui_actions` (navigate, open_stock, apply_settings, run_job, load_case; অর্ডার-অ্যাকশন নেই) |
| `90h_ai_core.py` | `UnifiedGreenBullAI`: `route_intent` (ছয় লেন্স: APP_GUIDE, EQUITY_QUANT, FNO_QUANT, STRATEGY_ARCHITECT, PORTFOLIO_MANAGER, PSYCHOLOGY_COACH), দ্বি-স্তর JSON আউটপুট, ডেমো-ব্লক, মেমরি-রিকল, `ai_api` |
| `97a_store_core.py` | `save_ai_memory` / `search_ai_memory` (এপিসোডিক মেমরি), `append_ai_chat` / `list_ai_chat` |
| `80_copilot.py` | `llm_chat`, মাল্টি-লেগ আইডিয়া, `copilot_parse_constraints` (কী ছাড়াও নিয়ম-ভিত্তিক ফলব্যাক) |

**আউটপুট (Layer 1 + Layer 2):** `lens, lenses, verdict, demo_blocked, summary_bn, execution_plan, quant_xray, behavioral_note, memory_recall, ui_actions, llm_used`। রায়: `BUY_NOW, SELL_NOW, BUY_ON_PULLBACK, HOLD, TRAIL, BOOK_PARTIAL, EXIT, AVOID, NO_TRADE, GUIDE, AUDIT`।

**রুট (`98d_jobs_server.py`):** `POST /api/ai/chat` · `/api/ai/analyze` (`kind`: equity | scan | fno | portfolio) · `/api/ai/psychology` · `/api/ai/manual`; জব-কাইন্ড `advise_v4`; `/api/copilot` `mode:"constraints"`।

**UI:** `64_screenai.js` (Omni-AI ড্রয়ার, `collectAIContext`, `renderAIMessage`, পূর্ণ-পর্দা `sai`; `76_shell.js` একবার মাউন্ট করে, মোবাইল বুল-বোতাম খোলে) · `61_ai_v4.js` (Advisor v4: গেট, DSR/CVaR/Kelly, MC ফ্যান, অ্যাসিড টেস্ট; `60_ai.js` থেকে `advV4Card`) · `65_ai_inline.js` (স্ক্যানার স্কোর, স্টক/ফান্ড প্ল্যান-উইজেট, Portfolio Shield, পেপার আচরণ-স্ট্রিপ) · CSS `96_art.css` (ড্রয়ার/কার্ড)।

**সীমাবদ্ধতা:** F&O প্রিমিয়াম ATM IV-ভিত্তিক BS-মডেল অনুমান ও মার্জিন নোশনালের প্রায় ১৩% (প্ল্যানে লেবেলসহ); ইকুইটি-স্কোর নিয়ম-ভিত্তিক র‍্যাংকিং, পূর্বাভাস নয়।


## Development policy — 2026-12-02
- প্রতিটি কোড পরিবর্তনের সঙ্গে README.md ও builder/ARCHITECTURE.md আপডেট বাধ্যতামূলক।
- পরিবর্তিত মডিউল, API, ডেটা-ফ্লো, সেটআপ, নিরাপত্তা, টেস্টের ফল ও অসম্পূর্ণ কাজ নথিভুক্ত করতে হবে।
- Generated algo_builder.py সরাসরি সম্পাদনা নয়; source পরিবর্তন করে python make.py চালাতে হবে।
- কোনো credential বা secret Git-এ রাখা যাবে না।
- Pre-live backlog: বিদ্যমান Vault audit, secure login, database service accounts, PostgreSQL migration, integration tests ও app build। যাচাই শেষ না হওয়া পর্যন্ত real-order execution চালু করা যাবে না।
- এই এন্ট্রি শুধু development policy; কোনো security implementation বা test completion দাবি করছে না।

### 2026-12-02 — Credential Vault fail-closed patch
`builder/src_py/97a_store_core.py`: `StoreCommon.get_profile_secret()` এখন decryption/JSON error বা non-object profile পেলে exception দেয়; খালি credential দিয়ে পুরনো encrypted profile overwrite করে না। বিদ্যমান encryption format অপরিবর্তিত। Source commit `701f130`। Generated builder rebuild (`cd builder && python make.py`) ও regression tests এখনও বাকি; live readiness দাবি করা হচ্ছে না।

### 2026-12-02 — Profile secret export restriction
`builder/src_py/98d_jobs_server.py`: profile GET (`include_secrets=1`) এবং POST (truthy `include_secrets`) এখন HTTP 403 ফেরত দেয়। সাধারণ secret-free backup অপরিবর্তিত রাখার উদ্দেশ্য। Secure authentication ও পূর্ণ export-path audit শেষ না হওয়া পর্যন্ত secret export নিষিদ্ধ। Source commits `c0615b1`, `4df1816`; generated builder rebuild এবং runtime/regression tests বাকি। এটি পূর্ণ authentication নয়।

### 2026-12-02 — Authentication primitives
`97a_store_core.py`: `auth_hash_password`, `auth_verify_password` (PBKDF2-HMAC-SHA256, 600000 iterations, random 16-byte salt, constant-time comparison), `auth_new_session_token` (32 random bytes), `auth_session_digest` (SHA256). Source commit `258c336`। এখনও login route, persistent session storage, expiry, revocation, authorization, rate limiting, UI, rebuild ও tests যুক্ত/যাচাই করা হয়নি; public deployment নিষিদ্ধ।

### 2026-12-02 — Persistent session foundation
`97a_store_core.py`: `AuthSessionStore(path)` creates SQLite `auth_sessions(digest, user_id, expires)` with expiry index. `issue` returns random token, stores SHA256 digest only; default TTL 3600s, maximum 86400s. `resolve` rejects expired/invalid tokens; `revoke` and `revoke_user` invalidate sessions. Source commit `525f8bf`। HTTP login/logout, user verification, UI, generated rebuild and tests pending; not an active authentication system.

### 2026-12-02 — Account authentication foundation
`97a_store_core.py`: `AuthAccountStore` adds SQLite `auth_accounts(user_id, password_hash)`, explicit provisioning, password verification with dummy hash for unknown IDs, login issuing a session, and logout revoking it. Source commit `03de0ca`। Public registration intentionally absent; profile ownership binding, trusted provisioning CLI, HTTP integration, rate limiting, rebuild and tests pending. Do not expose server publicly.

### 2026-12-02 — Authentication regression tests
`builder/tests/test_auth_foundation.py` covers password salts/verification, invalid credentials, hashed session storage, expiry and logout. Run `python -m unittest discover -s builder/tests -p test_auth_foundation.py` from repository root. Test commit `f39b50a`; execution not yet verified. HTTP integration and generated rebuild remain pending.

### Builder key lifecycle and generated runtime

`97b_store_sqlite.py` publishes a private, fully written temporary key using an atomic hard link. Concurrent initializers open the winning file with no-follow semantics. Existing nonempty SQLite app databases require their original key or configured environment override. Read failures propagate before the store opens. `98e_main.py` omits the Mongo connection URI from migration completion output. The rebuilt single file includes these changes, session primitives and disconnected-client handling. Builder tests run alongside the backend suite in CI. The separate market service runs its SQLite status snapshot in Starlette's worker pool.

SQLite memory and chat upserts check the stored owner in the conflict clause. MongoDB upsert filters match both the document ID and owner. A cross-owner ID collision fails before replacing another profile's data.

### Android client boundary

The Flutter app calls the separate loopback market API on port 8000. The client sends GET /status on startup and POST /update on explicit user input. Requests reject redirects. Android cleartext access is scoped to 127.0.0.1. The build script generates the Android scaffold in a temporary directory, installs the network policy, runs analysis and widget tests, and emits a debug APK. The app has no session, credential or broker-order storage.

The Android status screen checks that the widget is still mounted before displaying an asynchronous response or connection error.

Order previews in the private HTTPS desk resolve account ownership inside the session-scoped PostgreSQL transaction. The calculation uses decimal arithmetic and has no credential read, broker transport or ledger write. Repeating a preview has no execution side effects.

The Android market service validates the HTTP Host, loopback peer and browser origin before reading status or scheduling downloads. Status bypasses browser caches. Worker startup failure resets the running flag so later requests can retry.

The Android application ID is `app.greenbull.green_bull`.

Paper start, stop, reset and load share a lifecycle lock. New session IDs include a random suffix. Loaded sessions acquire the owner from the scoped store lookup. Paper market-data workers capture that owner before starting and obtain only that profile's credential. File-only feeds continue to work without a profile store.

### Termux / Python 3.14 — vault publication and authentication connections
Both local vaults use POSIX `fcntl.flock` on the containing directory, private temporary files, file fsync, atomic replacement and directory fsync. Publication checks for an existing destination under the lock; existing keys and dangling symlinks are not replaced by cooperating writers. Stop all old Green Bull processes before upgrading: the lock is advisory, not protection against non-cooperating writers or a compromised OS account. Use a trusted local app-private directory with POSIX locking and atomic rename support (not Android shared storage). Existing key/ciphertext formats, AES-GCM scope, ownership checks and missing-key refusal are unchanged. Concurrent backend initializers reuse the winning key. Authentication SQLite transactions close their connections after commit/rollback. Tests include concurrent creation and writes without `os.link`, no-overwrite and symlink checks. Run the builder and backend unittest discovery suites and rebuild with `python builder/make.py`. This patch does not enable live trading or complete PostgreSQL/Flutter integration.

## Local Android and Builder services

From the repository root, run `python backend/local_start.py market` in one Termux session and `python backend/local_start.py builder` in a second. The existing Android market client remains on `127.0.0.1:8000`; open `http://127.0.0.1:8001` in the phone browser for the original Builder. Stop any old server on the corresponding port first. Both commands stay in the foreground. Builder starts in market-only mode to limit memory use; opt into option-history loading with `python backend/local_start.py builder --full-builder --from 2026-11-01` (choose dates appropriate to the available history). The launcher does not change database schemas, authentication or live-order settings; existing Builder startup behavior is unchanged. Do not expose either service publicly. Run `python -m unittest discover -s backend -p 'test_local_start.py' -v`. Four isolated launcher tests passed; they mock process launch, and do not establish real two-service operation on Android. Native Flutter Builder integration and a new APK remain pending.

## Android local Builder screen

The Flutter market screen adds an **Algo Builder খুলুন** action. A fixed Android method channel launches a non-exported native WebView activity pointed only at `http://127.0.0.1:8001/`. The market API remains on port 8000. The WebView enables JavaScript and DOM storage for the existing local UI, blocks navigation away from the fixed loopback origin, disables file/content access and new windows, and exposes no JavaScript-to-native bridge. HTTPS subresources used by the existing UI are not an offline guarantee. Run the two local launchers in separate Termux sessions; use the Builder screen's reload and return controls. Full backtests require the appropriate data window and option history. This is a local UI wrapper, not a native rewrite, a remote authenticated deployment, or a standalone backend; the existing local trust boundary and trading settings remain unchanged. Widget tests cover the launch action and error message. Android device WebView behavior and full end-to-end testing remain pending; CI analysis, tests and APK compilation must succeed before merging.

Flutter 3.50.1 compatibility: retain the scaffold's material_ui import in the app and widget tests. The previous Android CI run failed on deprecated Flutter Material imports; analysis, widget tests and APK compilation must be rechecked.

## Advisor page: V4 and LLM only
The AI Advisor page now renders a single V4 Promotion Gate form and the optional LLM copilot. Legacy quick/full Advisor, V3 launch controls, legacy request box and their results are no longer rendered. The LLM explanation action reads the V4 result (gate, risk metrics and recommended plan), not the old Advisor state; before a V4 result exists it asks the user to run V4. The extra Omni explanation shortcut inside the V4 result is removed from this page; Omni remains available elsewhere. LLM idea-to-Case and chart commands remain available even with no active Case. Legacy Python engines, APIs, saved strategies and historical data are unchanged. Mobile Chromium regression assertions cover the visible controls and the V4 explanation payload using a mock LLM response. Generated Builder is updated from the changed source spans and must match the normal CI rebuild byte-for-byte before merge.

## Market status query consistency
`backend/store.py::summary` aggregates per-day candle counts, range and OHLC quality in one SQLite statement per instrument rather than three independent reads. This keeps each instrument's metrics on one statement snapshot, preserves the existing 360-bar short-day rule and null handling, and needs no database migration or new index. Synthetic SQL parity was checked on 438,000 candles plus empty and edge-case instruments; measured in-memory speed improvement was small, and Android performance has not been measured. `backend/test_market_summary.py` checks empty data, quality counts, instrument separation and single-statement execution. Full CI is required before merging.

## Single foreground local service supervisor
Run `python backend/local_start.py both` from the repository root to start Market API (8000) and Builder (8001) in one terminal. Stop existing manually started servers first. Builder defaults to market-only; `--full-builder --from YYYY-MM-DD` is an explicit opt-in. The supervisor owns only its launched child processes, stops both when either exits or the supervisor receives Ctrl+C/SIGTERM, and escalates from terminate to kill for a child that does not exit within five seconds. It never kills processes by port or auto-restarts a failing service. No daemon, remote exposure, credential changes, database migration or live execution is added. Four new mocked supervisor tests cover paired startup, peer failure, partial startup and timeout cleanup; actual Android process lifecycle remains to be verified. Full CI required before merge.

## Local HTTPS private desk launcher
After explicitly provisioning the PostgreSQL development runtime and owner, run `python backend/private_desk_start.py --cert /private/path/cert.pem --key /private/path/key.pem` from the repository root. Supply your own trusted TLS certificate with IP SAN 127.0.0.1 and a private, owner-only key file (0600); do not disable browser certificate checks. The launcher fixes the bind address to 127.0.0.1, defaults to HTTPS port 8443 and PostgreSQL port 5433, overrides the exact origin, disables forwarded-header trust and access logging, and runs only `pg_identity_api:app_factory`. Optional `--runtime-dir`, `--pg-port` and `--port` select a provisioned runtime; port conflicts with 8000/8001 or PostgreSQL are rejected. No database provisioning, default credentials, certificate generation, public exposure or legacy Builder authentication is performed. Open `https://127.0.0.1:8443` in a trusted browser. New mocked launcher tests cover the fixed origin, TLS arguments, unsafe ports, missing paths and key permissions/symlink refusal. Real TLS login integration is covered by the existing disposable PostgreSQL CI browser probe; this launcher itself requires CI and device validation. The Android HTTP Builder screen remains a separate unauthenticated local workspace; do not treat the Private Desk login as securing it.

## Pre-migration SQLite snapshots
Stop legacy services before making a coordinated backup of all databases. Create a private backup parent outside the repository (for example `mkdir -m 700 ~/greenbull-backups` if absent). For each existing database, use `python backend/sqlite_snapshot.py create --source /private/path/gb_app.db --destination ~/greenbull-backups/app-before-migration` and then `python backend/sqlite_snapshot.py verify --destination ~/greenbull-backups/app-before-migration`. Repeat with distinct new destination folders for gb_paper.db, gb.db and gb_opt.db as appropriate. SQLite online backup includes committed WAL data; stopping writers is necessary for cross-database consistency. The tool reserves a new 0700 directory, opens the source read-only, creates a 0600 snapshot, checks integrity and publishes a SHA-256/size manifest only after successful checks. Existing destinations are refused; incomplete backups have no valid manifest. Verification is integrity checking, not cryptographic authentication or a restore rehearsal. Backups are not encrypted and may contain private information: keep them on trusted private storage, never GitHub or Android shared storage. Vault keys and external credentials are not backed up by this command; retain them separately according to the vault recovery procedure. No restore, schema change, import or live orders are executed. Five regression cases cover WAL, no overwrite, tampering, unsafe paths and corrupt inputs. Full CI and actual device backup remain required.

## SQLite restore rehearsal
After creating a verified private snapshot, run `python backend/sqlite_snapshot.py rehearse --destination ~/greenbull-backups/app-before-migration --scratch-parent ~/greenbull-backups` (scratch parent must already exist with mode 0700 outside the repository and outside the snapshot). The command verifies the original manifest, copies into a new disposable private directory, checks byte hash, SQLite integrity and writable transaction with a temporary table, rolls back, confirms the backup is unchanged and removes the scratch directory. It does not restore to a live path, resume trading, migrate to PostgreSQL or validate application-level semantics. Ensure sufficient free disk space for a full copy. Like the original backup, the rehearsal copy is not encrypted; use trusted private storage. Abrupt OS termination can leave a private scratch directory. Regression tests check successful cleanup, backup/source preservation and refusal of corrupt or unsafe inputs; actual device rehearsal remains necessary.

## Coordinated archive migration preflight
After creating separate verified private snapshots of gb_app.db and gb_paper.db, run `python backend/migration_preflight.py --app-backup ~/greenbull-backups/app-before-migration --paper-backup ~/greenbull-backups/paper-before-migration --legacy-user <legacy-id> --source-id <stable-uuid> --target-username <existing-target>` (replace placeholders locally). The tool combines the existing portfolio/watchlist, app history and paper history read-only planners for one explicit user mapping, checks each snapshot before and after planning, and reports counts, individual confirmation hashes and reconciliation status, without printing record payloads or connecting to PostgreSQL. The output can still include private usernames and financial reconciliation information; keep it private. Use the same source UUID and snapshots when later applying each existing import explicitly. The existing per-category record/byte limits still apply; no archive truncation, live session restart or writes occur. This is not operational data cutover, target account validation, credential migration, intraday/options candle migration or proof of a cross-database atomic snapshot. Stop all legacy writers before taking coordinated backups. Tests use synthetic rows and production schema fragments. Actual backup, target provisioning, owner mapping, import and reconciliation must be performed locally before cutover.

## Android HTTPS desk entry and strict identity JSON
The market screen includes a separate Secure Private Desk button that invokes the Android browser for the fixed URL `https://127.0.0.1:8443/`. It does not transfer credentials, cookies or a caller-supplied URL to the legacy Builder, and does not disable certificate validation. The existing `private_desk_start.py` launcher must be running with a certificate trusted by the browser, provisioned PostgreSQL and an explicitly bootstrapped account. Do not bypass certificate warnings; port 8443 is fixed for the Android shortcut. This is a browser entry point, not native login or authentication of the local HTTP Builder. Identity API requests reject duplicate JSON keys, nonstandard NaN/Infinity literals and excessive nesting with a generic 400 response. Two widget tests cover the separate launch and error, and one API regression test covers ambiguous JSON. Real Android browser and TLS validation remain to be tested; no credentials, migration or live order changes are made.

## Paper order lifecycle and quote provenance
Manual simulated orders now return a truthful cancellation result: only an owned OPEN order is cancelled, an already CANCELLED order is an idempotent success, and missing/foreign or FILLED/REJECTED orders fail. The UI reports cancel failures rather than silently ignoring them. Filled orders record the actual fill quote's demo flag, and a trade closed with a demo quote is marked demo even if its opening quote was non-demo. Existing historical flags are not rewritten. Added synthetic unit tests for cancel/owner scope, demo-close and pending-fill/stop-loss; actual local HTTP regression exercises place/cancel/retry/fill/close/reconciliation and POST-only guard with fixture prices. No broker calls, no live order routing or change to the localhost trust boundary. Daily bars are still an approximation, not live or intraday execution. Full CI and physical device tests remain required.

Paper HTTP test correction: use an explicitly isolated synthetic symbol in the test universe, restoring the original universe afterward. The initial integration run rejected RELIANCE because the fixture catalog contains TEST symbols; production symbol validation is unchanged.

## Manual paper risk guard
A new additive SQLite mp_risk table persists a per-legacy-user emergency pause and optional positive daily realized loss threshold in rupees. Defaults remain unpaused and no numeric limit; no arbitrary capital/risk setting is imposed. Configure explicitly from the manual paper terminal. Emergency pause cancels all owned OPEN tickets in the same transaction, refuses new tickets and pending fills, but permits manual Close and existing stop/target exits. The limit uses net realized closed trades on the server-local calendar day (not mark-to-market or exchange-session P&L); unknown fee basis for today's trades blocks new tickets when configured. Loss limit cancellation is evaluated when the next status/tick occurs; no background watcher. A blocked fill is rejected atomically. Explicit resume does not override a still-breached loss limit; manual close may change net realized P&L. Reset is refused while risk controls are configured, to avoid silently clearing the loss history. Risk configuration is scoped to the legacy user; the local HTTP workspace is not an authenticated multi-user deployment. These controls apply only to manual simulated tickets, not the strategy replay engine or any broker; no automatic flatten, real-time valuation, daily-loss guarantee or live kill switch. Three new synthetic regression cases cover persisted pause/exit/isolation, realized loss and next day, invalid config/unknown basis. Generated builder and both documentation files updated; CI required before merge.

The loss-limit dialog rejects nonfinite or nonpositive numeric input locally; only an explicitly blank input disables the limit.

## Kotak Neo first read-only broker probe
Kotak is the initial broker for real-account read testing. Run `python backend/kotak_readonly.py --confirm-read-only` locally after installing backend dependencies. It prompts without echo for the Neo Trade API token, registered mobile, UCC, MPIN and current authenticator TOTP. Never send these in chat, GitHub or command-line arguments. The official REST authentication flow is followed by holdings, positions, order book, trade book and consolidated limits requests; the returned HTTPS host is restricted to Kotak Securities subdomains and redirects are refused. Only the two authentication POSTs and read-only limits POST are used; there is no order placement/modification/cancellation. No credentials or session tokens are saved. Default output is redacted counts and status; `--show-private-data` shows normalized financial rows only on a private terminal. A broker error (including no-data error) is not treated as an empty book. Partial reports are marked incomplete. This is an explicit CLI probe, not yet a connected Android portfolio, persistent session, independently verified account identity, atomic broker snapshot or reconciled ledger. Static-IP requirements may apply. Actual login and response compatibility require local testing. Six mocked regression tests cover login, host restrictions, report shape, rate limit and redaction. Existing provider settings and historical market data remain intact.
Official references: https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/authentication.md and https://github.com/Kotak-Neo/Kotak-Neo/tree/main/docs/portfolio-and-funds-apis and https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/order-report-apis.md .

## Kotak login input diagnostics
The read-only CLI now normalizes Indian 10-digit or 91-prefixed mobile numbers to +91, trims incidental outer clipboard whitespace, and reports only the invalid field name (`invalid_api_token_format`, `invalid_mobile_format`, `invalid_ucc_format`, `invalid_mpin_format`, `invalid_totp_format`) before any network request. UCC remains alphanumeric; MPIN and authenticator TOTP remain six ASCII digits, including leading zeroes. No credential values are printed or persisted. Two regression cases cover normalization, redacted field errors and absence of network requests on invalid input. Actual Kotak authentication and portfolio fetch remain unverified.

## Kotak empty book compatibility and redacted diagnostics
After the first real read-only probe returned six holdings and three limit fields, the remaining books reported generic unavailable status. Kotak's official Python smoke test and response documentation define code 5203 as a valid no-data response for orders, trades and positions (https://github.com/Kotak-Neo/kotak-neo-python/blob/main/tests/e2e/smoke_test.py and https://github.com/Kotak-Neo/kotak-neo-python/blob/main/docs/functions/README.md). Accept only the documented Not_Ok/5203 combination without conflicting rows or errors, record explicit no_data and zero count; never convert other failures or holdings/funds failures to empty success. Recognize documented lowercase ok success and invalid session code 1003, stop on session denial. Report safe integer broker codes on failures without raw messages, account IDs, credentials or payloads. Three regression tests cover empty books, conflicting responses, session errors, redaction and lowercase status. The actual user's three failed book codes are not yet known; repeat the read-only probe after CI. No trading or database changes.

## Private Kotak portfolio snapshot report
The verified read-only Kotak CLI can now optionally save normalized holdings, funds, positions, orders and trades as a standalone offline HTML report. Create a private directory outside the repository (`mkdir -m 700 ~/greenbull-reports` if absent), then use `python backend/kotak_readonly.py --confirm-read-only --private-html ~/greenbull-reports/kotak-first.html`. Use a new filename for each fetch. The report is owner-only 0600, existing destinations and symlinks are refused, and the repository is excluded. The default terminal output remains redacted. The report contains private financial data, is not encrypted, must not be shared or copied into public/shared Android storage, and may not be directly accessible from an Android browser due to sandboxing. It uses escaped static HTML, no scripts or external assets, and labels partial failures separately from empty books. Reported holding market values are summed, not repriced. This is a local snapshot report, not the integrated authenticated dashboard, a persistent Kotak session, an independently verified account, a ledger reconciliation or live market data. No credentials are written and no manual holding is overwritten. Three tests cover escaping, incomplete reports, private output and no overwrite. CI and device report viewing remain required.

## Authenticated Kotak portfolio fetch in Private Desk
In the separate HTTPS Private Desk, the owner assigns a Kotak account using its UCC and that assigned user stores their Trade API token through the existing encrypted broker vault. The Kotak fetch form appears for configured Kotak accounts. The user explicitly provides registered mobile, MPIN and current authenticator TOTP for a one-shot read-only fetch. The UCC and API token come only from the session owner's RLS-scoped assignment and encrypted credential; no caller-selected UCC, passwords or session tokens are returned. MPIN/TOTP are not persisted, and the browser clears their fields immediately. Network I/O occurs outside database transactions; the server rechecks the current identity session, assignment and encrypted credential before returning results. A process-local nonblocking lock prevents concurrent fetches; there is no automatic refresh/retry or persistent broker session. Results display all report categories, timestamp, partial errors, and explicit truncation above 200 rows per book. Existing manual holdings remain unchanged. Account identity is not independently verified, results are not atomic or live, and order routing remains disabled. Trusted TLS and actual PostgreSQL/vault/account provisioning are prerequisites. CI uses actual disposable PostgreSQL and synthetic mocked broker transport to test owner isolation, invalid inputs, bounded output and changed credentials; actual device login and portfolio display are not yet verified. This does not authenticate the legacy local Builder or add live trading.

## Optional short Kotak read-only refresh session
The authenticated Private Desk can opt in to a process-local broker session for at most 15 minutes, scoped to the exact Green Bull session digest, owner, assigned account and encrypted credential fingerprint. No MPIN/TOTP or broker session is persisted to disk or returned to the browser. Up to 16 sessions per process; expiration is checked on access and expired entries pruned on subsequent cache operations (not a timed memory erasure guarantee). Thirty-second minimum refresh interval per cached session; a global nonblocking broker fetch lock prevents overlapping calls in this process. Manual refresh and optional 60-second visible-page polling are provided. No automatic broker reauthentication. Session denial, rate limit and listed transport failures drop reuse; partial results stop browser automatic polling. Account/credential/session validity is rechecked after each external fetch. Logout, token replacement/removal, owner deactivation, explicit disconnect and disposal remove applicable local cache entries; stopping UI polling alone does not revoke the broker's own server-side session. New server process requires fresh login; no multi-worker/shared cache. This is a read-only development feature, not a live feed or order execution session. No original holdings or migration changes. Tests cover cache isolation, cooldown, expiry, bounded capacity and real PG HTTP refresh with mocked broker calls. CI and actual Kotak refresh on device remain required.

## Kotak index REST snapshot in authenticated Private Desk
Each successful-enough interactive Kotak portfolio fetch (including optional session refresh) also requests fixed Nifty 50, Nifty Bank and Sensex index quotes using the assigned user's decrypted API token and broker-issued HTTPS base. Uses only the documented read-only GET endpoint, no arbitrary client URL or instrument, no redirects. Strict expected exchange/token identity, positive finite prices, duplicate rejection, partial coverage and separate quote errors. Official Unix-second `lstup_time` is required for freshness classification; older than 60 seconds is stale at fetch, missing/malformed/future timestamps are unknown. The 60-second recency threshold is a development display rule, not a trading guarantee. Quotes are explicitly snapshots, not live streaming or execution-eligible prices. No fabricated data, no mutation of stored history or manual holdings. Skip quotes after account report transport/auth/rate failures; quote auth/rate failures disable session reuse; incomplete quote/report stops automatic polling on refresh. No extra quote-specific polling loop. Four unit tests cover freshness, missing/duplicate/invalid quote rows, fixed endpoint and redaction. See https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/market-data-apis/quotes.md . Real quote response and device UI still need testing; websocket feed, cash/derivative scrip-master mapping and full chart integration are not implemented by this patch. No order routes added.

## Kotak instrument master read-only validation
Added `backend/kotak_instruments.py` for NSE/BSE cash and F&O exact broker trading-symbol to segment/token mapping. Run `python backend/kotak_instruments.py --confirm-read-only --segment nse_cm --symbol RELIANCE-EQ` (example exact symbol), or supply `--csv` for offline validation. The broker's documented file-path endpoint receives the API token; CSV retrieval uses a separate cookie-free session, a fixed Kotak file host/path and no redirects or credential headers. Strict bounded CSV parser, segment checks, duplicate token and ambiguous symbol denial, raw lot/expiry retention and SHA-256 summary. Dated links more than seven days old or future dated fail; same-day flag is explicit and no mapping is execution-eligible. Limits: one segment per call, 64 MiB and 500,000 rows, memory-only; no persistent catalog or automatic merge into existing market history. Local offline CSV provenance is unverified. Official contract: https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/market-data-apis/instruments.md . Four synthetic unit tests; actual broker master/Termux compatibility pending. WebSocket SDK integration remains separate; no streaming or order execution enabled by this module.

Instrument-master test fixture correction: use a MagicMock for the HTTP response context manager. The first integrated run failed on the fixture's missing `__enter__`; production parsing is unchanged.
