package app.greenbull.green_bull

import android.content.Intent
import android.content.ActivityNotFoundException
import android.net.Uri
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "app.greenbull/builder")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "open" -> {
                        startActivity(Intent(this, BuilderActivity::class.java))
                        result.success(null)
                    }
                    "openDesk" -> {
                        // Fixed HTTPS URL; no password, token, or caller-supplied URL.
                        val intent = Intent(Intent.ACTION_VIEW, Uri.parse("https://127.0.0.1:8443/"))
                            .addCategory(Intent.CATEGORY_BROWSABLE)
                        try {
                            startActivity(intent)
                            result.success(null)
                        } catch (_: ActivityNotFoundException) {
                            result.error("browser_unavailable", "No HTTPS browser available", null)
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }
}
