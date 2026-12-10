# =====================================================================
#  GB-QAI v4 · অ্যাপ-ম্যানুয়াল ও UI-অ্যাকশন
#  ১৯টি ট্যাবের কাঠামোবদ্ধ গাইড, বাংলা/English/Banglish সার্চ, এবং AI যে UI-অ্যাকশন পাঠাতে পারে তার যাচাই।
#  অর্ডার: AI নিজে কখনও অর্ডার পাঠায় না। শুধু ব্যবহারকারীর স্পষ্ট অনুরোধে "propose_order" প্রস্তাব তৈরি হয়;
#  UI-তে ব্যবহারকারী নিশ্চিত করলে বিদ্যমান পেপার-অর্ডার API (/api/pm/order, রিস্ক-গার্ড ও ডেমো-ব্লকসহ) চলে।
# =====================================================================

AI_TABS = ("home", "scan", "stock", "mchart", "intel", "sai", "fund", "pf", "pfa", "build", "res", "tune", "paper", "pre", "data", "alerts", "profile", "settings")
AI_ACTION_TYPES = ("navigate", "open_stock", "apply_settings", "run_job", "load_case", "propose_order")
AI_ORDER_TYPES = ("MARKET", "LIMIT", "SL", "SL-M")
AI_JOB_KINDS = ("run", "advise_v4", "stress", "portfolio")
AI_PATCH_ROOTS = ("general.", "cases.", "ind.")


def _m(id_, bn, en, grp, purpose, controls, steps, errors, kw, actions):
    return {"id": id_, "title_bn": bn, "title_en": en, "group": grp, "purpose": purpose, "key_controls": controls, "step_by_step_workflows": steps,
            "common_errors_and_fixes": errors, "keywords_bn_en": kw, "default_actions": actions}


