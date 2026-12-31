package app.greenbull.green_bull

import android.app.Activity
import android.content.Context
import android.content.Intent
import org.json.JSONObject
import org.json.JSONTokener
import android.os.Bundle
import android.net.Uri
import android.net.http.SslError
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.SslErrorHandler
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.WebChromeClient
import android.webkit.JsResult
import android.webkit.JsPromptResult
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.util.Base64
import android.webkit.URLUtil
import java.util.UUID
import java.io.ByteArrayInputStream

/** Fixed authenticated HTTPS origin; never bypass Android TLS verification. */
class SecureDeskActivity : Activity() {
    private lateinit var web: WebView
    private lateinit var notice: TextView
    private val home by lazy { "${origin(this)}/" }
    private val authority by lazy { requireNotNull(Uri.parse(home).encodedAuthority) }
    companion object {
        const val DRAFT_EXTRA = "app.greenbull.strategy_draft"
        private const val LOCAL_ORIGIN = "https://127.0.0.1:8443"
        // The signed build supplies this value. Intents, local preferences and
        // navigation never get to choose a different server for sign-in.
        fun origin(context: Context): String = context.getString(R.string.gb_private_desk_origin)
        fun isVps(context: Context): Boolean = origin(context) != LOCAL_ORIGIN
    }
    private var pendingDraft: String? = null
    // Only one explicit user export may be outstanding. No JavascriptInterface,
    // arbitrary URLs, storage permission or external network request.
    private var exportToken: String? = null
    private var pendingExport: ByteArray? = null
    private val maxExportBytes = 8 * 1024 * 1024
    private val saveExportRequest = 8421
    private val exportTypes = mapOf(
        "application/json" to ".json", "text/csv" to ".csv", "text/plain" to ".txt",
        "image/png" to ".png", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" to ".xlsx"
    )

