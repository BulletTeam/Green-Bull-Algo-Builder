# Green Bull Android

অ্যাপটি একই ফোনের Termux market API থেকে ডেটার অবস্থা দেখায়। `GET /status` দিয়ে বার সংখ্যা পড়ে। ডেটা আপডেট বোতাম চাপলে `POST /update` পাঠায়। আপডেটের অগ্রগতি দেখতে **অবস্থা দেখুন** চাপুন।

Termux-এ repository-র backend ফোল্ডার থেকে `uvicorn app:app --host 127.0.0.1 --port 8000` চালান। এই পোর্ট market API-র জন্য খালি রাখতে হবে।

Flutter 3.50.1, Android SDK, JDK ও Python 3 সহ Linux-এ `bash flutter_app/build.sh` চালালে একটি অস্থায়ী Android project-এ widget tests, analysis ও debug APK build হয়। আউটপুট `flutter_app/build/green-bull-debug.apk`। GitHub Actions-এ একই APK সফল build-এর artifacts-এ পাওয়া যায়।