AI_MANUAL = [
    _m("home", "ড্যাশবোর্ড", "Dashboard", "Market", "বাজারের সারসংক্ষেপ, ওয়াচলিস্ট, শীর্ষ মুভার ও সিস্টেমের অবস্থা এক পাতায়।",
       ["মার্কেট-কার্ড (সূচক)", "ওয়াচলিস্ট", "টপ গেইনার/লুজার", "ডেটা-মোড ব্যাজ (DEMO / LIVE)"],
       ["১. বাঁ-পাশের মেনু থেকে Dashboard খুলুন।", "২. উপরের ব্যাজে ডেটা-মোড দেখুন; DEMO হলে Data Manager-এ লাইভ উৎস চালু করুন।", "৩. কোনো স্টকে ক্লিক করে Stock Analysis-এ যান।"],
       ["সব সংখ্যা DEMO লেবেলসহ: Yahoo উৎস চালু নেই। Data Manager > উৎস-নির্বাচন দেখুন।"],
       "dashboard home ড্যাশবোর্ড হোম shuru start overview watchlist ওয়াচলিস্ট", [{"type": "navigate", "tab": "home", "label": "Dashboard খুলুন"}]),
    _m("scan", "মার্কেট স্ক্যানার", "Market Scanner", "Market", "ইউনিভার্সের স্টক সিগন্যাল, সেক্টর ও কাস্টম শর্তে ছাঁকা; সাথে কোয়ান্ট স্কোর।",
       ["Predefined / Custom / AI / Sector ট্যাব", "স্ক্যান বোতাম", "কলাম-সর্ট", "AI Quant Plan বোতাম"],
       ["১. Market Scanner খুলুন এবং Predefined বা Custom ট্যাব বাছুন।", "২. স্ক্যান চাপুন; ফলাফল টেবিলে আসবে।", "৩. কোনো সারিতে ক্লিক করে Stock Analysis-এ যান বা AI Quant Plan চাপুন।"],
       ["টেবিল ফাঁকা: ডেটা-উৎস DEMO বা নেটওয়ার্ক বন্ধ; Data Manager দেখুন।", "স্কোর কলাম নেই: ডেটা DEMO হলে স্কোর ইচ্ছাকৃতভাবে বন্ধ।"],
       "scanner scan স্ক্যানার স্ক্যান screen filter ফিল্টার signal সিগন্যাল swing সুইং stock khuj", [{"type": "navigate", "tab": "scan", "label": "স্ক্যানার খুলুন"}]),
    _m("stock", "স্টক অ্যানালাইসিস", "Stock Analysis", "Market", "একটি স্টকের টেকনিক্যাল, SMC লেভেল, ফান্ডামেন্টাল ও নিউজ।",
       ["Technical / SMC & Levels / Fundamentals / News ট্যাব", "সিম্বল সার্চ", "এক্সিকিউশন-প্ল্যান উইজেট (Swing / Long-term)"],
       ["১. সিম্বল সার্চে নাম লিখুন বা স্ক্যানার থেকে ক্লিক করুন।", "২. SMC & Levels-এ সাপোর্ট/রেজিস্ট্যান্স ও FVG দেখুন।", "৩. এক্সিকিউশন-প্ল্যানে Entry, SL, T1, T2 ও সাইজ পড়ুন।"],
       ["প্ল্যান দেখাচ্ছে না: ডেমো-ডেটায় রায় বন্ধ।", "বার কম (<৬০): নতুন লিস্টেড বা ডেটা-ত্রুটি।"],
       "stock স্টক share শেয়ার technical টেকনিক্যাল smc support সাপোর্ট resistance level লেভেল entry sl target", [{"type": "navigate", "tab": "stock", "label": "Stock Analysis খুলুন"}]),
    _m("mchart", "অ্যাডভান্সড চার্ট", "Advanced Charts", "Market", "ইন্টারঅ্যাক্টিভ ক্যান্ডেল-চার্ট, ইন্ডিকেটর ও টাইমফ্রেম।",
       ["সিম্বল ও টাইমফ্রেম", "ইন্ডিকেটর-চিপ", "চার্ট-টাইপ"],
       ["১. Advanced Charts খুলুন।", "২. সিম্বল ও টাইমফ্রেম বাছুন।", "৩. ইন্ডিকেটর-চিপে চাপ দিয়ে যোগ বা বাদ দিন।"],
       ["চার্ট ফাঁকা: চার্ট-লাইব্রেরি লোড হয়নি বা ডেটা নেই; পেজ রিফ্রেশ করুন।"],
       "chart চার্ট candle ক্যান্ডেল indicator ইন্ডিকেটর timeframe টাইমফ্রেম", [{"type": "navigate", "tab": "mchart", "label": "চার্ট খুলুন"}]),
    _m("intel", "মার্কেট ইন্টেলিজেন্স", "Market Intelligence", "Market", "গ্লোবাল মার্কেট, সেক্টর, নিউজ, FII/DII ও অর্থনৈতিক সূচক।",
       ["Global Markets / Sectors / News / FII-DII & Economics ট্যাব", "নিউজ-সার্চ"],
       ["১. Market Intelligence খুলুন।", "২. Global Markets-এ সূচকের পরিবর্তন দেখুন।", "৩. News ট্যাবে প্রাসঙ্গিক শিরোনাম খুঁজুন।"],
       ["নিউজ খালি: নিউজ-সোর্স অনুপলব্ধ বা DEMO মোড।"],
       "intel ইন্টেলিজেন্স news নিউজ global গ্লোবাল fii dii economy অর্থনীতি sector সেক্টর", [{"type": "navigate", "tab": "intel", "label": "Market Intelligence খুলুন"}]),
    _m("sai", "GB AI", "GB AI", "Market", "একটিই AI: প্রশ্নোত্তর (ইকুইটি/F&O প্ল্যান, পোর্টফোলিও, আচরণ, অ্যাপ-নির্দেশিকা) এবং স্ট্র্যাটেজি অ্যাডভাইজার (TRAIN-ডেটায় নির্বাচন, TEST-ডেটায় যাচাই: Q-স্কোর, DSR, Monte-Carlo, Promotion Gate)। প্রতিটি পাতা থেকে বুল-বোতামে ড্রয়ার হিসেবেও খোলে।",
       ["সহকারী ট্যাব: প্রশ্ন-বক্স ও কনটেক্সট-চিপ", "অ্যাডভাইজার ট্যাব: Case, শর্ত-বক্স, বিশ্লেষণ চালান", "Promotion Gate (VERIFIED / SANDBOX / REJECTED)", "অর্ডার-প্রস্তাব নিশ্চিতকরণ (পেপার)", "সুপারিশ প্রয়োগ"],
       ["১. বুল-বোতাম বা GB AI পাতা খুলুন; প্রশ্ন লিখুন বা চিপ বাছুন।", "২. উত্তরের নিচের অ্যাকশন-বোতামে চাপ দিয়ে সংশ্লিষ্ট পাতায় যান।", "৩. স্ট্র্যাটেজি যাচাইয়ে আগে Algo Builder-এ একটি Case ঠিক করুন, তারপর অ্যাডভাইজার ট্যাবে শর্ত লিখে (যেমন: ড্রডাউন ৮%-এর মধ্যে, ব্রেকইভেন অপরিবর্তিত) বিশ্লেষণ চালান।", "৪. VERIFIED/SANDBOX হলে সুপারিশ প্রয়োগ করে পেপার-ট্রেডে যাচাই করুন।", "৫. অর্ডার চাইলে সিম্বল ও পরিমাণসহ লিখুন (যেমন: RELIANCE ১০ শেয়ার কিনে দাও); প্রস্তাব নিশ্চিত করলেই কেবল পেপার-অর্ডার যায়।"],
       ["উত্তর সাধারণ: LLM Key নেই; Profile > LLM-এ Key যোগ করলে ব্যাখ্যা আরও বিস্তারিত হয় (সংখ্যা সবসময় ইঞ্জিনের)।", "ডেমো ডেটায় কোনো রায় বা অর্ডার-প্রস্তাব আসে না: Data Manager-এ লাইভ উৎস চালু করুন।", "স্কোর ৬৫-তে আটকে: Deflated Sharpe ০.৯০-এর নিচে; বেশি সেটিং চেষ্টার ফলে ভাগ্য বাদ দেওয়া যায়নি।", "REJECTED: OOS বা ২× স্লিপেজে নেট ঋণাত্মক; এজ পুনর্বিবেচনা করুন।"],
       "gb ai জিবি এআই screen ai স্ক্রিন chat চ্যাট প্রশ্ন question সহকারী advisor অ্যাডভাইজার এআই সাজেশন suggest optimize improve উন্নতি dsr promotion gate verified sandbox rejected recommend সুপারিশ analysis বিশ্লেষণ order অর্ডার", [{"type": "navigate", "tab": "sai", "label": "GB AI খুলুন"}]),
    _m("fund", "ফান্ডামেন্টাল রিসার্চ", "Fundamental Research", "Market", "আর্থিক অনুপাত, সেক্টর-তুলনা ও মূল্যায়ন।",
       ["স্টক-নির্বাচন", "অনুপাত-কার্ড (ROE, D/E, P/E, রাজস্ব-বৃদ্ধি, মার্জিন)", "সেক্টর-তুলনা"],
       ["১. Fundamental Research খুলুন।", "২. স্টক বাছুন।", "৩. সেক্টর-তুলনায় নিজের স্টকের অবস্থান দেখুন।"],
       ["অনুপাত নেই: ডেটা-উৎস থেকে ফান্ডামেন্টাল পাওয়া যায়নি; পরে আবার চেষ্টা করুন।"],
       "fundamental ফান্ডামেন্টাল roe pe revenue মূল্যায়ন valuation ratio অনুপাত research", [{"type": "navigate", "tab": "fund", "label": "Fundamental Research খুলুন"}]),
    _m("pf", "পোর্টফোলিও", "Portfolio", "Portfolio", "আপনার হোল্ডিং, গড়-দাম, SL/টার্গেট ও অ্যালোকেশন।",
       ["Overview / Holdings / Allocation ট্যাব", "হোল্ডিং যোগ/সম্পাদনা", "SL ও টার্গেট ঘর"],
       ["১. Portfolio > Holdings-এ হোল্ডিং যোগ করুন (সিম্বল, পরিমাণ, গড়-দাম)।", "২. প্রতিটিতে SL ও টার্গেট বসান।", "৩. Allocation ট্যাবে সেক্টর-ওজন দেখুন।"],
       ["P&L শূন্য: হোল্ডিংয়ের সিম্বল ইউনিভার্সে নেই বা ডেটা DEMO।"],
       "portfolio পোর্টফোলিও holding হোল্ডিং allocation অ্যালোকেশন avg গড় sl target position", [{"type": "navigate", "tab": "pf", "label": "Portfolio খুলুন"}]),
    _m("pfa", "পোর্টফোলিও অ্যানালিটিক্স", "Portfolio Analytics", "Portfolio", "ঝুঁকি-অবদান, কোরিলেশন, স্ট্রেস-টেস্ট ও রিব্যালান্স।",
       ["ঝুঁকি-অবদান টেবিল", "টেইল-কোরিলেশন", "স্ট্রেস (−৩%/−৫%)", "AI Portfolio Shield"],
       ["১. Portfolio Analytics খুলুন।", "২. ৩০%-এর বেশি ঝুঁকি দেওয়া স্টক ফ্ল্যাগ দেখুন।", "৩. রিব্যালান্স-প্রস্তাব (₹ পরিবর্তন) পড়ুন।"],
       ["বিশ্লেষণ বন্ধ: ডেমো-ডেটা বা হোল্ডিং ২টির কম।"],
       "portfolio analytics অ্যানালিটিক্স risk রিস্ক ঝুঁকি correlation কোরিলেশন stress স্ট্রেস rebalance রিব্যালান্স hhi", [{"type": "navigate", "tab": "pfa", "label": "Portfolio Analytics খুলুন"}]),
    _m("build", "অ্যালগো বিল্ডার", "Algo Builder", "Strategy", "এন্ট্রি/এক্সিট শর্ত, অপশন-লেগ, SL/টার্গেট/ট্রেইল ও বাস্কেট-নিয়ম দিয়ে স্ট্র্যাটেজি বানানো।",
       ["Case তালিকা", "এন্ট্রি/এক্সিট শর্ত-স্লট", "লেগ-টেবিল", "বাস্কেট (MTM SL/TP, lock, trail, adjust, auto-hedge)", "Quick Template", "Run বোতাম"],
       ["১. Algo Builder-এ Case বাছুন বা Quick Template থেকে শুরু করুন।", "২. এন্ট্রি/এক্সিট শর্ত ও লেগ ঠিক করুন।", "৩. SL, টার্গেট ও বাস্কেট-নিয়ম দিন।", "৪. Run চাপুন; ফলাফল Backtest Results-এ খুলবে।"],
       ["Run ব্যর্থ: ডেটা লোড হয়নি; Data Manager-এ ডেটাসেট লোড করুন।", "ট্রেড ০: শর্ত অতি-কঠোর বা তারিখ-সীমা ভুল।"],
       "build বিল্ডার algo অ্যালগো strategy স্ট্র্যাটেজি entry এন্ট্রি exit এক্সিট leg লেগ stoploss স্টপলস condor কন্ডর strangle straddle template বানাও banabo", [{"type": "navigate", "tab": "build", "label": "Algo Builder খুলুন"}]),
    _m("res", "ব্যাকটেস্ট রেজাল্ট", "Backtest Results", "Strategy", "ইকুইটি-কার্ভ, পরিসংখ্যান, ব্রেকডাউন, রিস্ক-ল্যাব, হিটম্যাপ ও ট্রেড-তালিকা।",
       ["Overview / Statistics / Breakdown / Risk Lab / Heatmaps / Trades ট্যাব", "CSV ডাউনলোড", "স্ট্রেস-টেস্ট"],
       ["১. Run শেষ হলে Backtest Results খুলবে।", "২. Overview-এ নেট, ড্রডাউন ও স্বাস্থ্য-স্কোর দেখুন।", "৩. Risk Lab-এ Monte-Carlo ও স্ট্রেস চালান।", "৪. Trades-এ প্রতিটি ট্রেড বিশ্লেষণ করুন।"],
       ["রেজাল্ট ফাঁকা: আগে Algo Builder-এ Run করুন।"],
       "result রেজাল্ট backtest ব্যাকটেস্ট equity ইকুইটি drawdown ড্রডাউন statistics risk lab trades monte carlo heatmap", [{"type": "navigate", "tab": "res", "label": "Backtest Results খুলুন"}]),
    _m("tune", "স্ট্র্যাটেজি অপটিমাইজার", "Strategy Optimizer", "Strategy", "প্যারামিটার-সুইপ, স্ক্যাটার ও Walk-Forward দিয়ে সেরা মান খোঁজা।",
       ["প্যারামিটার-পরিসর", "টিউনিং চালান", "সব ইনডেক্সে চালান", "স্ক্যাটার/হিটম্যাপ"],
       ["১. Strategy Optimizer-এ প্যারামিটার ও পরিসর বাছুন।", "২. টিউনিং চালান চাপুন।", "৩. স্থিতিশীল (চারপাশের মানও ভালো) অঞ্চল বাছুন; একক সর্বোচ্চ বিন্দু নয়।"],
       ["ফল অস্থির: নমুনা কম বা অতি-সূক্ষ্ম গ্রিড; পরিসর সরল করুন।"],
       "tune optimizer অপটিমাইজার sweep সুইপ parameter প্যারামিটার walk forward optimize টিউন", [{"type": "navigate", "tab": "tune", "label": "Optimizer খুলুন"}]),
    _m("paper", "পেপার ট্রেডিং", "Paper Trading", "Strategy", "ভার্চুয়াল ট্রেডিং (ম্যানুয়াল ও অ্যালগো)। আসল ব্রোকার-অর্ডার কখনও যায় না।",
       ["অর্ডার-টিকেট", "পজিশন ও P&L", "জার্নাল", "রিস্ক-সেটিং", "সাইকোলজি/টিল্ট স্ট্রিপ"],
       ["১. Paper Trading খুলে মূলধন নির্ধারণ করুন।", "২. অর্ডার-টিকেটে সিম্বল, পরিমাণ, SL ও টার্গেট দিন।", "৩. জার্নালে প্রতিটি ট্রেডের কারণ লিখুন।", "৪. টিল্ট স্ট্রিপের কুলডাউন-সতর্কতা মানুন।"],
       ["অর্ডার REJECTED: মার্জিন অপর্যাপ্ত বা ডেমো-কোটে ট্রেড বন্ধ।", "ডেমো-কোট: Data Manager-এ লাইভ উৎস চালু করুন।"],
       "paper পেপার virtual ভার্চুয়াল order অর্ডার position পজিশন journal জার্নাল practice প্র্যাকটিস tilt psychology মনস্তত্ত্ব", [{"type": "navigate", "tab": "paper", "label": "Paper Trading খুলুন"}]),
    _m("pre", "স্ট্র্যাটেজি লাইব্রেরি", "Strategy Library", "Strategy", "সংরক্ষিত ও বিল্ট-ইন স্ট্র্যাটেজির তালিকা, লোড ও ফোল্ডার।",
       ["স্ট্র্যাটেজি-কার্ড", "ফোল্ডার", "লোড/ডুপ্লিকেট/ট্র্যাশ"],
       ["১. Strategy Library খুলুন।", "২. কার্ডে লোড চাপলে সেটিং Algo Builder-এ বসে।", "৩. নিজের স্ট্র্যাটেজি Algo Builder থেকে সংরক্ষণ করুন।"],
       ["লোড করার পর ফল ভিন্ন: তারিখ-সীমা বা ডেটাসেট আলাদা।"],
       "library লাইব্রেরি preset প্রিসেট save সেভ saved সংরক্ষিত folder ফোল্ডার template load", [{"type": "navigate", "tab": "pre", "label": "Strategy Library খুলুন"}]),
    _m("data", "ডেটা ম্যানেজার", "Data Manager", "System", "ডেটাসেট, কভারেজ, গুণমান ও মার্কেট-ডেটা উৎস (Yahoo/ডেমো)।",
       ["ডেটাসেট তালিকা ও লোড", "ডেটা আপডেট", "উৎস-নির্বাচন", "কভারেজ/গুণমান রিপোর্ট"],
       ["১. Data Manager খুলুন।", "২. ডেটাসেট বাছুন এবং লোড করুন।", "৩. মার্কেট-ডেটা উৎস লাইভ (Yahoo) করুন; DEMO থাকলে AI রায় দেয় না।"],
       ["DEMO ব্যাজ: লাইভ উৎস বন্ধ বা নেটওয়ার্ক-ত্রুটি।", "লোড ব্যর্থ: ডেটাবেস-ফোল্ডার পথ ভুল।"],
       "data ডেটা dataset ডেটাসেট load লোড update আপডেট demo ডেমো live লাইভ source উৎস coverage yahoo", [{"type": "navigate", "tab": "data", "label": "Data Manager খুলুন"}]),
    _m("alerts", "অ্যালার্ট সেন্টার", "Alerts Center", "System", "দাম/সূচক-শর্তের অ্যালার্ট, ট্রিগার-ইতিহাস ও নোটিফিকেশন-পছন্দ।",
       ["সক্রিয়/ট্রিগার্ড/অ্যালার্ট বিল্ডার/ইতিহাস/নোটিফিকেশন ট্যাব", "Telegram/WhatsApp সেটিং"],
       ["১. অ্যালার্ট বিল্ডার ট্যাবে শর্ত দিন।", "২. নোটিফিকেশন ট্যাবে চ্যানেল চালু করুন।", "৩. ট্রিগার্ড ট্যাবে ফলাফল দেখুন।"],
       ["নোটিফিকেশন আসছে না: Profile-এ চ্যানেল Key ফাঁকা বা চালু করা নেই।"],
       "alert অ্যালার্ট notification নোটিফিকেশন telegram whatsapp trigger ট্রিগার সতর্কতা", [{"type": "navigate", "tab": "alerts", "label": "Alerts Center খুলুন"}]),
    _m("profile", "প্রোফাইল", "Profile", "System", "ব্যবহারকারী-প্রোফাইল, ব্রোকার/LLM Key, ডিফল্ট মূলধন ও ব্যাকআপ।",
       ["প্রোফাইল-নির্বাচন", "ডিফল্ট মূলধন/লট/কিল-সুইচ", "LLM Key", "ব্যাকআপ এক্সপোর্ট/ইমপোর্ট"],
       ["১. Profile খুলুন।", "২. ডিফল্ট মূলধন ও কিল-সুইচ ঠিক করুন; AI সাইজিং এগুলোই ধরে।", "৩. LLM Key (ঐচ্ছিক) দিন।", "৪. নিয়মিত ব্যাকআপ এক্সপোর্ট করুন।"],
       ["Key সংরক্ষিত হচ্ছে না: ফাইল-লেখার অনুমতি নেই; Data ফোল্ডার পরীক্ষা করুন।"],
       "profile প্রোফাইল key কী api llm gemini anthropic capital মূলধন backup ব্যাকআপ account অ্যাকাউন্ট", [{"type": "navigate", "tab": "profile", "label": "Profile খুলুন"}]),
    _m("settings", "সেটিংস", "Settings", "System", "ভাষা, থিম, চার্ট-ইন্ডিকেটর ও LLM-প্রোভাইডার পছন্দ।",
       ["ভাষা/থিম", "ইন্ডিকেটর-ডিফল্ট", "LLM-প্রোভাইডার (Auto/Gemini/Anthropic)"],
       ["১. Settings খুলুন।", "২. ভাষা, থিম ও ডিফল্ট ইন্ডিকেটর বাছুন।", "৩. LLM-প্রোভাইডার নির্বাচন করুন।"],
       ["পরিবর্তন দেখা যাচ্ছে না: ব্রাউজার ক্যাশ; পেজ রিফ্রেশ করুন।"],
       "settings সেটিংস theme থিম language ভাষা config কনফিগ preference পছন্দ", [{"type": "navigate", "tab": "settings", "label": "Settings খুলুন"}]),
]

