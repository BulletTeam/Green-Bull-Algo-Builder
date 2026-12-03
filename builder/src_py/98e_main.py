def main(server_factory=ThreadingHTTPServer, public_origin=None, argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spot", default="banknifty_5min.csv")
    ap.add_argument("--opt", default="data_opt")
    ap.add_argument("--db", default="", help="gb.db ও gb_opt.db যে ফোল্ডারে আছে (SQLite মোড)")
    ap.add_argument("--inst", default="N50", help="SQLite মোডে: BN, N50, FIN, SEN")
    ap.add_argument("--from", dest="d_from", default="", help="শুরুর তারিখ YYYY-MM-DD (ফাঁকা = সব ডেটা)")
    ap.add_argument("--backend", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"),
                    help="downloader.py ইত্যাদির ফোল্ডার (ডেটা আপডেট বোতামের জন্য)")
    ap.add_argument("--to", dest="d_to", default="", help="শেষ তারিখ YYYY-MM-DD")
    ap.add_argument("--market-only", action="store_true", help="Browse market data without loading option history or running backtests; default spot window 30 days (requires --db)")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--migrate-to-mongo", dest="mig_mongo", default="", metavar="URI", help="প্রোফাইল-ডেটা (gb_app.db) → MongoDB কপি করে বেরিয়ে যাও (pymongo লাগবে)")
    a = ap.parse_args(argv)
    if a.mig_mongo:
        ad = app_data_dir(os.path.expanduser(a.db) if a.db else None)
        res = migrate_sqlite_to_mongo(os.path.join(ad, "gb_app.db"), a.mig_mongo, os.environ.get("GB_MONGO_DB", "greenbull"))
        print("✔ মাইগ্রেশন শেষ:", res, "\nপরের বার GB_MONGO_URI সেট করে চালান।")
        return
    if a.host not in ("127.0.0.1","localhost"):
        ap.error("Unauthenticated local workspace: only loopback hosts are permitted")
    if a.market_only and not a.db:
        ap.error("--market-only requires --db")
    print("ডেটা লোড হচ্ছে...")
    if a.db:
        db_dir = os.path.abspath(os.path.expanduser(a.db))
        inst = a.inst.upper()
        DATA["D"] = load_db(db_dir, inst, a.d_from or None, a.d_to or None, spot_only=a.market_only)
        D = DATA["D"]
        DATA["backend"] = os.path.abspath(os.path.expanduser(a.backend))
        DATA["src"] = {"mode": "db", "db_dir": db_dir, "inst": inst, "market_only": a.market_only, "mobile_runtime": a.market_only, "name": INSTR_NAMES.get(inst, inst),
                       "from": day_str(D.du[0]), "to": day_str(D.du[-1])}
        if a.market_only:
            print("MARKET ONLY: option candles not loaded; choose a bounded backtest workspace in Data Manager.")
        elif not D.expiries:
            print("সতর্কতা: %s-এর অপশন ডেটা এখনো নেই। অন্য ইনডেক্স বা সময় বেছে নিন (Data ট্যাব)।" % inst)
    else:
        if not os.path.exists(a.spot):
            raise SystemExit("স্পট ফাইল নেই: %s (ফোল্ডারটা ঠিক আছে তো?)" % a.spot)
        DATA["D"] = load_data(a.spot, a.opt)
        if not DATA["D"].expiries:
            raise SystemExit("অপশন ডেটা পাওয়া যায়নি: %s ফোল্ডারে opt_*.csv.gz নেই" % a.opt)
    sd = DATA.get("src") or {}
    ad = app_data_dir(sd.get("db_dir"))
    init_store(ad)
    init_alerts(ad)
    init_manual_paper(ad)
    mg = STORE.run_migrations(sd.get("db_dir"), os.getcwd(), VAULT.root())
    print("প্রোফাইল-ডেটা: %s%s" % (os.path.join(ad, "gb_app.db"), ("  (মাইগ্রেট: %s)" % mg) if mg else ""))
    srv = server_factory((a.host, a.port), Handler)
    print("\nতৈরি! ব্রাউজারে খুলুন:  %s\n(বন্ধ করতে Ctrl+C)" % (public_origin or ("http://127.0.0.1:%d" % a.port)))
    start_replay_supervisor(STORE.paper_checkpoint_dir(ad) if isinstance(STORE, MongoStore) else ad)
    start_paper_worker()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nবন্ধ।")
    finally:
        if REPLAY_STORE is not None:
            stop_replay_supervisor()
        stop_paper_worker()
        srv.server_close()


HTML = r'''@@HTML@@'''

if __name__ == "__main__":
    main()
