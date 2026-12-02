# Green Bull Algo Builder

- `backend/` — FastAPI + SQLite (ডেটা নামানো, পরে ব্যাকটেস্ট)
- `flutter_app/` — Flutter অ্যাপ (পরে)

ডেটা (`gb.db`) এবং Upstox টোকেন GitHub-এ যায় না। সেগুলো `~/greenbull-data/` ফোল্ডারে থাকে।

## Termux-এ চালানো (প্রথমবার)

```
pkg install -y python git
git clone https://github.com/BulletTeam/green-bull-algo-builder
cd green-bull-algo-builder/backend
pip install -r requirements.txt   # starlette + uvicorn + requests (Rust লাগে না)
mkdir -p ~/greenbull-data
cp ~/storage/downloads/Algo/upstox_token.txt ~/greenbull-data/
python downloader.py
```

সার্ভার চালু করতে:

```
uvicorn app:app --host 127.0.0.1 --port 8000
```

ব্রাউজারে `http://127.0.0.1:8000/status` খুললে ডেটার অবস্থা দেখাবে।

রোজ আপডেট: `python downloader.py` (শুধু নতুন দিনগুলো যোগ হয়)।

*এটি শিক্ষামূলক তথ্য, আর্থিক পরামর্শ নয়।*

## বিল্ডার (ব্যাকটেস্ট UI)

`builder/algo_builder.py` — ব্রাউজারে চলা ব্যাকটেস্টার। ডেটা `~/greenbull-data/` থেকে সরাসরি পড়ে (gb.db স্পট + gb_opt.db অপশন)।

```
pip install numpy pandas
cd builder
python algo_builder.py --db ~/greenbull-data --inst N50
```

ব্রাউজারে `http://127.0.0.1:8000` খুলুন। Data ট্যাবে ইনডেক্স (BN/N50/FIN/SEN) ও তারিখ বেছে "লোড করুন" চাপলে ডেটাসেট বদলায়।
তারিখ না দিলে সব ডেটা লোড হয় (বেশি সময় ও মেমোরি লাগে; দরকারে `--from 2026-01-01` বা Data ট্যাবে তারিখ সীমা দিন)।

সোর্স `builder/src_py/` ও `builder/ui/`-তে; `cd builder && python make.py` দিলে `algo_builder.py` আবার তৈরি হয়। ফাইল-মানচিত্র: `builder/ARCHITECTURE.md`।

### ডেটা আপডেট ও ফিউচার ভলিউম

- Data ট্যাবের **"🔄 ডেটা আপডেট"** বোতাম: স্পট → ফিউচার ভলিউম → অপশন, পালা করে নামায় (যা নেমেছে তা বাদ যায়)।
- নিজে চালাতে (backend ফোল্ডার থেকে): `python downloader.py`, `python futures.py`, `python options.py`।
- স্পট ইনডেক্সে ভলিউম থাকে না। `futures.py` নিকটতম মাসিক ফিউচারের ১-মিনিট ভলিউম `gb.db`-র `fvol` টেবিলে রাখে, বিল্ডার লোডের সময় সেটা ভলিউম হিসেবে বসায়। হেডারে "ভলিউম ✓ N দিন" দেখায়।
- Optimize ট্যাবে **"সব ইনডেক্সে চালান"**: একই স্ট্র্যাটেজি BN/N50/FIN/SEN-এ পালা করে চালিয়ে ফল পাশাপাশি দেখায়।

### 🧠 AI Advisor (সাজেশন ইঞ্জিন)

বিল্ডারের **AI** ট্যাব: বর্তমান স্ট্র্যাটেজির SL, টার্গেট, ট্রেইলিং, ব্রেকইভেন, T1/T2, স্ট্রাইক, টাইম-স্টপ, এন্ট্রি-সময়, দিনে ট্রেড-সংখ্যার প্রতিটি মান **আসল ব্যাকটেস্ট ইঞ্জিনে** চালিয়ে মাপে।
- বাছাই শুধু TRAIN অংশে (পাশের মানের সাথে মসৃণ করে, যাতে একক ভাগ্যবান মান না জেতে); TEST অংশ আলাদা রেখে যাচাই; প্রতিটি পরিবর্তনের পাশে TEST ✓/✗।
- বুটস্ট্র্যাপে গড়-নেটের আস্থা-সীমা, সম্ভাব্য সর্বোচ্চ DD ও প্রয়োজনীয় মূলধন।
- Results ট্যাবের MAE/MFE এখন পথ-সচেতন (SL/টার্গেটে বেরোনোর পর দাম ধরা হয় না); আনুমানিক what-if সরানো হয়েছে।