_AI_MAN_IDX = None


def _man_tokens(s):
    return _mem_tokens(s)


def _man_index():
    """প্রতিটি এন্ট্রির ওজনযুক্ত টোকেন-মানচিত্র + IDF (একবার তৈরি)"""
    global _AI_MAN_IDX
    if _AI_MAN_IDX is not None:
        return _AI_MAN_IDX
    docs = []
    for e in AI_MANUAL:
        w = {}
        def add(text, wt):
            for t in _man_tokens(text):
                w[t] = max(w.get(t, 0.0), wt) if wt >= 3 else w.get(t, 0.0) + wt
        add(e["title_bn"] + " " + e["title_en"] + " " + e["id"], 4.0)
        add(e["keywords_bn_en"], 3.0)
        add(e["purpose"], 1.5)
        add(" ".join(e["key_controls"]), 1.0)
        add(" ".join(e["step_by_step_workflows"]), 0.6)
        add(" ".join(e["common_errors_and_fixes"]), 0.8)
        docs.append(w)
    df = {}
    for w in docs:
        for t in w:
            df[t] = df.get(t, 0) + 1
    N = len(docs)
    _AI_MAN_IDX = (docs, {t: math.log((N + 1.0) / (c + 0.5)) + 0.2 for t, c in df.items()})
    return _AI_MAN_IDX


