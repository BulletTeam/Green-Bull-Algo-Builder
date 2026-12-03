package app.greenbull.green_bull

import android.app.Activity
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
    private val home = "https://127.0.0.1:8443/"

    private fun allowed(uri: Uri): Boolean =
        uri.scheme == "https" && uri.host == "127.0.0.1" &&
            uri.port == 8443 && uri.userInfo == null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val controls = LinearLayout(this)
        controls.addView(Button(this).apply { text = "ফিরুন"; setOnClickListener { finish() } })
        controls.addView(Button(this).apply { text = "আবার লোড"; setOnClickListener {
            notice.text = ""; web.loadUrl(home)
        } })
        root.addView(controls)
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
                notice.text = "TLS certificate যাচাই হয়নি। সঠিক certificate ও trusted CA দিয়ে HTTPS Desk চালু করুন।"
            }
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) notice.text = "HTTPS Desk (8443) unavailable. Termux service ও certificate পরীক্ষা করুন।"
            }
        }
        root.addView(web, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)
        web.loadUrl(home)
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