*এটি শিক্ষামূলক তথ্য, আর্থিক পরামর্শ নয়।*

**অনুরোধ বাক্স:** AI ট্যাবে লিখুন, যেমন "ড্রডাউন ৩০% কমাও", "লাভ বাড়াও", "win rate বাড়াও, SL ২৫% এর বেশি না", "ট্রেইল চাই না", "স্ট্রাইক বদলিও না", "ITM চাই না", "ড্রডাউন ১০% এর মধ্যে রাখো"। বাংলা/English কীওয়ার্ড-নিয়মে বোঝা হয় (LLM নয়); লক্ষ্য অনুযায়ী স্কোর বদলে আসল ব্যাকটেস্ট আবার চলে। অনুরোধ জমা হয়; কী বোঝা গেল/গেল না তা দেখায়।

### 📄 Paper Trading (Paper ট্যাব)

- **রিপ্লে মোড:** পুরনো দিনগুলো লাইভের মতো টিক-টিক করে চালায় (ফিড ছাড়াই)। শেষে "ব্যাকটেস্টের সাথে মিলিয়ে দেখুন" বোতামে হুবহু মিল যাচাই।
- **লাইভ মোড:** Upstox থেকে আজকের ১-মিনিট স্পট + ATM-এর আশপাশের অপশন টেনে প্রতি মিনিটে হিসাব; আসল অর্ডার যায় না। আগে "🔌 লাইভ কানেকশন টেস্ট" চালান (টোকেন `~/greenbull-data/upstox_token.txt`)।
- ইঞ্জিন আলাদা নয়: ব্যাকটেস্টের কোডই আজকের দিনের জন্য "এখন পর্যন্ত জানা ডেটা" (সম্পূর্ণ চার্ট বার + চলতি মিনিটের শুধু open) দিয়ে চলে। সেশন `~/greenbull-data/paper/`-এ সেভ হয়।
- মাল্টি-ব্রোকার: ফিড কাঠামো তৈরি (`LIVE_FEEDS`), এখন শুধু Upstox।

### AI Advisor v2 (গভীর বিশ্লেষণ)
Rule Ablation (কোন এন্ট্রি-শর্ত কাজ করছে), Filter Mining (আসল ইঞ্জিনে যাচাই), স্মার্ট সার্চ (random + hill-climb) ও রোলিং Walk-Forward। AI ট্যাবে "🔬 গভীর বিশ্লেষণ (v2)"। সাথে: হোল্ড-টাইম সংশোধন, লং-SL ফ্লোর ০.০৫।

### উন্নত অ্যানালিটিক্স (Results ট্যাব)
Sharpe/Sortino/Calmar/SQN, E-ratio, আন্ডারওয়াটার দিন, বিনিয়োগ-ROI, ADX/ATR/RSI রেজিম ব্রেকডাউন, MAE-MFE স্ক্যাটার, সময়×বার ও মাসিক হিটম্যাপ, এবং স্লিপেজ/খরচ স্ট্রেস টেস্ট।

### 🧩 Option Selling Lab (নতুন ট্যাব "Selling")
Black-Scholes IV/Greeks, ৯টি টেমপ্লেট (Short Straddle/Strangle, Iron Condor/Butterfly, Bull Put/Bear Call, Ratio, Jade Lizard, Calendar), লেগ-SL, Basket SL/TP/Lock/Trail, Move-SL-to-Cost, Re-entry, Auto-Adjust, Auto-Hedge, IVP ফিল্টার, আনুমানিক মার্জিন/ROM, ইন্টারেক্টিভ Payoff (Expiry + T+0, ±1SD/2SD, স্লাইডার, Net Greeks)। এখনকার সংস্করণ ইন্ট্রাডে।