def search_manual(query, active_tab=None, top_k=3):
    """ম্যানুয়াল-সার্চ: বাংলা/English/Banglish টোকেনের ওজনযুক্ত মিল + সক্রিয় ট্যাবের বুস্ট। ফেরত: স্কোর-অনুযায়ী এন্ট্রি"""
    docs, idf = _man_index()
    qt = _man_tokens(query)
    res = []
    for e, w in zip(AI_MANUAL, docs):
        sc = 0.0
        for t in qt:
            if t in w:
                sc += w[t] * idf.get(t, 0.2)
            else:                                           # উপসর্গ-মিল (যেমন "backtest" ~ "backtesting", বাংলা বিভক্তি)
                for dt_ in w:
                    if len(t) >= 4 and (dt_.startswith(t) or (len(dt_) >= 4 and t.startswith(dt_))):
                        sc += 0.5 * w[dt_] * idf.get(dt_, 0.2)
                        break
        if active_tab and e["id"] == active_tab:
            sc += 3.0 if qt else 1.0
        if sc > 0:
            res.append((sc, e))
    res.sort(key=lambda x: -x[0])
    out = []
    for sc, e in res[:max(1, int(top_k))]:
        d = dict(e)
        d["score"] = round(sc, 3)
        out.append(d)
    return out


