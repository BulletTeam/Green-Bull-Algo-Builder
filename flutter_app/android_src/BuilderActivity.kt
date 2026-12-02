package app.greenbull.green_bull

import android.app.Activity
import android.os.Bundle
import android.net.Uri
import android.view.ViewGroup
import android.webkit.WebResourceRequest
import android.webkit.WebResourceError
import android.webkit.WebResourceResponse
import java.io.ByteArrayInputStream
import android.webkit.WebView
import android.webkit.WebViewClient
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
        val controls = LinearLayout(this)
        val close = Button(this).apply { text = "ফিরুন"; setOnClickListener { finish() } }
        val retry = Button(this).apply { text = "আবার লোড"; setOnClickListener {
            notice.text = ""
            web.loadUrl(home)
        } }
        controls.addView(close)
        controls.addView(retry)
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
                    notice.text = "Termux-এ Builder (8001) চালিয়ে আবার লোড করুন।"
                }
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
