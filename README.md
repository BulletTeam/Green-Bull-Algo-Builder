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