### Phase 1/3 বাকি অংশ
ডাইনামিক সাইজিং (ফিক্সড/কম্পাউন্ড/%-ঝুঁকি), Equity+Underwater+Spot চার্ট, টপ-৫ DD, E-ratio টাইম-ডিকে, গ্যাপ-রেজিম; SMC সোর্স (Swing, BOS/CHoCH, FVG, Inside Bar, NR7, RVOL — রিপেইন্ট-মুক্ত); Optimize-এ 2D Heatmap ও 1D স্টেবিলিটি কার্ভ; AI v2-তে ইন্ডিকেটর/থ্রেশহোল্ড সার্চ (প্ল্যাটো-যাচাই), Base-vs-Suggested ইকুইটি, Monte Carlo ফ্যান, Ablation বার; ঐচ্ছিক LLM কো-পাইলট (`~/greenbull-data/llm_key.txt` বা UI-তে Key)।

### ব্লুপ্রিন্টের বাকি অংশ (এই আপডেটে)
- **Kill-Switch**: দৈনিক সর্বোচ্চ লস ছুঁলে বা লাইভ ফিড টানা N বার ব্যর্থ হলে খোলা ট্রেড বন্ধ করে সেশন থামে (Paper ট্যাব)।
- **Telegram অ্যালার্ট** (ঐচ্ছিক): লাইভ পেপারে ENTRY/EXIT/PARTIAL/KILL বার্তা; টোকেন সেশন-ফাইলে সেভ হয় না।
- **লাইভ চার্ট**: আজকের স্পট + এন্ট্রি/এক্সিট মার্কার, লাইভ MTM ইকুইটি কার্ভ।
- **পোর্টফোলিও ব্যাকটেস্ট + কোরিলেশন ম্যাট্রিক্স** (Library ট্যাব): সেভ করা স্ট্র্যাটেজি ও Selling বাস্কেট একসাথে।
- **মডুলার কোড**: `builder/src_py/*.py` (২৮টি ছোট মডিউল) ও `builder/ui/js/*.js` (১৮টি) → `cd builder && python make.py`। কোনো ফাইল ~৯০০ লাইনের বেশি নয়।

### Advisor v3 (জিরো-লিকেজ)
সব বাছাই কেবল TRAIN-এ (TEST শুধু রিপোর্টে; টেস্টে প্রমাণিত)। BUY/SELL-সচেতন সার্চ-গ্রিড, এন্ট্রি+এক্সিট রুল অ্যাব্লেশন, বৈচিত্র্যময় ফিল্টার মাইনিং, থ্রেশহোল্ড/ইন্ডিকেটর সার্চ, Quant Doctor ডায়াগনসিস, Perturbation Acid Test, ৩ প্রোফাইল (Safe/Balanced/Aggressive), ০–১০০ Health Scorecard। সাথে: সেল-লেগে TP ≤ ৯৫% ক্ল্যাম্প, MAE/MFE স্ক্যাটারে SL/TP রেখা, AI/Library/Data ট্যাবে Run-বার লুকানো।

## প্রোফাইল হাব ও ইউজার-ডেটা (নতুন)
- হেডারের অ্যাভাটারে ট্যাপ করলে **Profile Hub**: ইউজার ও ডিফল্ট, ব্রোকার হাব (Upstox টোকেন ফ্রেশনেস ব্যাজসহ), Telegram/WhatsApp অ্যালার্ট সেন্টার, AI Key, ব্যাকআপ/রিস্টোর।
- ডেটা থাকে আলাদা SQLite (WAL) ফাইলে: `$GB_DATA_DIR` → `<db>/app_data/gb_app.db` → `~/.greenbull_data/`। মার্কেট-ডেটা (`gb.db`, `gb_opt.db`) ছোঁয়া হয় না।
- ব্রোকার/অ্যালার্ট/LLM সিক্রেট এনক্রিপ্টেড (stdlib; PBKDF2 + HMAC)। কী: `GB_MASTER_KEY` বা `.master.key` (chmod 600)। **সীমা:** কী-ফাইল একই ফোনে থাকে, তাই এটা ফাইল-চুরির বিরুদ্ধে মাঝারি সুরক্ষা; ফোন-রুট করা আক্রমণকারীর বিরুদ্ধে নয়।
- প্রথমবার চালালে পুরনো `presets.json` ("পুরনো প্রিসেট" ফোল্ডার), `upstox_token.txt` ও `paper/*.json` নিজে থেকে ইমপোর্ট হয় (ফাইল মোছা হয় না)। Upstox টোকেন বদলালে `upstox_token.txt`-ও আপডেট হয়, তাই downloader.py/options.py আগের মতো চলে।
- পেপার/লাইভ সেশন এখন DB-তে; Kill-Switch ডিফল্ট ও অ্যালার্ট প্রোফাইল থেকে আসে।
- Vault এখন DB-তে (পুরনো ফাইল-ভল্ট আইডিসহ একবার ইমপোর্ট হয়, ফাইল থাকে)। Portfolio/Watchlist: প্রোফাইল হাবে।
- MongoDB: `GB_MONGO_URI=... python algo_builder.py ...` (pymongo লাগবে; না পেলে SQLite)। SQLite→Mongo কপি: `python algo_builder.py --db ~/greenbull-data --migrate-to-mongo "mongodb://..."`। *ফেক-কালেকশনে পরীক্ষিত; আসল সার্ভারে নয়।*