def _ai_patch_ok(p):
    if not isinstance(p, dict) or not isinstance(p.get("path"), str):
        return False
    path = p["path"]
    if not any(path.startswith(r) for r in AI_PATCH_ROOTS) or len(path) > 120:
        return False
    if not re.fullmatch(r"[A-Za-z0-9_.\[\]-]+", path):
        return False
    v = p.get("value")
    return isinstance(v, (int, float, str, bool)) or v is None


def _ai_order_ok(p):
    """অর্ডার-প্রস্তাব যাচাই (কার্যকর নয়): সিম্বল, দিক, পূর্ণসংখ্যা পরিমাণ, ধরন, সসীম ধনাত্মক দাম। অবৈধ হলে None"""
    if not isinstance(p, dict):
        return None
    sym = str(p.get("sym") or "").upper().strip()
    if not re.fullmatch(r"[A-Z0-9&^.\-]{1,20}", sym) or p.get("side") not in ("BUY", "SELL"):
        return None
    q = p.get("qty")
    if isinstance(q, bool) or not isinstance(q, (int, float)) or q != int(q) or not 1 <= q <= 10000000:
        return None
    ot, prod = p.get("otype", "MARKET"), p.get("product", "MIS")
    if ot not in AI_ORDER_TYPES or prod not in ("MIS", "CNC"):
        return None
    o = {"sym": sym, "side": p["side"], "qty": int(q), "otype": ot, "product": prod, "mode": "paper"}
    for k in ("price", "trigger", "sl", "target"):
        v = p.get(k)
        if v in (None, "", 0):
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
            return None
        o[k] = float(v)
    if ot in ("LIMIT", "SL") and "price" not in o or ot in ("SL", "SL-M") and "trigger" not in o:
        return None
    o["warnings"] = [str(w)[:200] for w in (p.get("warnings") or [])][:6]
    o["reference_ltp"] = float(p["reference_ltp"]) if isinstance(p.get("reference_ltp"), (int, float)) and not isinstance(p.get("reference_ltp"), bool) and math.isfinite(p["reference_ltp"]) else None
    return o