    private fun allowed(uri: Uri): Boolean =
        uri.scheme == "https" && uri.encodedAuthority == authority && uri.userInfo == null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Consume the internal intent once; never persist the configuration in
        // saved-instance state, URLs, logs, clipboard or Android preferences.
        pendingDraft = intent.getStringExtra(DRAFT_EXTRA)?.takeIf { it.toByteArray(Charsets.UTF_8).size <= 132000 }
        setIntent(Intent())
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.setBackgroundColor(android.graphics.Color.rgb(7, 20, 14))
        // The authenticated web UI owns navigation. Native recovery controls
        // occupy space only on errors, never above a healthy dashboard.
        notice = TextView(this).apply {
            setTextColor(android.graphics.Color.WHITE)
            visibility = android.view.View.GONE
        }
        val retry = Button(this).apply {
            text = "Retry secure connection"
            visibility = android.view.View.GONE
            setOnClickListener {
                notice.text = ""
                notice.visibility = android.view.View.GONE
                visibility = android.view.View.GONE
                web.loadUrl(home)
            }
        }
        root.addView(notice)
        root.addView(retry)
        if (pendingDraft != null) root.addView(Button(this).apply {
            text = "Review Builder draft after sign-in"
            setOnClickListener { reviewDraft(this) }
        })
        web = WebView(this)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            cacheMode = WebSettings.LOAD_NO_CACHE
        }
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false)
        // Without a Chrome client WebView silently rejects confirm()/prompt().
        // Use Android's real user dialogs, never auto-approve a mutation.
        web.webChromeClient = object : WebChromeClient() {
            override fun onJsConfirm(view: WebView, url: String, message: String, result: JsResult): Boolean {
                if (isFinishing || isDestroyed || !allowed(Uri.parse(url))) {
                    result.cancel()
                    return true
                }
                return false
            }

            override fun onJsPrompt(view: WebView, url: String, message: String,
                                    defaultValue: String, result: JsPromptResult): Boolean {
                if (isFinishing || isDestroyed || !allowed(Uri.parse(url))) {
                    result.cancel()
                    return true
                }
                return false
            }

            override fun onJsAlert(view: WebView, url: String, message: String, result: JsResult): Boolean {
                if (isFinishing || isDestroyed || !allowed(Uri.parse(url))) {
                    result.cancel()
                    return true
                }
                return false
            }
        }
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
                !allowed(request.url)
            @Suppress("DEPRECATION")
            override fun shouldOverrideUrlLoading(view: WebView, url: String): Boolean =
                !allowed(Uri.parse(url))
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                if (!allowed(request.url)) return WebResourceResponse("text/plain", "UTF-8",
                    ByteArrayInputStream("Origin blocked".toByteArray()))
                return null
            }
            override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, error: SslError) {
                handler.cancel()
                showNotice("ডেস্কের TLS সার্টিফিকেট যাচাই হয়নি। সংযোগ বাতিল হয়েছে।")
                retry.visibility = android.view.View.VISIBLE
            }
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame && notice.text.isEmpty()) {
                    showNotice(if (isVps(this@SecureDeskActivity)) {
                        "VPS ডেস্কে সংযোগ হয়নি। ইন্টারনেট দেখে আবার চেষ্টা করুন।"
                    } else {
                        "HTTPS Desk (8443) unavailable. Termux service ও certificate পরীক্ষা করুন।"
                    })
                    retry.visibility = android.view.View.VISIBLE
                }
            }
        }
        web.setDownloadListener { url, _, disposition, _, _ ->
            readDeskExport(url, disposition)
        }
        root.addView(web, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)
        web.loadUrl(home)
    }

    private fun readDeskExport(url: String?, disposition: String?) {
        if (exportToken != null || pendingExport != null) {
            showNotice("Finish or cancel the current export first.")
            return
        }
        val deskUrl = web.url ?: ""
        val origin = origin(this)
        if (url == null || !url.startsWith("blob:$origin/") || !allowed(Uri.parse(deskUrl))) {
            showNotice("Only a generated export from the signed-in Desk may be saved.")
            return
        }
        val token = "gbExport_" + UUID.randomUUID().toString().replace("-", "")
        exportToken = token
        // Fetch only the existing same-origin blob while its URL is valid;
        // FileReader returns exact bytes (no CSV/JSON text transcoding).
        val readScript = """
            (() => {
                const key = ${JSONObject.quote(token)};
                const url = ${JSONObject.quote(url)};
                const origin = ${JSONObject.quote(origin)};
                if (location.origin !== origin || !url.startsWith('blob:' + origin + '/')) return;
                window[key] = {state: 'waiting'};
                fetch(url).then(response => {
                    if (!response.ok) throw Error('download');
                    return response.blob();
                }).then(blob => {
                    const mime = blob.type.split(';')[0].toLowerCase();
                    if (!['application/json', 'text/csv', 'text/plain', 'image/png', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'].includes(mime) ||
                        blob.size < 1 || blob.size > $maxExportBytes) throw Error('format or size');
                    const reader = new FileReader();
                    reader.onerror = () => { window[key] = {state:'failed'}; };
                    reader.onload = () => {
                        const value = String(reader.result);
                        window[key] = {state:'ready', mime, size:blob.size, bytes:value.slice(value.indexOf(',')+1)};
                    };
                    reader.readAsDataURL(blob);
                }).catch(() => { window[key] = {state:'failed'}; });
            })()
        """.trimIndent()
        web.evaluateJavascript(readScript) { pollDeskExport(token, deskUrl, disposition, 0) }
    }

    private fun pollDeskExport(token: String, deskUrl: String, disposition: String?, attempt: Int) {
        if (isFinishing || isDestroyed || exportToken != token) return
        if (web.url != deskUrl || attempt >= 100) {
            finishDeskExport(token, "Export unavailable or too large. Open the report and retry.")
            return
        }
        val key = JSONObject.quote(token)
        web.evaluateJavascript("JSON.stringify(window[$key] || {state:'waiting'}, (k,v)=>k==='bytes'?undefined:v)") { encoded ->
            if (isFinishing || isDestroyed || exportToken != token) return@evaluateJavascript
            val result = try { JSONObject(JSONTokener(encoded ?: "null").nextValue() as String) } catch (_: Exception) { null }
            when (result?.optString("state")) {
                "ready" -> {
                    val mime = result.optString("mime")
                    val size = result.optInt("size")
                    if (mime !in exportTypes || size !in 1..maxExportBytes) {
                        finishDeskExport(token, "Unsupported Desk export format or size.")
                    } else {
                        // Keep each WebView callback bounded instead of transferring a large
                        // Base64 result through a single native callback.
                        readExportChunk(token, deskUrl, disposition, mime, size, StringBuilder(), 0)
                    }
                }
                "failed" -> finishDeskExport(token, "Export unavailable or exceeds the 8 MB limit.")
                else -> web.postDelayed({ pollDeskExport(token, deskUrl, disposition, attempt + 1) }, 100)
            }
        }
    }

    private fun readExportChunk(token: String, deskUrl: String, disposition: String?, mime: String,
                                size: Int, data: StringBuilder, offset: Int) {
        if (isFinishing || isDestroyed || exportToken != token) return
        if (web.url != deskUrl) {
            finishDeskExport(token, "Desk changed before export completed.")
            return
        }
        val key = JSONObject.quote(token)
        val encodedSize = ((size + 2) / 3) * 4
        val end = minOf(offset + 65536, encodedSize)
        web.evaluateJavascript("window[$key]?.bytes?.slice($offset,$end) || ''") { encoded ->
            if (isFinishing || isDestroyed || exportToken != token) return@evaluateJavascript
            val chunk = try { JSONTokener(encoded ?: "null").nextValue() as? String } catch (_: Exception) { null }
            if (chunk == null || chunk.length != end - offset) {
                finishDeskExport(token, "Export data unavailable. Retry from the Desk.")
                return@evaluateJavascript
            }
            data.append(chunk)
            if (end < encodedSize) {
                readExportChunk(token, deskUrl, disposition, mime, size, data, end)
            } else {
                val bytes = try { Base64.decode(data.toString(), Base64.DEFAULT) } catch (_: Exception) { null }
                if (bytes == null || bytes.size != size || web.url != deskUrl) {
                    finishDeskExport(token, "Export data invalid. Retry from the Desk.")
                    return@evaluateJavascript
                }
                finishDeskExport(token)
                val extension = exportTypes.getValue(mime)
                val suggested = URLUtil.guessFileName(origin(this) + "/greenbull-export", disposition, mime)
                    .replace(Regex("[^A-Za-z0-9._-]"), "_").take(100).trim('.', '_')
                val filename = if (suggested.endsWith(extension, ignoreCase = true)) suggested
                    else "greenbull-export$extension"
                pendingExport = bytes
                try {
                    startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = mime
                        putExtra(Intent.EXTRA_TITLE, filename)
                    }, saveExportRequest)
                } catch (_: Exception) {
                    pendingExport = null
                    showNotice("No Android document saver is available.")
                }
            }
        }
    }

    private fun finishDeskExport(token: String, message: String? = null) {
        if (exportToken != token) return
        exportToken = null
        web.evaluateJavascript("delete window[${JSONObject.quote(token)}]", null)
        if (message != null) showNotice(message)
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, result: Intent?) {
        super.onActivityResult(requestCode, resultCode, result)
        if (requestCode != saveExportRequest) return
        val bytes = pendingExport
        pendingExport = null
        if (resultCode != RESULT_OK) return
        if (bytes == null) {
            // Activity recreation/process death drops in-memory exports by design.
            showNotice("Export interrupted. Retry from the Desk; the selected document may be empty.")
            return
        }
        val uri = result?.data
        try {
            require(uri?.scheme == "content")
            val stream = requireNotNull(contentResolver.openOutputStream(requireNotNull(uri), "w"))
            stream.use { it.write(bytes) }
            showNotice("Desk export saved.")
        } catch (_: Exception) {
            showNotice("Desk export could not be saved.")
        }
    }

    private fun showNotice(message: String) {
        notice.text = message
        notice.visibility = android.view.View.VISIBLE
    }

    private fun reviewDraft(button: Button) {
        val raw = pendingDraft ?: return
        if (!::web.isInitialized || !allowed(Uri.parse(web.url ?: ""))) return
        button.isEnabled = false
        // JSON-quote the entire string. Do not concatenate untrusted script.
        web.evaluateJavascript("typeof stageBuilderDraft === 'function' ? stageBuilderDraft(" +
                JSONObject.quote(raw) + ") : 'unavailable'") { encoded ->
            if (isFinishing || isDestroyed) return@evaluateJavascript
            val status = try { JSONTokener(encoded ?: "null").nextValue() as? String } catch (_: Exception) { null }
            if (status == "staged") {
                pendingDraft = null
                button.visibility = android.view.View.GONE
                showNotice("Review the strategy and save it to your signed-in Library.")
            } else {
                button.isEnabled = true
                showNotice(when (status) {
                    "authentication_required" -> "Sign in, then press Review Builder draft."
                    "busy" -> "Review or discard the existing Library draft first."
                    else -> "Draft unavailable. Retry after loading the Secure Desk."
                })
            }
        }
    }

    override fun onDestroy() {
        pendingDraft = null
        pendingExport = null
        exportToken = null
        if (::web.isInitialized) {
            web.stopLoading()
            (web.parent as? ViewGroup)?.removeView(web)
            web.destroy()
        }
        super.onDestroy()
    }
}