## লাইভ চার্ট
Paper ট্যাবে "📈 লাইভ চার্ট" কার্ড, বা AI ট্যাবের বক্সে `/chart BN 5`। TradingView Lightweight Charts v4.2.3 (CDN; না এলে নিজস্ব canvas)। সার্ভার-সাইড SSE: `/api/chart/stream?symbol=BN&tf=5&feed=auto|upstox|replay|db&ov=ema:20,st:10:3`। নতুন ব্রোকার ফিড: `register_chart_feed(name, factory)` (`97_livechart.py`)।

## নতুন থিম (Neon-Glass)
ডেস্কটপে বাঁ-সাইডবার, মোবাইলে মাঝখানে বুল-বাটনসহ বটম নেভ; উপরে মার্কেট টিকার (`/api/ticker` — Upstox টোকেন থাকলে লাইভ, নইলে ডেটাবেসের শেষ ক্লোজ; কেবল সেই সিম্বল যার ডেটা আছে); **Home** ট্যাবে শেষ রানের KPI, লাইভ চার্ট, Quick Actions, সাম্প্রতিক স্ট্র্যাটেজি। সব সংখ্যা আসল ডেটা থেকে — নকল/ডেমো মান নেই।

## GB-QAI v4 — Quant Analysis AI
সমস্ত পাতার জন্য একটি সহকারী: নিচের নেভের বুল-বোতাম (ডেস্কটপে সাইডবারের Screen AI) থেকে **Omni-AI** খোলে। প্রশ্নের সাথে সক্রিয় পাতা, সিম্বল, শেষ ব্যাকটেস্ট ও সেটিংস স্বয়ংক্রিয়ভাবে যায়।

- **ছয়টি লেন্স (একাধিক একসাথে চলে):** অ্যাপ-নির্দেশিকা, ইকুইটি কোয়ান্ট, F&O কোয়ান্ট, স্ট্র্যাটেজি আর্কিটেক্ট, পোর্টফোলিও ম্যানেজার, সাইকোলজি কোচ।
- **দ্বি-স্তর উত্তর:** (১) রায় + বাংলা সারাংশ + সম্পূর্ণ এক্সিকিউশন-প্ল্যান (Entry, SL, T1, T2, চূড়ান্ত টার্গেট, ব্রেকইভেন, ট্রেইল, হোল্ড-শর্ত, টাইম-স্টপ, প্রস্থান-ট্রিগার, ঝুঁকি-ভিত্তিক সাইজ); (২) ভাঁজযোগ্য **Quant X-Ray** (কাঁচা সংখ্যা)। উত্তরের নিচের বোতামে সংশ্লিষ্ট পাতায় যাওয়া, Case লোড বা সেটিং প্রয়োগ করা যায়।
- **Advisor v4 (AI ট্যাব):** নির্বাচন শুধু TRAIN-ডেটায়; TEST, ২× স্লিপেজ, Deflated Sharpe ও প্যারামিটার-পারটারবেশনে যাচাই করে **Promotion Gate** (VERIFIED / SANDBOX / REJECTED)। সাথে CVaR, skew, Quarter-Kelly ও ব্লক-বুটস্ট্র্যাপ Monte-Carlo।
- **ইনলাইন:** স্ক্যানারে সুইং/দীর্ঘমেয়াদি স্কোর, Stock/Fundamental-এ প্ল্যান-উইজেট, Portfolio-তে AI Portfolio Shield, Paper Trading-এ আচরণ-স্ট্রিপ (রিভেঞ্জ-ট্রেডিং, ডিসপোজিশন ইফেক্ট ইত্যাদি)।
- **নিরাপত্তা-নিয়ম:** বাজার-ডেটা DEMO হলে কোনো রায় বা প্ল্যান দেওয়া হয় না (Data Manager-এ লাইভ উৎস চালু করুন)। AI কখনও ব্রোকার-অর্ডার পাঠায় না। LLM Key ঐচ্ছিক; Key ছাড়াও সব বিশ্লেষণ চলে, Key থাকলে শুধু সারাংশের ভাষা মার্জিত হয় ও সংখ্যা সবসময় ইঞ্জিনের থাকে।
- **API:** `POST /api/ai/chat`, `/api/ai/analyze`, `/api/ai/psychology`, `/api/ai/manual`।

