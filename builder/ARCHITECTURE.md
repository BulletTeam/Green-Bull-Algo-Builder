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
| 90/92/93_advisor* | Advisor v1–v3 |
| 94_charts, 95_presets, 96_server, 96_vault | চার্ট-ডেটা; প্রিসেট; HTTP-হেল্পার; ফাইল-ভল্ট (পুরনো) |
| 97_livechart | লাইভ-চার্ট ফিড-অ্যাডাপ্টার + SSE + টিকার |
| 97a–97d_store_* | AppStore: কোর/SecretBox · SQLite · MongoDB · অ্যালার্ট+প্রোফাইল API |
| 98a_paper_core … 98c_paper_run | পেপার/লাইভ সেশন, Upstox ফিড |
| 98d_jobs_server, 98e_main | জব-রানার ও HTTP হ্যান্ডলার; `main()` + HTML স্লট |

## UI — `ui/`
`index.html` (শেল) · `css/10_base, 90_theme` · `js/`: 00_core (হেল্পার) · 10_build · 20_jobs · 30_results · 32_analytics · 34_tradechart · 40_tune · 45_library · 47_data · 48_tune_viz · 50_sell_lab · 60_ai · 70_paper · 75_tabs · 80_livechart · 85_home · 88_profile · 99_init

## নতুন স্ক্রিন যোগ করতে
১) `ui/js/NN_নাম.js` (renderXxx) ২) `75_tabs.js`-এ ট্যাব-নাম ৩) দরকারে `src_py/` নতুন মডিউল ও `98d`-এ রুট ৪) `python make.py`।

## মার্কেট স্ক্রিন (Scanner / Charts / Intel / Fundamental / Portfolio / Screen AI)
- `84a_mdata_core.py` — ইউনিভার্স, অ্যাডাপ্টার (Yahoo, DEMO), ক্যাশ + সার্কিট-ব্রেকার। নতুন উৎস: `register_mdata(name, obj)`।
- `84b_scanner.py` — ইন্ডিকেটর, স্ক্যান, সিগন্যাল, নিয়ম-ভিত্তিক ডায়াগনসিস (bn/en/hi)।
- `84c_mkt_api.py` — `/api/mkt/*` ডিসপ্যাচ (scan, chart, global, news, fund, portfolio, ai, source, universe)।
- UI: `52_mkt_common.js` (সাধারণ উপাদান), `54_scanner`, `56_mchart`, `58_intel`, `60_fund`, `62_portana`, `64_screenai`; CSS `92_market.css`।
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
- `90a_ai_exec_plan.py` — ইকুইটি/F&O এক্সিকিউশন-প্ল্যান (Entry/SL/T1/T2/TG/Trail/Time-Stop/Sizing)
- `90b_ai_fno_quant.py` — Yang-Zhang, VR, ER, ভোল-সারফেস, VRP z, OI Tier-2, রেজিম
- `90c_ai_equity_quant.py` — রেসিডুয়াল মোমেন্টাম, OU, VCP, স্কোর, ডেমো-ব্লক
- `90d_ai_advisor.py` — আগের 90/92/93 advisor একত্র + `advise_v4` (Q-স্কোর, DSR, block MC, promotion gate)
- `80_copilot.py` — `llm_chat`, মাল্টি-লেগ আইডিয়া, `copilot_parse_constraints`
