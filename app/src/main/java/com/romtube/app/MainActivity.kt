package com.romtube.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.view.View
import android.webkit.*
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.net.HttpURLConnection
import java.net.URL

class BackgroundWebView(context: Context) : WebView(context) {
    override fun onWindowVisibilityChanged(visibility: Int) {
        super.onWindowVisibilityChanged(View.VISIBLE)
    }
}

class MainActivity : AppCompatActivity() {
    private lateinit var webView: WebView

    private val mediaHookJs = """
        (function(){
          if(window.__romHook) return; window.__romHook = true;
          var active = null, handlers = {};
          if(navigator.mediaSession){
            var orig = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession);
            navigator.mediaSession.setActionHandler = function(a, fn){ handlers[a]=fn; try{orig(a,fn);}catch(e){} };
          }
          function send(playing){
            var t = document.title || 'RomTube', a = 'RomTube';
            try{
              var m = navigator.mediaSession && navigator.mediaSession.metadata;
              if(m){ if(m.title) t = m.title; if(m.artist) a = m.artist; }
            }catch(e){}
            try{ AndroidMedia.updateState(t, a, playing); }catch(e){}
          }
          ['play','playing','loadedmetadata'].forEach(function(ev){
            document.addEventListener(ev, function(e){
              if(e.target && (e.target.tagName==='AUDIO' || e.target.tagName==='VIDEO')){
                active = e.target;
                if(!active.paused) send(true);
                setTimeout(function(){ if(active && !active.paused) send(true); }, 1000);
              }
            }, true);
          });
          document.addEventListener('pause', function(e){
            if(e.target && (e.target.tagName==='AUDIO' || e.target.tagName==='VIDEO')){ active = e.target; send(false); }
          }, true);
          document.addEventListener('ended', function(e){
            if(e.target && (e.target.tagName==='AUDIO' || e.target.tagName==='VIDEO')) send(false);
          }, true);
          window.__romCtrl = function(act){
            var el = active || document.querySelector('audio,video');
            if(act==='toggle'){
              if(el){
                if(el.paused){ if(handlers.play) handlers.play(); else el.play(); }
                else { if(handlers.pause) handlers.pause(); else el.pause(); }
              }
              return;
            }
            if(act==='next'){ if(handlers.nexttrack){ handlers.nexttrack(); return; } }
            if(act==='prev'){ if(handlers.previoustrack){ handlers.previoustrack(); return; } }
            if(handlers[act]){ try{ handlers[act](); return; }catch(e){} }
            if(!el) return;
            if(act==='play') el.play();
            else if(act==='pause') el.pause();
            else if(act==='next') el.currentTime = (el.currentTime || 0) + 10;
            else if(act==='prev') el.currentTime = Math.max(0, (el.currentTime || 0) - 10);
          };
        })();
    """.trimIndent()

    inner class MediaBridge {
        @JavascriptInterface
        fun updateState(title: String, artist: String, playing: Boolean) {
            val i = Intent(this@MainActivity, MediaPlaybackService::class.java).apply {
                action = MediaPlaybackService.ACTION_UPDATE
                putExtra("title", title)
                putExtra("artist", artist)
                putExtra("playing", playing)
            }
            if (playing) {
                ContextCompat.startForegroundService(this@MainActivity, i)
            } else if (MediaPlaybackService.isRunning) {
                startService(i)
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
        }

        webView = BackgroundWebView(this)
        setContentView(webView)
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = true
            mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        }
        webView.addJavascriptInterface(MediaBridge(), "AndroidMedia")
        webView.webChromeClient = WebChromeClient()
        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                view?.evaluateJavascript(mediaHookJs, null)
            }
        }

        MediaPlaybackService.onControl = { act ->
            runOnUiThread { webView.evaluateJavascript("window.__romCtrl && window.__romCtrl('$act')", null) }
        }

        webView.loadData(
            "<html><body style='display:flex;align-items:center;justify-content:center;height:100vh;font-family:sans-serif;'><h3>RomTube Starting...</h3></body></html>",
            "text/html", "UTF-8"
        )

        Thread {
            try {
                if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
                val runner = Python.getInstance().getModule("server_runner")
                runner.callAttr("start_server", filesDir.absolutePath)
                var ready = false
                for (i in 1..60) {
                    val err = runner.callAttr("get_error").toString()
                    if (err.isNotEmpty()) {
                        runOnUiThread { webView.loadData("<pre>$err</pre>", "text/html", "UTF-8") }
                        return@Thread
                    }
                    try {
                        val c = URL("http://127.0.0.1:8000/").openConnection() as HttpURLConnection
                        c.connectTimeout = 500; c.readTimeout = 500
                        if (c.responseCode in 200..499) { ready = true; c.disconnect(); break }
                        c.disconnect()
                    } catch (_: Exception) {}
                    Thread.sleep(500)
                }
                runOnUiThread {
                    if (ready) webView.loadUrl("http://127.0.0.1:8000/")
                    else webView.loadData("<h3>Timeout — অ্যাপ বন্ধ করে আবার খুলুন</h3>", "text/html", "UTF-8")
                }
            } catch (e: Exception) {
                runOnUiThread { webView.loadData("<pre>${e.stackTraceToString()}</pre>", "text/html", "UTF-8") }
            }
        }.start()
    }

    override fun onDestroy() {
        if (isFinishing) {
            MediaPlaybackService.onControl = null
            stopService(Intent(this, MediaPlaybackService::class.java))
        }
        super.onDestroy()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (this::webView.isInitialized && webView.canGoBack()) webView.goBack() else super.onBackPressed()
    }
}
