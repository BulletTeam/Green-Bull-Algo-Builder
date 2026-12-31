package app.greenbull.green_bull

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.webkit.CookieManager
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import java.net.URL
import javax.net.ssl.HttpsURLConnection

/**
 * Background delivery of Green Bull notices when the app is closed.
 *
 * A periodic JobScheduler job claims the signed-in owner's pending deliveries from the
 * configured HTTPS desk using its existing WebView session cookie. It never
 * stores credentials, never posts message text or trading data to the lock
 * screen (generic public text only) and does nothing when not signed in, when
 * the permission is missing or when the desk is unreachable.
 */
class NotificationService : JobService() {
    companion object {
        const val JOB_ID = 4101
        const val CHANNEL_INFO = "gb_notices"
        const val CHANNEL_CRITICAL = "gb_critical"
        private const val PREFS = "gb_notice_state"
        private const val SEEN = "seen_ids"
        private const val MAX_SEEN = 200
        private const val SCOPE = "scope"
        private const val MAX_REPLY = 32768

        fun canPost(context: Context): Boolean =
            Build.VERSION.SDK_INT < 33 ||
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

        // Android's app-wide notification switch is independent of the
        // runtime POST_NOTIFICATIONS permission on older Android versions.
        fun systemNotificationsEnabled(context: Context): Boolean =
            Build.VERSION.SDK_INT < 24 ||
                context.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true

        fun isScheduled(context: Context): Boolean {
            val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
            return scheduler.getPendingJob(JOB_ID) != null
        }

        fun schedule(context: Context): Boolean {
            if (!canPost(context) || !systemNotificationsEnabled(context)) return false
            ensureChannels(context)
            val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
            val job = JobInfo.Builder(JOB_ID, ComponentName(context, NotificationService::class.java))
                .setPeriodic(15 * 60 * 1000L)
                .setPersisted(true)
                .build()
            return scheduler.schedule(job) == JobScheduler.RESULT_SUCCESS
        }

        fun cancel(context: Context) {
            (context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler).cancel(JOB_ID)
        }

        fun ensureChannels(context: Context) {
            if (Build.VERSION.SDK_INT < 26) return
            val manager = context.getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel(
                CHANNEL_INFO, "Green Bull notices", NotificationManager.IMPORTANCE_DEFAULT))
            manager.createNotificationChannel(NotificationChannel(
                CHANNEL_CRITICAL, "Green Bull critical alerts", NotificationManager.IMPORTANCE_HIGH))
        }

