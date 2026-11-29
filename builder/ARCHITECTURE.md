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