*এটি শিক্ষামূলক পরিমাণগত বিশ্লেষণ; বিনিয়োগ পরামর্শ বা রিটার্নের নিশ্চয়তা নয়। F&O প্রিমিয়াম মডেল-অনুমান, মার্জিন আনুমানিক।*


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

### Standalone Builder and market API update

The generated Builder now includes the account/session primitives and disconnected-client handling. The private HTTPS desk provides authenticated multi-user access. The standalone Builder still serves a local workspace. Preserve the original private `.master.key` or configured `GB_MASTER_KEY` alongside your backup. Startup rejects a missing key for an existing SQLite app database, an empty key, a symbolic link or unsafe file permissions. Concurrent first starts share the same generated key. Mongo migration output omits the connection URI.

The market API reads SQLite status in a worker thread. Run `python -m unittest discover -s builder/tests` and the backend suite after rebuilding with `python builder/make.py`.

AI memory and chat writes preserve ownership when two profiles use the same record ID. Same-owner updates continue to work.

### Android market status app

The Flutter client displays per-instrument bar counts from the local market service on port 8000 and can request a data update. Start the service on the same device. See [Android build and usage](flutter_app/README.md). The Android workflow analyzes and tests the client before packaging a debug APK.

The Android status screen checks that the widget is still mounted before displaying an asynchronous response or connection error.

The authenticated PostgreSQL desk accepts a limit-order preview for an assigned account at `POST /api/workspace/orders/preview`. Supply account_id, symbol, exchange, side (buy/sell), integer quantity and a decimal limit_price string. The response reports gross value before fees. It does not reserve funds or submit an order.

The market API requires a same-device connection for status and updates. Use 127.0.0.1 or localhost as the host. Browser requests must use the service's own origin. Failed update workers can be retried, and status reports provider error types without exposing raw provider messages.

The Android application ID is `app.greenbull.green_bull`.

Local paper sessions bind status, stop/reset and live-feed credentials to their starting profile. A missing profile token stops the feed. Replays and previously saved sessions remain available through the owning profile.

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

## Kotak native_batch index stream diagnostic
Added bounded read-only CLI `backend/kotak_index_stream.py` using official SFeed native_batch wire contract (https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/market-data-apis/websocket.md). Optional dependency: `python -m pip install 'websocket-client>=1.8,<2'`. Run `python backend/kotak_index_stream.py --confirm-read-only --seconds 30`. Uses interactive 2FA, the broker-issued feedUrl restricted to Kotak HTTPS/WSS hosts and known feed paths, no redirects, TLS verification, no credential logging/persistence. Subscribes to three index names after confirmed auth, uses server dividers, validates frame length/identity/price and reports opaque exchange timestamp separately from local receipt time. Does not certify freshness or execution eligibility. Bounded duration 5–120 seconds, at most two connection attempts with fresh auth frame/subscription on reconnection using the same broker SID; no automated OTP login. No ticks is inconclusive (e.g. market closed). Four synthetic tests cover frame decoding, invalid data, auth and subscription. No chart wiring, persistent feed service or cash/F&O streaming yet; actual broker protocol, dependency compatibility and reconnect require device verification. No live orders.