        fun remember(seen: List<String>, added: List<String>): List<String> =
            (seen + added).takeLast(MAX_SEEN)
    }

    @Volatile private var worker: Thread? = null
    private val origin by lazy { SecureDeskActivity.origin(this) }

    override fun onStartJob(params: JobParameters): Boolean {
        val thread = Thread {
            try { poll() } catch (_: Exception) { /* silent: next period retries */ }
            if (!Thread.currentThread().isInterrupted) jobFinished(params, false)
        }
        worker = thread
        thread.start()
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        worker?.interrupt()
        return true
    }

    private fun sessionCookie(): String? = try {
        CookieManager.getInstance().getCookie("$origin/")?.takeIf { it.isNotBlank() }
    } catch (_: Exception) { null }

    private fun request(action: String, cookie: String, payload: JSONObject): JSONObject? {
        val connection = URL("$origin/api/workspace/notifications/delivery/$action").openConnection() as HttpsURLConnection
        try {
            connection.requestMethod = "POST"
            connection.connectTimeout = 10_000
            connection.readTimeout = 15_000
            connection.instanceFollowRedirects = false
            connection.doOutput = true
            connection.setRequestProperty("Cookie", cookie)
            connection.setRequestProperty("Origin", origin)
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
            if (connection.responseCode != 200) return null
            val bytes = ByteArrayOutputStream()
            connection.inputStream.use { stream ->
                val buf = ByteArray(2048)
                while (true) {
                    val read = stream.read(buf)
                    if (read < 0) break
                    if (bytes.size() + read > MAX_REPLY) return null
                    bytes.write(buf, 0, read)
                }
            }
            return JSONObject(bytes.toString(Charsets.UTF_8.name()))
        } finally {
            connection.disconnect()
        }
    }

    private data class Claim(val id: String, val attempt: Int, val critical: Boolean) {
        val fingerprint: String
            get() = MessageDigest.getInstance("SHA-256").digest(id.toByteArray(Charsets.UTF_8))
                .joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }

    private fun poll() {
        if (!canPost(this)) return
        if (!systemNotificationsEnabled(this)) return
        val manager = getSystemService(NotificationManager::class.java)
        val cookie = sessionCookie() ?: return
        val batch = request("claim", cookie, JSONObject()) ?: return
        val scope = batch.getString("scope")
        if (!scope.matches(Regex("[0-9a-f]{64}"))) return
        val localScope = if (SecureDeskActivity.isVps(this)) "$origin|$scope" else scope
        val entries = batch.getJSONArray("items")
        if (entries.length() !in 1..20) return
        val claims = (0 until entries.length()).map { index ->
            val item = entries.getJSONObject(index)
            Claim(item.getString("event_id"), item.getInt("attempt"), item.getString("severity") == "critical")
        }
        if (claims.any { it.id.isEmpty() || it.attempt !in 1..8 }) return
        if (Thread.currentThread().isInterrupted || sessionCookie() != cookie) return
        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        var seen = if (prefs.getString(SCOPE, null) == localScope) {
            (prefs.getString(SEEN, "") ?: "").split('\n').filter { it.isNotEmpty() }
        } else emptyList()
        val accepted = JSONArray()
        // Each channel is posted and receipted separately; a disabled normal
        // channel does not discard or downgrade any critical claim.
        ensureChannels(this)
        for (critical in listOf(true, false)) {
            val group = claims.filter { it.critical == critical }
            if (group.isEmpty()) continue
            if (Thread.currentThread().isInterrupted || sessionCookie() != cookie) return
            val fresh = group.filter { it.fingerprint !in seen }
            if (fresh.isNotEmpty()) {
                val channel = if (critical) CHANNEL_CRITICAL else CHANNEL_INFO
                if (Build.VERSION.SDK_INT >= 26 &&
                    manager.getNotificationChannel(channel)?.importance == NotificationManager.IMPORTANCE_NONE) continue
                post(fresh.size, critical)
                seen = remember(seen, fresh.map { it.fingerprint })
                // Persist before receipt; if receipt is lost, a repeat claim
                // can be acknowledged without alerting the same device twice.
                prefs.edit().putString(SCOPE, localScope).putString(SEEN, seen.joinToString("\n")).commit()
            }
            for (claim in group) {
                accepted.put(JSONObject().put("event_id", claim.id).put("attempt", claim.attempt))
            }
        }
        if (accepted.length() > 0 && !Thread.currentThread().isInterrupted && sessionCookie() == cookie) {
            request("receipt", cookie, JSONObject().put("items", accepted))
        }
    }

    private fun post(count: Int, critical: Boolean) {
        val channel = if (critical) CHANNEL_CRITICAL else CHANNEL_INFO
        // Go through Flutter's versioned risk gate on a fresh launch; never
        // start the authenticated Desk directly from a background notice.
        val openApp = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java)
                // Bring an existing app task forward without clearing its
                // active Desk (which may contain an unsaved draft).
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        // Lock-screen text is intentionally generic: no symbols, amounts or message text.
        fun build(text: String): Notification.Builder {
            val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, channel) else Notification.Builder(this)
            return b.setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Green Bull")
                .setContentText(text).setAutoCancel(true).setContentIntent(openApp)
        }
        val publicVersion = build("নতুন নোটিশ").build()
        val text = if (critical) "জরুরি নোটিশ আছে — অ্যাপ খুলে দেখুন" else "$count টি নতুন নোটিশ — অ্যাপ খুলে দেখুন"
        val notification = build(text).setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion).build()
        getSystemService(NotificationManager::class.java).notify(if (critical) 2 else 1, notification)
    }
}
