package com.romtube.app

import android.annotation.SuppressLint
import android.os.Bundle
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.net.HttpURLConnection
import java.net.URL

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this)
        setContentView(webView)

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = true
            mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        }
        webView.webViewClient = WebViewClient()
        webView.webChromeClient = WebChromeClient()

        webView.loadData(
            """
            <html><body style="display:flex;flex-direction:column;align-items:center;justify-content:center;height:100vh;font-family:sans-serif;background:#fff;color:#111;margin:0;">
              <h2 style="margin:0 0 8px;">RomTube</h2>
              <p style="color:#666;font-size:14px;">Starting local server...</p>
            </body></html>
            """.trimIndent(),
            "text/html",
            "UTF-8"
        )

        Thread {
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }
                val py = Python.getInstance()
                val runner = py.getModule("server_runner")
                runner.callAttr("start_server", filesDir.absolutePath)

                var ready = false
                for (i in 1..60) {
                    val pyErr = runner.callAttr("get_error").toString()
                    if (pyErr.isNotEmpty()) {
                        runOnUiThread {
                            webView.loadData(
                                "<html><body style='font-family:monospace;padding:16px;font-size:12px;'><h3>Python Error</h3><pre>$pyErr</pre></body></html>",
                                "text/html",
                                "UTF-8"
                            )
                        }
                        return@Thread
                    }
                    try {
                        val conn = URL("http://127.0.0.1:8000/").openConnection() as HttpURLConnection
                        conn.connectTimeout = 500
                        conn.readTimeout = 500
                        conn.requestMethod = "GET"
                        if (conn.responseCode in 200..499) {
                            ready = true
                            conn.disconnect()
                            break
                        }
                        conn.disconnect()
                    } catch (_: Exception) {}
                    Thread.sleep(500)
                }

                runOnUiThread {
                    if (ready) {
                        webView.loadUrl("http://127.0.0.1:8000/")
                    } else {
                        webView.loadData(
                            "<html><body style='font-family:sans-serif;padding:20px;'><h3>Timeout</h3><p>Server চালু হতে দেরি হচ্ছে। অ্যাপটি বন্ধ করে আবার খুলুন।</p></body></html>",
                            "text/html",
                            "UTF-8"
                        )
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    webView.loadData(
                        "<html><body style='font-family:monospace;padding:16px;'><h3>App Error</h3><pre>${e.stackTraceToString()}</pre></body></html>",
                        "text/html",
                        "UTF-8"
                    )
                }
            }
        }.start()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (this::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }
}