Instrument-master test fixture correction: use a MagicMock for the HTTP response context manager. The first integrated run failed on the fixture's missing `__enter__`; production parsing is unchanged.

## Kotak read-only order and position consistency diagnostics
Normalized reports retain optional broker order filled quantity, trade fill ID, segment/product/side and position day-buy/day-sell quantities. Compare order IDs and identity, candidate summed filled quantities from uniquely identified trade fills, terminal/unknown order status, and cash-segment intraday buy/sell quantities against position day quantities. Never use total net position as today's fill quantity. Duplicate/missing fill IDs, incomplete books, unknown order quantities and noncash positions surface explicit review reasons. Diagnostics are aggregate counts only, evaluated before dashboard truncation, shown in redacted CLI and authenticated Private Desk. No detected difference is not proof of reconciliation: snapshots are sequential, account identity not independently verified, broker multi-leg and derivative quantity scaling unverified, no local execution ledger, no trading authorization. The candidate fill sum requires real multi-fill response verification. No automatic position/order mutation or retry. Six synthetic tests and docs; official order and position contracts: https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/order-report-apis.md and https://github.com/Kotak-Neo/Kotak-Neo/blob/main/docs/portfolio-and-funds-apis/positions.md . Live orders remain disabled.

## Execution safety preview and sticky emergency latch (core_006)
Additive PostgreSQL migration `core_006` creates owner/account-scoped RLS safety settings. Users may explicitly set a positive per-order maximum quantity and gross INR value; no assumed risk budget or default allowance. Existing illustrative cash limit-order previews report policy blockers and always return execution_eligible=false independently of limits. An explicit emergency latch is idempotent, durable and cannot be cleared by runtime UPDATE (database trigger); runtime has no DELETE grant or unlock route. Saving limits never clears the latch. The Private Desk shows account settings and latch controls. This is infrastructure for future execution, not a broker kill switch, cancellation, liquidation, live loss/exposure limit or live order routing. Existing paper controls are separate. New core migration must be rehearsed and applied on the actual development PG after backup; no device data has been changed here. Three unit tests plus real PostgreSQL HTTP/RLS tests cover missing limits, exact boundaries, account isolation, sticky latch and hard-disabled execution. No live order endpoint added.

## Immutable non-executable order intent journal (core_007)
Additive core_007 creates RLS-scoped append-only order intent rows. Authenticated POST `/api/workspace/orders/intents` accepts caller-generated UUID request_id plus existing illustrative cash preview fields. Owner-scoped advisory lock and unique key ensure exact normalized retry returns the original record, changed payload under the same UUID is rejected. Journal stores safety-at-record, never execution permission; records are always `recorded_not_sent`, no broker call or retry. Runtime has SELECT/INSERT only, no UPDATE/DELETE. Bound to 1000 records per user (no automatic purging); GET returns latest 100 and a truncation flag. Private Desk displays journal read-only; recording currently API-only, not a trade button. This does not solve broker-side duplicate submission, timeout recovery or a live execution ledger. New migration needs backup/rehearsal before actual PG apply. Real PG HTTP/RLS tests cover duplicate handling, immutable rows, scope and disabled execution plus two unit tests. Both existing preview and journal stay non-executable. Groww integration remains separate.

