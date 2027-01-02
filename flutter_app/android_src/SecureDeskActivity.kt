package app.greenbull.green_bull

import android.app.Activity
import android.content.Context
import android.content.Intent
import org.json.JSONObject
import org.json.JSONTokener
import android.os.Bundle
import android.os.Build
import android.os.CancellationSignal
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.webkit.ValueCallback
import java.util.Locale
import java.security.MessageDigest
import android.graphics.Bitmap
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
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
    private val home by lazy { origin(this) + if (isVps(this)) "/quant-lab" else "/" }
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
    // Do not reopen a previous top-level document (including a prior sign-in).
    // The same-document Desk page history contains opaque page keys only.
    private var documentHistoryFloor = -1
    private var mainFrameFailed = false
    private var tlsFailure = false
    private var backCallback: OnBackInvokedCallback? = null
    // Only one explicit user export may be outstanding. No JavascriptInterface,
    // arbitrary URLs, storage permission or external network request.
    private var exportToken: String? = null
    private var pendingExport: ByteArray? = null
    private val maxExportBytes = 8 * 1024 * 1024
    private val saveExportRequest = 8421
    private val openDocumentRequest = 8422
    private val extensionMime = mapOf(
        "json" to "application/json", "xlsx" to "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "txt" to "text/plain", "csv" to "text/csv", "pdf" to "application/pdf",
        "png" to "image/png", "jpg" to "image/jpeg", "jpeg" to "image/jpeg"
    )
    private data class ImportPolicy(val mimeTypes: Set<String>, val maxBytes: Int)
    private data class FileChooserRequest(
        val callback: ValueCallback<Array<Uri>>, val pageUrl: String, val historyIndex: Int,
        val policy: ImportPolicy, val cancellation: CancellationSignal = CancellationSignal()
    )
    private var pendingFileChooser: FileChooserRequest? = null
    // A canceled callback must not let an old Android picker result satisfy a
    // newer callback. Hold the request-code slot until the picker returns.
    private var fileChooserInFlight = false
    private data class NotebookExport(val filename: String, val mime: String, val size: Int, val sha256: String)
    private fun notebookExport(meta: JSONObject, mime: String, size: Int): NotebookExport? {
        val filename = meta.optString("filename")
        val digest = meta.optString("sha256")
        if (meta.optBoolean("download_only") != true ||
            !meta.optString("attachment_id").matches(Regex("[a-f0-9-]{36}")) ||
            meta.optString("content_type") != mime || meta.optInt("size_bytes") != size ||
            size !in 1..262144 || filename.length !in 1..120 || filename != filename.trim() ||
            filename.contains('/') || filename.contains('\\') || filename.any { Character.isISOControl(it) || Character.isIdentifierIgnorable(it) } ||
            extensionMime[filename.substringAfterLast('.', "").lowercase(Locale.ROOT)] != mime ||
            mime !in setOf("text/plain", "text/csv", "application/pdf", "image/png", "image/jpeg") ||
            !digest.matches(Regex("[a-f0-9]{64}"))) return null
        return NotebookExport(filename, mime, size, digest)
    }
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
                documentHistoryFloor = -1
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
            override fun onShowFileChooser(view: WebView, filePathCallback: ValueCallback<Array<Uri>>,
                                           fileChooserParams: WebChromeClient.FileChooserParams): Boolean {
                val currentUrl = view.url
                val policy = importPolicy(fileChooserParams.acceptTypes)
                if (view !== web || isFinishing || isDestroyed || mainFrameFailed ||
                    currentUrl == null || !allowed(Uri.parse(currentUrl)) ||
                    fileChooserParams.mode != WebChromeClient.FileChooserParams.MODE_OPEN ||
                    fileChooserParams.isCaptureEnabled || policy == null ||
                    pendingFileChooser != null || fileChooserInFlight ||
                    exportToken != null || pendingExport != null) {
                    filePathCallback.onReceiveValue(null)
                    return true
                }
                val request = FileChooserRequest(filePathCallback, currentUrl,
                    view.copyBackForwardList().currentIndex, policy)
                pendingFileChooser = request
                fileChooserInFlight = true
                // Android's own picker requires the user to choose one file.
                // Never launch camera/capture, an arbitrary Intent, or grant
                // access to an entire directory.
                try {
                    startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = policy.mimeTypes.singleOrNull() ?: "*/*"
                        putExtra(Intent.EXTRA_MIME_TYPES, policy.mimeTypes.toTypedArray())
                        putExtra(Intent.EXTRA_ALLOW_MULTIPLE, false)
                        putExtra(Intent.EXTRA_LOCAL_ONLY, true)
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }, openDocumentRequest)
                } catch (_: Exception) {
                    fileChooserInFlight = false
                    cancelFileChooser()
                    showNotice("No Android document picker is available.")
                }
                return true
            }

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
            override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
                cancelFileChooser()
                documentHistoryFloor = -1
                mainFrameFailed = false
                tlsFailure = false
                if (retry.visibility == android.view.View.VISIBLE) {
                    notice.text = ""
                    notice.visibility = android.view.View.GONE
                    retry.visibility = android.view.View.GONE
                }
            }

            override fun onPageCommitVisible(view: WebView, url: String) {
                if (!mainFrameFailed && allowed(Uri.parse(url)) && view.url == url) {
                    documentHistoryFloor = view.copyBackForwardList().currentIndex
                }
            }

            override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
                pendingFileChooser?.let {
                    if (!currentFileChooser(it)) cancelFileChooser()
                }
            }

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
                cancelFileChooser()
                tlsFailure = true
                mainFrameFailed = true
                documentHistoryFloor = -1
                showNotice("ডেস্কের TLS সার্টিফিকেট যাচাই হয়নি। সংযোগ বাতিল হয়েছে।")
                retry.visibility = android.view.View.VISIBLE
            }
            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (!request.isForMainFrame) return
                cancelFileChooser()
                mainFrameFailed = true
                documentHistoryFloor = -1
                // Preserve the specific TLS failure, not an unrelated previous
                // export or draft status.
                if (!tlsFailure) {
                    showNotice(if (isVps(this@SecureDeskActivity)) {
                        "VPS ডেস্কে সংযোগ হয়নি। ইন্টারনেট দেখে আবার চেষ্টা করুন।"
                    } else {
                        "HTTPS Desk (8443) unavailable. Termux service ও certificate পরীক্ষা করুন।"
                    })
                }
                retry.visibility = android.view.View.VISIBLE
            }

            override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
                if (!request.isForMainFrame) return
                cancelFileChooser()
                mainFrameFailed = true
                documentHistoryFloor = -1
                if (!tlsFailure) {
                    showNotice("Secure Desk HTTP ${response.statusCode}. সংযোগ যাচাই করে আবার চেষ্টা করুন।")
                }
                retry.visibility = android.view.View.VISIBLE
            }
        }
        web.setDownloadListener { url, _, disposition, _, _ ->
            readDeskExport(url, disposition)
        }
        root.addView(web, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        setContentView(root)
        if (Build.VERSION.SDK_INT >= 33) {
            backCallback = OnBackInvokedCallback { navigateBack() }.also {
                onBackInvokedDispatcher.registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, it)
            }
        }
        web.loadUrl(home)
    }

    private fun navigateBack() {
        cancelFileChooser()
        if (::web.isInitialized && !isFinishing && !isDestroyed) {
            val history = web.copyBackForwardList()
            val index = history.currentIndex
            val currentUrl = web.url
            if (documentHistoryFloor >= 0 && index > documentHistoryFloor &&
                currentUrl != null && allowed(Uri.parse(currentUrl)) &&
                history.currentItem?.url == currentUrl) {
                val previousUrl = history.getItemAtIndex(index - 1)?.url
                // Quant page history leaves the URL unchanged. No redirect,
                // old login document, or external URL can be traversed.
                if (previousUrl == currentUrl && web.canGoBack()) {
                    web.goBack()
                    return
                }
            }
        }
        finish()
    }

    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        navigateBack()
    }

    private fun importPolicy(acceptTypes: Array<out String>?): ImportPolicy? {
        val accepted = acceptTypes.orEmpty().flatMap { it.split(',') }.map { it.trim().lowercase(Locale.ROOT) }
            .filter { it.isNotEmpty() }
        if (accepted.isEmpty()) return null
        val types = accepted.map {
            when {
                it.startsWith(".") -> extensionMime[it.removePrefix(".")] ?: return null
                it in extensionMime.values -> it
                else -> return null
            }
        }.toSet()
        // Match only profiles in the current Desk UI. JSON scanner patterns
        // have an even smaller 8 KiB browser validation limit. No wildcard
        // input or unknown type is admitted.
        val maxBytes = when (types) {
            setOf("image/png", "image/jpeg") -> 5 * 1024 * 1024
            setOf("application/json") -> 16 * 1024
            setOf("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet") -> 32 * 1024
            setOf("text/plain", "text/csv", "application/pdf", "image/png", "image/jpeg") -> 256 * 1024
            else -> return null
        }
        return ImportPolicy(types, maxBytes)
    }

    private fun cancelFileChooser() {
        val request = pendingFileChooser ?: return
        pendingFileChooser = null
        request.cancellation.cancel()
        request.callback.onReceiveValue(null)
    }

    private fun currentFileChooser(request: FileChooserRequest): Boolean =
        pendingFileChooser === request && !isFinishing && !isDestroyed &&
            !mainFrameFailed && web.url == request.pageUrl &&
            web.copyBackForwardList().currentIndex == request.historyIndex

    private fun validateSelectedDocument(uri: Uri, request: FileChooserRequest): Boolean {
        // System-selected, temporary read grant only. Neither an arbitrary
        // content provider URI nor an app/file/network path is accepted.
        if (uri.scheme != "content" || uri.authority.isNullOrBlank() || uri.userInfo != null ||
            uri.fragment != null || !DocumentsContract.isDocumentUri(this, uri)) return false
        val declaredType = contentResolver.getType(uri)?.lowercase(Locale.ROOT) ?: return false
        if (declaredType !in request.policy.mimeTypes) return false
        val declaredBytes = contentResolver.query(uri,
            arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE),
            null, null, null, request.cancellation)?.use { cursor ->
            if (!cursor.moveToFirst()) return false
            val nameIndex = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            val sizeIndex = cursor.getColumnIndex(OpenableColumns.SIZE)
            if (nameIndex < 0 || sizeIndex < 0 || cursor.isNull(nameIndex) || cursor.isNull(sizeIndex)) return false
            val name = cursor.getString(nameIndex)
            if (name.isNullOrBlank() || name.contains('/') || name.contains('\\') ||
                extensionMime[name.substringAfterLast('.', "").lowercase(Locale.ROOT)] != declaredType) return false
            cursor.getLong(sizeIndex)
        } ?: return false
        if (declaredBytes !in 1L..request.policy.maxBytes.toLong()) return false

        // Some providers report misleading size metadata. Verify at most
        // the allowed bytes + one, off the UI thread. No byte buffer survives
        // this check, no copy is saved, and the web input still validates its
        // own type/size/content before any use or upload.
        val asset = contentResolver.openAssetFileDescriptor(uri, "r", request.cancellation) ?: return false
        asset.use {
            it.createInputStream().use { input ->
                val block = ByteArray(8192)
                var actualBytes = 0L
                while (true) {
                    request.cancellation.throwIfCanceled()
                    val remaining = (request.policy.maxBytes.toLong() + 1 - actualBytes).toInt()
                    val count = input.read(block, 0, minOf(block.size, remaining))
                    if (count < 0) break
                    if (count == 0) return false
                    actualBytes += count
                    if (actualBytes > request.policy.maxBytes) return false
                }
                if (actualBytes != declaredBytes) return false
            }
        }
        return true
    }

    private fun receiveFileChooser(resultCode: Int, result: Intent?) {
        fileChooserInFlight = false
        val request = pendingFileChooser ?: return
        if (resultCode != RESULT_OK || result == null || !currentFileChooser(request)) {
            cancelFileChooser()
            return
        }
        val clip = result.clipData
        val dataUri = result.data
        val uri = if (clip == null) dataUri else {
            if (clip.itemCount != 1) null
            else clip.getItemAt(0).uri?.takeIf { dataUri == null || it == dataUri }
        }
        if (uri == null || (result.flags and Intent.FLAG_GRANT_READ_URI_PERMISSION) == 0) {
            cancelFileChooser()
            showNotice("Choose one supported document from Android's file picker.")
            return
        }
        // No unbounded provider read on the Activity thread. A stalled
        // selection is canceled after 20 seconds; stale worker results do
        // not reach a new page or a later chooser callback.
        web.postDelayed({
            if (pendingFileChooser === request) {
                cancelFileChooser()
                showNotice("Document validation timed out. Retry with a local file.")
            }
        }, 20000)
        Thread {
            val valid = try { validateSelectedDocument(uri, request) } catch (_: Exception) { false }
            runOnUiThread {
                if (pendingFileChooser !== request) return@runOnUiThread
                if (!valid || !currentFileChooser(request)) {
                    cancelFileChooser()
                    if (!isFinishing && !isDestroyed) showNotice("Unsupported, unreadable or oversized document.")
                } else {
                    pendingFileChooser = null
                    request.callback.onReceiveValue(arrayOf(uri))
                }
            }
        }.start()
    }

    private fun readDeskExport(url: String?, disposition: String?) {
        if (pendingFileChooser != null || fileChooserInFlight) {
            showNotice("Finish or cancel the current document selection first.")
            return
        }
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
                    const attachment = window.gbVerifiedNotebookExports instanceof Map ?
                        window.gbVerifiedNotebookExports.get(url) : null;
                    const regular = ['application/json', 'text/csv', 'text/plain', 'image/png', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'];
                    if (attachment) {
                        if (attachment.download_only !== true || attachment.content_type !== mime ||
                            attachment.size_bytes !== blob.size || blob.size < 1 || blob.size > 262144 ||
                            !['text/plain','text/csv','application/pdf','image/png','image/jpeg'].includes(mime)) throw Error('attachment format or size');
                    } else if (!regular.includes(mime) || blob.size < 1 || blob.size > $maxExportBytes) throw Error('format or size');
                    const reader = new FileReader();
                    reader.onerror = () => { window[key] = {state:'failed'}; };
                    reader.onload = () => {
                        const value = String(reader.result);
                        if (attachment && window.gbVerifiedNotebookExports?.get(url) !== attachment) {
                            window[key] = {state:'failed'}; return;
                        }
                        window[key] = {state:'ready', mime, size:blob.size, attachment:attachment || null,
                            attachmentUrl:attachment ? url : null, bytes:value.slice(value.indexOf(',')+1)};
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
        web.evaluateJavascript("(() => {const x=window[$key]; if(x?.attachment && window.gbVerifiedNotebookExports?.get(x.attachmentUrl)!==x.attachment) return JSON.stringify({state:'failed'}); return JSON.stringify(x || {state:'waiting'}, (k,v)=>k==='bytes'?undefined:v);})()") { encoded ->
            if (isFinishing || isDestroyed || exportToken != token) return@evaluateJavascript
            val result = try { JSONObject(JSONTokener(encoded ?: "null").nextValue() as String) } catch (_: Exception) { null }
            when (result?.optString("state")) {
                "ready" -> {
                    val mime = result.optString("mime")
                    val size = result.optInt("size")
                    val hasAttachment = result.has("attachment") && !result.isNull("attachment")
                    val attachment = result.optJSONObject("attachment")?.let { notebookExport(it, mime, size) }
                    if ((hasAttachment && attachment == null) ||
                        (!hasAttachment && mime !in exportTypes) || size !in 1..maxExportBytes) {
                        finishDeskExport(token, "Unsupported Desk export format or size.")
                    } else {
                        // Keep each WebView callback bounded instead of transferring a large
                        // Base64 result through a single native callback.
                        readExportChunk(token, deskUrl, disposition, mime, size, StringBuilder(), 0, attachment)
                    }
                }
                "failed" -> finishDeskExport(token, "Export unavailable or exceeds the 8 MB limit.")
                else -> web.postDelayed({ pollDeskExport(token, deskUrl, disposition, attempt + 1) }, 100)
            }
        }
    }

    private fun readExportChunk(token: String, deskUrl: String, disposition: String?, mime: String,
                                size: Int, data: StringBuilder, offset: Int, attachment: NotebookExport?) {
        if (isFinishing || isDestroyed || exportToken != token) return
        if (web.url != deskUrl) {
            finishDeskExport(token, "Desk changed before export completed.")
            return
        }
        val key = JSONObject.quote(token)
        val encodedSize = ((size + 2) / 3) * 4
        val end = minOf(offset + 65536, encodedSize)
        web.evaluateJavascript("(() => {const x=window[$key]; if(x?.attachment && window.gbVerifiedNotebookExports?.get(x.attachmentUrl)!==x.attachment) return ''; return x?.bytes?.slice($offset,$end) || '';})()") { encoded ->
            if (isFinishing || isDestroyed || exportToken != token) return@evaluateJavascript
            val chunk = try { JSONTokener(encoded ?: "null").nextValue() as? String } catch (_: Exception) { null }
            if (chunk == null || chunk.length != end - offset) {
                finishDeskExport(token, "Export data unavailable. Retry from the Desk.")
                return@evaluateJavascript
            }
            data.append(chunk)
            if (end < encodedSize) {
                readExportChunk(token, deskUrl, disposition, mime, size, data, end, attachment)
            } else {
                val bytes = try { Base64.decode(data.toString(), Base64.DEFAULT) } catch (_: Exception) { null }
                if (bytes == null || bytes.size != size || web.url != deskUrl) {
                    finishDeskExport(token, "Export data invalid. Retry from the Desk.")
                    return@evaluateJavascript
                }
                if (attachment != null) {
                    val actualHash = MessageDigest.getInstance("SHA-256").digest(bytes)
                        .joinToString("") { "%02x".format(it.toInt() and 0xff) }
                    if (actualHash != attachment.sha256) {
                        finishDeskExport(token, "Notebook attachment checksum mismatch.")
                        return@evaluateJavascript
                    }
                }
                finishDeskExport(token)
                val filename = attachment?.filename ?: run {
                    val extension = exportTypes.getValue(mime)
                    val suggested = URLUtil.guessFileName(origin(this) + "/greenbull-export", disposition, mime)
                        .replace(Regex("[^A-Za-z0-9._-]"), "_").take(100).trim('.', '_')
                    if (suggested.endsWith(extension, ignoreCase = true)) suggested else "greenbull-export$extension"
                }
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
        if (requestCode == openDocumentRequest) {
            receiveFileChooser(resultCode, result)
            return
        }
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
        cancelFileChooser()
        fileChooserInFlight = false
        if (Build.VERSION.SDK_INT >= 33) {
            backCallback?.let { onBackInvokedDispatcher.unregisterOnBackInvokedCallback(it) }
            backCallback = null
        }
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
