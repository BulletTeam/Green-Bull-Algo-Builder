package app.greenbull.green_bull

import android.app.Activity
import android.content.Intent
import org.json.JSONTokener
import android.os.Bundle
import android.net.Uri
import android.view.ViewGroup
import android.webkit.WebResourceRequest
import android.webkit.WebResourceError
import android.webkit.WebResourceResponse
import java.io.ByteArrayInputStream
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.WebChromeClient
import android.webkit.JsResult
import android.webkit.JsPromptResult
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.webkit.WebSettings

class BuilderActivity : Activity() {
    private lateinit var web: WebView
    private lateinit var notice: TextView
    private val home = "http://127.0.0.1:8001/"

    private fun allowed(uri: Uri): Boolean =
        uri.scheme == "http" && uri.host == "127.0.0.1" &&
        uri.port == 8001 && uri.userInfo == null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.setBackgroundColor(android.graphics.Color.rgb(7, 20, 14))
        val controls = LinearLayout(this)
        val retry = Button(this).apply {
            text = "Retry"
            visibility = android.view.View.GONE
            setOnClickListener {
                notice.visibility = android.view.View.GONE
                visibility = android.view.View.GONE
                web.loadUrl(home)
            }
        }
        notice = TextView(this).apply {
            setTextColor(android.graphics.Color.WHITE)
            visibility = android.view.View.GONE
        }
        controls.addView(retry)
        controls.addView(Button(this).apply {
            text = "Secure Library"
            setOnClickListener { transferDraft() }
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        controls.addView(Button(this).apply {
            text = "Trading · Paper / Live"
            setOnClickListener {
                startActivity(Intent(this@BuilderActivity, SecureDeskActivity::class.java))
            }
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        web = WebView(this)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        }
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
                if (request.isForMainFrame && !allowed(request.url)) {
                    return WebResourceResponse("text/plain", "UTF-8",
                        ByteArrayInputStream("Navigation blocked".toByteArray()))
                }
                return null
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) {
                    showNotice("Termux-এ Builder (8001) চালিয়ে আবার লোড করুন।")
                    retry.visibility = android.view.View.VISIBLE
                }
            }
        }
        root.addView(web, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        root.addView(notice)
        root.addView(controls)
        setContentView(root)
        web.loadUrl(home)
    }

    private fun showNotice(message: String) {
        notice.text = message
        notice.visibility = android.view.View.VISIBLE
    }

    private fun transferDraft() {
        if (!::web.isInitialized || !allowed(Uri.parse(web.url ?: ""))) return
        // Native user gesture only. No addJavascriptInterface and no access
        // to any authenticated Desk cookie or account.
        web.evaluateJavascript("typeof builderLibraryDraft === 'function' ? builderLibraryDraft() : null") { encoded ->
            if (isFinishing || isDestroyed || !allowed(Uri.parse(web.url ?: ""))) return@evaluateJavascript
            val raw = try { JSONTokener(encoded ?: "null").nextValue() as? String } catch (_: Exception) { null }
            if (raw == null || raw.toByteArray(Charsets.UTF_8).size > 132000) {
                showNotice("Builder strategy unavailable or too large.")
                return@evaluateJavascript
            }
            android.app.AlertDialog.Builder(this)
                .setMessage("Review this strategy in the signed-in Secure Library? No run will start and nothing will be saved automatically.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Review") { _, _ ->
                    startActivity(Intent(this, SecureDeskActivity::class.java)
                        .putExtra(SecureDeskActivity.DRAFT_EXTRA, raw))
                }.show()
        }
    }

    override fun onDestroy() {
        if (::web.isInitialized) {
            web.stopLoading()
            (web.parent as? ViewGroup)?.removeView(web)
            web.destroy()
        }
        super.onDestroy()
    }
}