## Groww read-only broker probe
Added `backend/groww_readonly.py` using documented Groww HTTPS GET APIs (https://groww.in/trade-api/docs/curl). Run `python backend/groww_readonly.py --confirm-read-only` with a locally generated active Groww access token and exact UCC. The user profile UCC must match before portfolio access. No token generation, second-factor storage or credential persistence. Fetches holdings, margin and active CASH/FNO positions plus today's order lists (up to 3 pages of 100 per segment) and first trade page (50) for at most 10 returned orders per segment; capped reports are explicitly incomplete. Disabled segments marked not applicable. Default output redacts all financial rows and IDs; `--show-private-data` is private-terminal only. Fixed host, no redirects, verified TLS, no proxies from environment, bounded response sizes, no order mutations. No complete cross-broker reconciliation or execution eligibility. Five synthetic unit tests. Actual subscription, access-token validity, response shape and account tests pending. Existing broker list/database/vault/dashboard unchanged in this initial standalone probe; Groww assignment and secure UI integration are separate next steps. Official portfolio, user, margin and orders docs under the cURL documentation describe these endpoints.

Order-intent migration correction: use an explicit JSONB boolean comparison with COALESCE, avoiding SQLAlchemy interpretation of a JSON colon as a bind parameter. The first real PostgreSQL CI failed at DDL; the non-executable constraint remains fail-closed. Both offline Python jobs passed before this correction.

## Groww encrypted broker assignment and Private Desk (core_008)
Additive core_008 expands the existing broker provider CHECK with Groww without removing prior providers or modifying existing accounts. Assign exact Groww UCC in Private Desk admin, then the assigned user stores a current access token in the existing encrypted per-owner/account/provider vault. `POST /api/workspace/groww/snapshot` accepts only an assigned account UUID. The server decrypts its own scoped token, invokes the GET-only Groww probe with the stored UCC, and rechecks the authenticated owner, assignment and encrypted envelope after the network call. No database transaction is held during broker I/O. Process-local nonblocking lock prevents overlapping Groww fetches. Results show normalized reports, explicit partial/inactive status and UI clipping beyond 200 rows; no token return. Private Desk clears the Groww result on account change, workspace reload and logout. Manual fetch only, no automatic token renewal, no execution or persistent portfolio cache. Real PG HTTP/RLS tests mock broker transport and check cross-account denial, mismatch, credential removal and truncation. Actual Groww response and device UI testing pending; backup and rehearse before core_008 migration. Legacy Builder broker configuration is unchanged; Groww market data and live trading remain separate.

## Groww public instrument master and REST index quotes
Added `backend/groww_instruments.py` with fixed credential-free CSV URL documented at https://groww.in/trade-api/docs/curl/instruments. Run `python backend/groww_instruments.py --confirm-read-only --exchange NSE --segment CASH --symbol RELIANCE`; optional `--csv` offline. Exact exchange/segment/symbol lookup, duplicate token/Groww-symbol rejection, bounded download/parser, raw expiry/lot/tick/permission metadata and SHA-256. Unsupported segments counted, no overwrite or persistent registry; master generation date not verified. Groww authenticated portfolio fetch now requests fixed NIFTY, BANKNIFTY and SENSEX CASH quotes via documented https://groww.in/trade-api/docs/curl/live-data. Millisecond last-trade timestamp validated, 60-second display recency threshold, unknown or stale explicit, partial errors separate from portfolio completeness, skip subsequent calls after fatal errors. All quotes remain non-streaming and non-execution-eligible; fixed request identities are not independently echoed by this API. Five synthetic tests. Actual master, index symbol availability and quotes on device pending; streaming, chart routing, cash/F&O persistent mapping and automatic refresh separate. No live orders or changes to other brokers.

## Groww alternative authentication flows
`python backend/groww_readonly.py --confirm-read-only --auth approval` uses the official API-key plus secret checksum exchange (SHA256(secret + current epoch seconds)); complete any required daily approval on Groww's site first. `--auth totp` accepts the Groww TOTP token/API key and current six-digit code from the user's authenticator; it does not collect the QR seed or automate approval. Both obtain an access token only through the fixed official HTTPS token endpoint, then run the existing exact-UCC read-only probe. Default `access-token` mode unchanged. Neither generated token, secret, code nor checksum is printed or stored. All credentials remain local transient process memory, no automatic refresh or persistent vault changes in this patch. Broker approval and token lifetime remain subject to actual Groww policy; SDK and REST docs differ on TOTP approval wording, so do not assume an unlimited session. Official source https://groww.in/trade-api/docs/curl . Four synthetic unit tests. Direct access-token flow was observed working in the user's redacted real report; alternative exchanges need their own real test. No order submission. Auto-refresh/expiry detection remains separate.

Groww approval exchange diagnostics: the real API-key/secret attempt returned a generic broker_http_failure; its cause is not yet established. Exchange-only transport now reports numeric HTTP status and only the documented allowlisted GA error codes, never raw body/message/credentials, with 64 KiB response cap, no redirects and bounded timeout. CLI errors identify input, token_exchange or account_probe stage. Existing official checksum and direct-token path unchanged. Daily approval and device clock should be checked before retry; no automatic approval or retries. Two additional unit tests. Real approval success remains unverified.

Groww TOTP seed mode: the user's dashboard identifies the key as TOTP and supplies key + secret, not a six-digit code. `python backend/groww_readonly.py --confirm-read-only --auth totp-secret` accepts the key and Base32 TOTP secret locally and computes the current RFC 6238 SHA1 six-digit code at a 30-second interval, matching the official SDK pyotp defaults (https://groww.in/trade-api/docs/python-sdk). No added dependency, raw seed is never transmitted or persisted; only the generated code is sent to the official exchange endpoint. Manual `totp`, `approval` and `access-token` modes remain unchanged. Device clock must be accurate. Three tests cover RFC vectors, secret non-transmission and invalid seeds. The direct token read-only probe already succeeded on the user's device; TOTP seed flow requires real verification. No automatic renewal, no stored seed, no live orders.

Groww TOTP exchange response compatibility: real redacted device response contained a token and expiry but no boolean true isActive. The REST documentation specifies that field for approval exchange, not the TOTP response. TOTP only may now pass a candidate token with present bounded expiry metadata and absent/null isActive (or exact string true); explicit false, unexpected flag values, contradictory failure responses, and missing/invalid token are denied. Approval still requires boolean true. Expiry metadata is not interpreted as proof of validity. The CLI immediately performs the existing authenticated user-detail UCC match before any portfolio fetch; candidate token is not stored, printed, or accepted for execution. Four regression tests cover the observed shape, explicit denial, strict approval and CLI account mismatch. Actual TOTP account authentication still requires a device retest. No live orders.

### Server-owned paper execution lifecycle
App login/logout, browser polling and strategy execution must be independent. Legacy paper strategy replay/live-feed simulation already uses a server thread with captured owner, but is single-process and single active strategy, not a durable multi-user live execution engine. Manual paper monitoring previously rode on the alert thread and called pm_tick without a transaction, risking uncommitted fills and races with HTTP requests. The dedicated paper worker now starts with the Builder HTTP service, scans only stored owners with open paper orders/positions every 120 seconds, evaluates each owner in a separate BEGIN IMMEDIATE/commit or rollback under the existing paper lock, and continues even when alerts fail or no browser is open. Explicit shutdown stops the worker; status exposes worker presence and last cycle. Existing daily-bar simulation and risk rules are unchanged; no real orders. Stored pending orders/positions are scanned again on restart, but automatic restoration of in-flight algo strategies, durable multi-worker leases, live reconciliation and secure PostgreSQL/native app integration remain future work. Legacy Builder is loopback-only and not a secure remote multi-user service. Tests cover no-client fills persisted across reopen, per-owner rollback isolation and worker lifecycle. Server/Termux must remain running; Android may kill the process. No live trading activation.

### Private HTTPS login for the standalone Builder

Use one Builder process and one private workspace per owner. This mode uses the existing desk password hashing, session expiry, login throttling and revocation. The operator can manage all local profiles inside their workspace. For mutually untrusted operators, run each workspace under a separate OS account or container with private volumes. Give each owner a distinct DNS label and port. A trusted certificate covering the owner's hostname is required in the browser.

For example, provision the workspace for owner `alice` with the following commands from the repository root. Put a consistent owner-authorized market database copy at `$workspace/market/gb.db` before launching. Keep an existing workspace's original encryption key with its app data. The private launcher never imports a different owner's files automatically.

```sh
workspace="$HOME/greenbull-alice"
install -d -m 700 "$workspace" "$workspace/market"
python backend/desk_auth.py bootstrap-owner --db "$workspace/auth/identity.db" --username alice
python backend/private_builder.py --workspace "$workspace" --market-only \
  --cert /private/tls/alice.localhost.crt --key /private/tls/alice.localhost.key --port 8443
```

Open `https://alice.localhost:8443/` on the same device. The account link provides logout. Logout revokes the browser session while the server-owned paper worker continues. Stopping the server stops its worker. The Android WebView's existing HTTP workspace and the PostgreSQL private desk have separate entry points.
