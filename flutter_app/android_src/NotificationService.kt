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
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Background delivery of Green Bull notices when the app is closed.
 *
 * A periodic JobScheduler job reads the signed-in owner's notice list from the
 * fixed loopback HTTPS desk using the existing WebView session cookie. It never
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
        private const val ENDPOINT = "https://127.0.0.1:8443/api/workspace/notifications/list"
        private const val ORIGIN = "https://127.0.0.1:8443"

        fun canPost(context: Context): Boolean =
            Build.VERSION.SDK_INT < 33 ||
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

        fun isScheduled(context: Context): Boolean {
            val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
            return scheduler.getPendingJob(JOB_ID) != null
        }

        fun schedule(context: Context): Boolean {
            ensureChannels(context)
            val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
            val job = JobInfo.Builder(JOB_ID, ComponentName(context, NotificationService::class.java))
                .setPeriodic(15 * 60 * 1000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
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

        /** Pure: choose which unread ids are new and cap the remembered set. */
        fun newIds(unreadIds: List<String>, seen: List<String>): List<String> =
            unreadIds.filter { it !in seen }

        fun remember(seen: List<String>, added: List<String>): List<String> =
            (seen + added).takeLast(MAX_SEEN)
    }

    @Volatile private var worker: Thread? = null

    override fun onStartJob(params: JobParameters): Boolean {
        val thread = Thread {
            try { poll() } catch (_: Exception) { /* silent: next period retries */ }
            jobFinished(params, false)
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
        CookieManager.getInstance().getCookie("$ORIGIN/")?.takeIf { it.isNotBlank() }
    } catch (_: Exception) { null }

    private fun poll() {
        if (!canPost(this)) return
        val cookie = sessionCookie() ?: return           // not signed in: stay silent
        val connection = URL(ENDPOINT).openConnection() as HttpURLConnection
        try {
            connection.requestMethod = "POST"
            connection.connectTimeout = 10_000
            connection.readTimeout = 15_000
            connection.instanceFollowRedirects = false
            connection.doOutput = true
            connection.setRequestProperty("Cookie", cookie)
            connection.setRequestProperty("Origin", ORIGIN)
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write("{\"before\":null}".toByteArray(Charsets.UTF_8)) }
            if (connection.responseCode != 200) return
            val body = connection.inputStream.use { it.readBytes() }
            if (body.size > 262144) return
            val items = JSONObject(String(body, Charsets.UTF_8)).getJSONArray("items")
            val unread = ArrayList<String>()
            var critical = false
            for (i in 0 until items.length()) {
                val item = items.getJSONObject(i)
                if (!item.isNull("read_at")) continue
                val id = item.getString("event_id")
                unread.add(id)
                if (item.optString("severity") == "critical") critical = true
            }
            val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
            val seen = (prefs.getString(SEEN, "") ?: "").split('\n').filter { it.isNotEmpty() }
            val fresh = newIds(unread, seen)
            if (fresh.isEmpty()) return
            // Critical risk notices are never rate-limited or suppressed.
            post(fresh.size, critical)
            prefs.edit().putString(SEEN, remember(seen, fresh).joinToString("\n")).apply()
        } finally {
            connection.disconnect()
        }
    }

    private fun post(count: Int, critical: Boolean) {
        ensureChannels(this)
        val channel = if (critical) CHANNEL_CRITICAL else CHANNEL_INFO
        val openDesk = PendingIntent.getActivity(
            this, 0, Intent(this, SecureDeskActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        // Lock-screen text is intentionally generic: no symbols, amounts or message text.
        fun build(text: String): Notification.Builder {
            val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, channel) else Notification.Builder(this)
            return b.setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Green Bull")
                .setContentText(text).setAutoCancel(true).setContentIntent(openDesk)
        }
        val publicVersion = build("নতুন নোটিশ").build()
        val text = if (critical) "জরুরি নোটিশ আছে — অ্যাপ খুলে দেখুন" else "$count টি নতুন নোটিশ — অ্যাপ খুলে দেখুন"
        val notification = build(text).setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(publicVersion).build()
        getSystemService(NotificationManager::class.java).notify(if (critical) 2 else 1, notification)
    }
}
