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
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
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

    private fun allowed(uri: Uri): Boolean =
        uri.scheme == "https" && uri.encodedAuthority == authority && uri.userInfo == null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Consume the internal intent once; never persist the configuration in
        // saved-instance state, URLs, logs, clipboard or Android preferences.
        pendingDraft = intent.getStringExtra(DRAFT_EXTRA)?.takeIf { it.toByteArray(Charsets.UTF_8).size <= 132000 }
        setIntent(Intent())
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val controls = LinearLayout(this)
        controls.addView(Button(this).apply { text = "ফিরুন"; setOnClickListener { finish() } })
        controls.addView(Button(this).apply { text = "আবার লোড"; setOnClickListener {
            notice.text = ""; web.loadUrl(home)
        } })
        root.addView(controls)
        if (pendingDraft != null) root.addView(Button(this).apply {
            text = "Review Builder draft after sign-in"
            setOnClickListener { reviewDraft(this) }
        })
        notice = TextView(this)
        root.addView(notice)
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
                notice.text = "ডেস্কের TLS সার্টিফিকেট যাচাই হয়নি। সংযোগ বাতিল হয়েছে।"
            }
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame && notice.text.isEmpty()) notice.text = if (isVps(this@SecureDeskActivity)) {
                    "VPS ডেস্কে সংযোগ হয়নি। ইন্টারনেট দেখে আবার চেষ্টা করুন।"
                } else {
                    "HTTPS Desk (8443) unavailable. Termux service ও certificate পরীক্ষা করুন।"
                }
            }
        }
        root.addView(web, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)
        web.loadUrl(home)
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
                notice.text = "Review the strategy and save it to your signed-in Library."
            } else {
                button.isEnabled = true
                notice.text = when (status) {
                    "authentication_required" -> "Sign in, then press Review Builder draft."
                    "busy" -> "Review or discard the existing Library draft first."
                    else -> "Draft unavailable. Retry after loading the Secure Desk."
                }
            }
        }
    }

    override fun onDestroy() {
        pendingDraft = null
        if (::web.isInitialized) {
            web.stopLoading()
            (web.parent as? ViewGroup)?.removeView(web)
            web.destroy()
        }
        super.onDestroy()
    }
}