def build_ui_actions(intent, active_tab, payload=None):
    """AI-র অনুরোধ → যাচাই-করা UI-অ্যাকশন তালিকা। শুধু navigate/open_stock/apply_settings/run_job/load_case। অর্ডার-সম্পর্কিত কিছু নেই।
    intent: 'navigate:<tab>' | 'open_stock' | 'apply_settings' | 'run_job' | 'load_case' | 'guide' (active_tab-এর default_actions)"""
    payload = payload or {}
    intent = str(intent or "")
    kind, _, arg = intent.partition(":")
    out = []
    if kind in ("navigate", "guide"):
        tab, _, sub = (arg or payload.get("tab") or active_tab or "").partition(":")
        if tab == "ai":                                     # পুরনো নাম: অ্যাডভাইজার এখন GB AI-র উপ-ট্যাব
            tab, sub = "sai", "advisor"
        if tab in AI_TABS:
            e = next(x for x in AI_MANUAL if x["id"] == tab)
            act = {"type": "navigate", "tab": tab, "highlight": payload.get("highlight") or "", "label": payload.get("label") or "%s খুলুন" % e["title_en"]}
            if tab == "sai" and sub in ("advisor", "chat"):
                act["sub"] = sub
            out.append(act)
    elif kind == "open_stock":
        sym = str(arg or payload.get("sym") or "").upper().strip()
        if re.fullmatch(r"[A-Z0-9&^.\-]{1,20}", sym):
            out.append({"type": "open_stock", "sym": sym, "label": "%s বিশ্লেষণ খুলুন" % sym})
    elif kind == "apply_settings":
        ps = [p for p in (payload.get("patches") or []) if _ai_patch_ok(p)]
        if ps:
            out.append({"type": "apply_settings", "patches": [{"path": p["path"], "value": p.get("value")} for p in ps[:12]], "label": payload.get("label") or "প্রস্তাবিত সেটিং প্রয়োগ করুন"})
    elif kind == "run_job":
        k = arg or payload.get("kind")
        if k in AI_JOB_KINDS:
            out.append({"type": "run_job", "kind": k, "label": payload.get("label") or {"run": "ব্যাকটেস্ট চালান", "advise_v4": "AI Advisor চালান", "stress": "স্ট্রেস-টেস্ট চালান", "portfolio": "পোর্টফোলিও চালান"}[k]})
    elif kind == "propose_order":
        o = _ai_order_ok(payload)
        if o:
            out.append({"type": "propose_order", "order": o, "label": "%s %s × %d — অর্ডার পর্যালোচনা" % (o["side"], o["sym"], o["qty"])})
    elif kind == "load_case":
        c = payload.get("case")
        if isinstance(c, dict):
            try:
                c = norm_settings({"cases": [c]})["cases"][0]
                out.append({"type": "load_case", "case": c, "label": payload.get("label") or "Case Algo Builder-এ লোড করুন"})
            except Exception:
                pass
    if kind == "guide" and not out:
        e = next((x for x in AI_MANUAL if x["id"] == active_tab), None)
        if e:
            out = [dict(a, highlight="") for a in e["default_actions"]]
    return out
