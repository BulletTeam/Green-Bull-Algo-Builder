package app.greenbull.green_bull

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var pendingNotificationResult: MethodChannel.Result? = null
    private val notificationRequest = 4102

    private fun notificationState(): Map<String, Any> = mapOf(
        "permission" to when {
            Build.VERSION.SDK_INT < 33 -> "not_required"
            NotificationService.canPost(this) -> "granted"
            else -> "denied"
        },
        "scheduled" to NotificationService.isScheduled(this),
        "system_enabled" to NotificationService.systemNotificationsEnabled(this)
    )

    private fun scheduleIfAllowed() {
        if (NotificationService.canPost(this) && NotificationService.systemNotificationsEnabled(this)) {
            NotificationService.schedule(this)
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == notificationRequest) {
            scheduleIfAllowed()
            pendingNotificationResult?.success(notificationState())
            pendingNotificationResult = null
        }
    }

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
                        // Authenticated PostgreSQL desk stays inside the app.
                        startActivity(Intent(this, SecureDeskActivity::class.java))
                        result.success(null)
                    }
                    "notificationState" -> result.success(notificationState())
                    "enableNotifications" -> {
                        if (Build.VERSION.SDK_INT >= 33 && !NotificationService.canPost(this)) {
                            if (pendingNotificationResult != null) {
                                result.error("busy", "Permission request already open", null)
                            } else {
                                pendingNotificationResult = result
                                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), notificationRequest)
                            }
                        } else {
                            scheduleIfAllowed()
                            result.success(notificationState())
                        }
                    }
                    "disableNotifications" -> {
                        NotificationService.cancel(this)
                        result.success(notificationState())
                    }
                    else -> result.notImplemented()
                }
            }
    }
}
