package com.romtube.app

import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.support.v4.media.MediaMetadataCompat
import android.support.v4.media.session.MediaSessionCompat
import android.support.v4.media.session.PlaybackStateCompat
import androidx.core.app.NotificationCompat
import androidx.media.app.NotificationCompat as MediaNotif

class MediaPlaybackService : Service() {
    companion object {
        const val CHANNEL_ID = "romtube_media"
        const val NOTIF_ID = 1001
        const val ACTION_UPDATE = "ACTION_UPDATE"
        const val ACTION_TOGGLE = "ACTION_TOGGLE"
        const val ACTION_NEXT = "ACTION_NEXT"
        const val ACTION_PREV = "ACTION_PREV"
        @Volatile var isRunning = false
        @Volatile var onControl: ((String) -> Unit)? = null
    }

    private lateinit var mediaSession: MediaSessionCompat
    private lateinit var notifManager: NotificationManager

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        notifManager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(CHANNEL_ID, "RomTube Player", NotificationManager.IMPORTANCE_LOW)
            ch.setShowBadge(false)
            notifManager.createNotificationChannel(ch)
        }
        mediaSession = MediaSessionCompat(this, "RomTubeSession").apply {
            setCallback(object : MediaSessionCompat.Callback() {
                override fun onPlay() { onControl?.invoke("play") }
                override fun onPause() { onControl?.invoke("pause") }
                override fun onSkipToNext() { onControl?.invoke("next") }
                override fun onSkipToPrevious() { onControl?.invoke("prev") }
            })
            isActive = true
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_TOGGLE -> onControl?.invoke("toggle")
            ACTION_NEXT -> onControl?.invoke("next")
            ACTION_PREV -> onControl?.invoke("prev")
            ACTION_UPDATE -> {
                val title = intent.getStringExtra("title") ?: "RomTube"
                val artist = intent.getStringExtra("artist") ?: "Playing in background"
                val playing = intent.getBooleanExtra("playing", false)
                showNotification(title, artist, playing)
            }
        }
        return START_NOT_STICKY
    }

    private fun actionIntent(action: String, code: Int): PendingIntent {
        val i = Intent(this, MediaPlaybackService::class.java).apply { this.action = action }
        return PendingIntent.getService(this, code, i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    private fun showNotification(title: String, artist: String, playing: Boolean) {
        val state = if (playing) PlaybackStateCompat.STATE_PLAYING else PlaybackStateCompat.STATE_PAUSED
        val actions = PlaybackStateCompat.ACTION_PLAY or PlaybackStateCompat.ACTION_PAUSE or
                PlaybackStateCompat.ACTION_PLAY_PAUSE or PlaybackStateCompat.ACTION_SKIP_TO_NEXT or
                PlaybackStateCompat.ACTION_SKIP_TO_PREVIOUS
        mediaSession.setPlaybackState(PlaybackStateCompat.Builder().setActions(actions).setState(state, -1L, 1f).build())
        mediaSession.setMetadata(
            MediaMetadataCompat.Builder()
                .putString(MediaMetadataCompat.METADATA_KEY_TITLE, title)
                .putString(MediaMetadataCompat.METADATA_KEY_ARTIST, artist)
                .build()
        )
        val openIntent = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val playPauseIcon = if (playing) android.R.drawable.ic_media_pause else android.R.drawable.ic_media_play
        val playPauseText = if (playing) "Pause" else "Play"

        val notif = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_media_play)
            .setContentTitle(title)
            .setContentText(artist)
            .setContentIntent(openIntent)
            .setOngoing(playing)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .addAction(android.R.drawable.ic_media_previous, "Prev", actionIntent(ACTION_PREV, 1))
            .addAction(playPauseIcon, playPauseText, actionIntent(ACTION_TOGGLE, 2))
            .addAction(android.R.drawable.ic_media_next, "Next", actionIntent(ACTION_NEXT, 3))
            .setStyle(MediaNotif.MediaStyle().setMediaSession(mediaSession.sessionToken).setShowActionsInCompactView(0, 1, 2))
            .build()

        if (playing) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
            } else {
                startForeground(NOTIF_ID, notif)
            }
        } else {
            stopForeground(STOP_FOREGROUND_DETACH)
            notifManager.notify(NOTIF_ID, notif)
        }
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        stopSelf()
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        isRunning = false
        mediaSession.release()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
