# Green Bull Android

অ্যাপটি একই ফোনের Termux market API থেকে ডেটার অবস্থা দেখায়। `GET /status` দিয়ে বার সংখ্যা পড়ে। ডেটা আপডেট বোতাম চাপলে `POST /update` পাঠায়। আপডেটের অগ্রগতি দেখতে **অবস্থা দেখুন** চাপুন।

Termux-এ repository-র backend ফোল্ডার থেকে `uvicorn app:app --host 127.0.0.1 --port 8000` চালান। এই পোর্ট market API-র জন্য খালি রাখতে হবে।

Flutter 3.50.1, Android SDK, JDK ও Python 3 সহ Linux-এ `bash flutter_app/build.sh` চালালে একটি অস্থায়ী Android project-এ widget tests, analysis ও debug APK build হয়। আউটপুট `flutter_app/build/green-bull-debug.apk`। GitHub Actions-এ একই APK সফল build-এর artifacts-এ পাওয়া যায়।

## Local Android and Builder services

From the repository root, run `python backend/local_start.py market` in one Termux session and `python backend/local_start.py builder` in a second. The existing Android market client remains on `127.0.0.1:8000`; open `http://127.0.0.1:8001` in the phone browser for the original Builder. Stop any old server on the corresponding port first. Both commands stay in the foreground. Builder starts in market-only mode to limit memory use; opt into option-history loading with `python backend/local_start.py builder --full-builder --from 2026-11-01` (choose dates appropriate to the available history). The launcher does not change database schemas, authentication or live-order settings; existing Builder startup behavior is unchanged. Do not expose either service publicly. Run `python -m unittest discover -s backend -p 'test_local_start.py' -v`. Four isolated launcher tests passed; they mock process launch, and do not establish real two-service operation on Android. Native Flutter Builder integration and a new APK remain pending.

## Android local Builder screen

The Flutter market screen adds an **Algo Builder খুলুন** action. A fixed Android method channel launches a non-exported native WebView activity pointed only at `http://127.0.0.1:8001/`. The market API remains on port 8000. The WebView enables JavaScript and DOM storage for the existing local UI, blocks navigation away from the fixed loopback origin, disables file/content access and new windows, and exposes no JavaScript-to-native bridge. HTTPS subresources used by the existing UI are not an offline guarantee. Run the two local launchers in separate Termux sessions; use the Builder screen's reload and return controls. Full backtests require the appropriate data window and option history. This is a local UI wrapper, not a native rewrite, a remote authenticated deployment, or a standalone backend; the existing local trust boundary and trading settings remain unchanged. Widget tests cover the launch action and error message. Android device WebView behavior and full end-to-end testing remain pending; CI analysis, tests and APK compilation must succeed before merging.

Flutter 3.50.1 compatibility: retain the scaffold's material_ui import in the app and widget tests. The previous Android CI run failed on deprecated Flutter Material imports; analysis, widget tests and APK compilation must be rechecked.

## Single foreground local service supervisor
Run `python backend/local_start.py both` from the repository root to start Market API (8000) and Builder (8001) in one terminal. Stop existing manually started servers first. Builder defaults to market-only; `--full-builder --from YYYY-MM-DD` is an explicit opt-in. The supervisor owns only its launched child processes, stops both when either exits or the supervisor receives Ctrl+C/SIGTERM, and escalates from terminate to kill for a child that does not exit within five seconds. It never kills processes by port or auto-restarts a failing service. No daemon, remote exposure, credential changes, database migration or live execution is added. Four new mocked supervisor tests cover paired startup, peer failure, partial startup and timeout cleanup; actual Android process lifecycle remains to be verified. Full CI required before merge.
