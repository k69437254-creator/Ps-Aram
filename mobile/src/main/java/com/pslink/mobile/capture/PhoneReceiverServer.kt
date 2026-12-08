// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile.capture

import com.pslink.core.PairingCode
import com.pslink.core.PairingAttemptLimiter
import com.pslink.core.OriginAllowlist
import com.pslink.core.ConnectionSlotLimiter
import com.pslink.core.SessionIds
import com.pslink.core.BoundedByteAccumulator
import com.pslink.core.SubtitlePacket
import com.pslink.core.PsLinkProtocol
import com.pslink.mobile.LiveGameTranslator
import com.metallic.chiaki.BuildConfig
import android.content.Context
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.call
import io.ktor.server.application.ApplicationCall
import io.ktor.server.request.receiveChannel
import io.ktor.server.response.respondText
import io.ktor.server.response.respondTextWriter
import io.ktor.server.routing.post
import io.ktor.server.routing.options
import io.ktor.server.application.install
import io.ktor.server.engine.ApplicationEngine
import io.ktor.server.engine.embeddedServer
import io.ktor.server.cio.CIO
import io.ktor.server.response.respond
import io.ktor.server.response.respondBytes
import io.ktor.server.routing.get
import io.ktor.server.routing.routing
import io.ktor.server.websocket.DefaultWebSocketServerSession
import io.ktor.server.websocket.WebSockets
import io.ktor.server.websocket.webSocket
import io.ktor.websocket.CloseReason
import io.ktor.websocket.Frame
import io.ktor.websocket.close
import io.ktor.websocket.readText
import io.ktor.utils.io.readAvailable
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.ClosedReceiveChannelException
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import org.json.JSONException
import java.io.File
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.URI
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Collections
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.coroutines.coroutineContext

private sealed class LimitedJsonBody {
    data class Parsed(val value: JSONObject) : LimitedJsonBody()
    object Invalid : LimitedJsonBody()
    object TooLarge : LimitedJsonBody()
}

private data class ActivePhoneSession(
    val sessionId: String,
    val slot: ConnectionSlotLimiter.Slot,
    val localWebReceiver: Boolean
)

private data class PendingBoundBroadcast(
    val payload: String,
    val targets: List<Pair<DefaultWebSocketServerSession, ActivePhoneSession>>
)

private data class GameTranslatorSseToken(
    val clientIp: String,
    val expiresAtMs: Long,
    val events: Channel<String>
)

private suspend fun ApplicationCall.respondWebReceiverAsset(
    assets: Map<String, ByteArray>,
    assetName: String,
    mimeType: String,
    injectBaseHref: Boolean = false
) {
    val bytes = assets[assetName]
    if (bytes == null) {
        respond(HttpStatusCode.NotFound)
        return
    }

    val body = if (injectBaseHref) {
        val html = String(bytes, Charsets.UTF_8)
        val page = if (html.contains("<base", ignoreCase = true)) {
            html
        } else {
            html.replaceFirst("<head>", "<head>\n<base href=\"/tv/\">")
        }
        if (!page.contains("<base href=\"/tv/\">")) {
            respond(HttpStatusCode.InternalServerError)
            return
        }
        page.toByteArray(Charsets.UTF_8)
    } else {
        bytes
    }

    response.headers.append(HttpHeaders.CacheControl, "no-store")
    respondBytes(body, ContentType.parse(mimeType))
}

/**
 * Phone-side PS Link receiver endpoint for the unified browser receiver and compatible TV clients.
 * WebSocket pairing and HLS HTTP files share the existing PS Link port.
 */
class PhoneReceiverServer(
    // PSLINK_GAMETRANSLATOR_HDMI_SSE_BRIDGE_V1
    pairingCode: String,
    private val hlsDirectory: File,
    allowedOrigins: String = "",
    publicBaseUrl: String = "",
    webReceiverAssets: Map<String, ByteArray> = emptyMap()
) {
    @Volatile private var webReceiverAssets: Map<String, ByteArray> = webReceiverAssets
    private val normalizedCode = requireNotNull(PairingCode.normalize(pairingCode)) {
        "Phone receiver pairing code must contain exactly six digits"
    }
    private val pairingAttempts = PairingAttemptLimiter()
    // Resolve the phone's current LAN address when checked, not only when
    // this server instance is constructed. Keep the initial address in the
    // configured allowlist so an already-open TV page can finish its session
    // after a DHCP address change.
    private val localReceiverOrigin: String?
        get() = localIpv4Address()?.let {
            "http://$it:${PsLinkProtocol.PORT}"
        }
    private val originAllowlist = OriginAllowlist(
        (allowedOrigins.split(',').map { it.trim() }.filter { it.isNotEmpty() } +
            listOfNotNull(localReceiverOrigin)).distinct().joinToString(",")
    )

    private fun isOriginAllowed(origin: String?): Boolean {
        return originAllowlist.allows(origin) ||
            (origin != null && origin == localReceiverOrigin)
    }
    private val configuredPublicBaseUrl = normalizePublicBaseUrl(publicBaseUrl)
    // Bearer token for HLS GET requests; the pairing code is never placed in media URLs.
    private val streamToken: String = run {
        val alphabet = "0123456789abcdef"
        val bytes = ByteArray(24)
        SecureRandom().nextBytes(bytes)
        buildString(bytes.size * 2) {
            bytes.forEach { byte ->
                val value = byte.toInt() and 0xff
                append(alphabet[value ushr 4])
                append(alphabet[value and 0x0f])
            }
        }
    }
    private val sessions = ConcurrentHashMap<DefaultWebSocketServerSession, ActivePhoneSession>()
    private val connectionLeases = ConcurrentHashMap<Job, ConnectionSlotLimiter.Slot>()
    private val sessionLock = Any()
    private val sessionSlots = ConnectionSlotLimiter(MAX_SESSIONS)
    private val connectionSlots = ConnectionSlotLimiter(MAX_CONNECTIONS)
    private val stopping = AtomicBoolean(true)
    private val streamAvailable = AtomicBoolean(false)
    private val subtitleHistoryLock = Any()
    private val subtitleHistory = mutableListOf<Pair<Long, String>>()
    private var subtitleSequence = 0L
    private var lastPublishedCaptionText = ""
    private var lastGameTranslatorSseTimestampNs = 0L
    private val gameTranslatorTokens = ConcurrentHashMap<String, GameTranslatorSseToken>()
    @Volatile private var gameTranslatorOcrActive = false
    @Volatile private var latestGameTranslatorSseEvent = "event: clear\ndata: {}\n\n"
    private var lastCaptionBroadcastTimestampNs = 0L
    private var engine: ApplicationEngine? = null
    @Volatile private var serverScope: CoroutineScope? = null
    @Volatile private var broadcastChannel: Channel<PendingBoundBroadcast>? = null
    private var broadcastWorker: Job? = null

    private suspend fun receiveLimitedJson(call: ApplicationCall, limitBytes: Int): LimitedJsonBody {
        val contentLength = call.request.headers[HttpHeaders.ContentLength]?.toLongOrNull()
        if (contentLength != null && contentLength > limitBytes) return LimitedJsonBody.TooLarge

        val channel = call.receiveChannel()
        val accumulator = BoundedByteAccumulator(limitBytes)
        val buffer = ByteArray(minOf(limitBytes + 1, 8 * 1024))
        var received = 0
        while (received <= limitBytes) {
            val readLimit = minOf(buffer.size, limitBytes + 1 - received)
            val count = channel.readAvailable(buffer, 0, readLimit)
            if (count < 0) break
            if (count == 0) continue
            received += count
            if (!accumulator.append(buffer, 0, count)) return LimitedJsonBody.TooLarge
        }

        val raw = accumulator.toByteArray() ?: return LimitedJsonBody.TooLarge
        return try {
            LimitedJsonBody.Parsed(JSONObject(String(raw, Charsets.UTF_8)))
        } catch (_: JSONException) {
            LimitedJsonBody.Invalid
        }
    }

    @Synchronized fun start() {
        if (engine != null) return
        stopping.set(false)
        lastCaptionBroadcastTimestampNs = 0L
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val channel = Channel<PendingBoundBroadcast>(Channel.UNLIMITED)
        broadcastChannel = channel
        serverScope = scope
        broadcastWorker = scope.launch {
            for (pending in channel) {
                coroutineScope {
                    pending.targets.map { (session, activeSession) ->
                        async {
                            try {
                                withTimeoutOrNull(2_000L) {
                                    val boundPayload = JSONObject(pending.payload)
                                        .put("sessionId", activeSession.sessionId)
                                        .toString()
                                    session.send(Frame.Text(boundPayload))
                                }
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (_: Exception) {
                                // A failed receiver must not block other sessions.
                            }
                        }
                    }.awaitAll()
                }
            }
        }
        try {
            engine = embeddedServer(CIO, host = "0.0.0.0", port = PsLinkProtocol.PORT) {
                install(WebSockets) {
                    maxFrameSize = MAX_CONTROL_FRAME_BYTES.toLong() + 1L
                    pingPeriodMillis = 25_000L
                    timeoutMillis = SESSION_IDLE_TIMEOUT_MS
                }
                routing {
                    // GameTranslator-derived HDMI overlay app bridge. The 6-digit code is
                    // exchanged in a bounded POST body for a random, IP-bound SSE token.
                    get("/hello") {
                        allowGameTranslatorCors(call)
                        call.respondText(
                            JSONObject()
                                .put("service", "GameTranslator")
                                .put("brand", "PS-Link")
                                .put("active", gameTranslatorOcrActive)
                                .put("protocol", "pslink-sse-v1")
                                .toString(),
                            ContentType.Application.Json,
                            HttpStatusCode.OK
                        )
                    }
                    options("/events-token") {
                        allowGameTranslatorCors(call)
                        call.respond(HttpStatusCode.NoContent)
                    }
                    post("/events-token") {
                        allowGameTranslatorCors(call)
                        val ip = call.request.local.remoteHost
                        val origin = call.request.headers["Origin"]
                        if (!isGameTranslatorOriginAllowed(origin)) {
                            pairingAttempts.recordFailure(ip, monotonicMillis())
                            call.respond(HttpStatusCode.Forbidden)
                            return@post
                        }
                        if (!pairingAttempts.isAllowed(ip, monotonicMillis())) {
                            call.respond(HttpStatusCode.TooManyRequests)
                            return@post
                        }
                        val body = receiveLimitedJson(call, 512)
                        if (body === LimitedJsonBody.TooLarge) {
                            pairingAttempts.recordFailure(ip, monotonicMillis())
                            call.respond(HttpStatusCode.PayloadTooLarge)
                            return@post
                        }
                        val request = (body as? LimitedJsonBody.Parsed)?.value
                        val supplied = request?.let { PairingCode.normalize(it.optString("code")) }
                        if (supplied == null || supplied != normalizedCode) {
                            pairingAttempts.recordFailure(ip, monotonicMillis())
                            call.respond(HttpStatusCode.Unauthorized)
                            return@post
                        }
                        // Keep one token per TV IP and cap total live TV clients. The map lock
                        // makes the quota check + insertion atomic under concurrent token requests.
                        val token = newGameTranslatorToken()
                        val eventChannel = Channel<String>(Channel.CONFLATED)
                        val tokenAccepted = synchronized(gameTranslatorTokens) {
                            pruneGameTranslatorTokens()
                            gameTranslatorTokens.entries.toList().forEach { (oldToken, oldValue) ->
                                if (oldValue.clientIp == ip && gameTranslatorTokens.remove(oldToken, oldValue)) {
                                    oldValue.events.close()
                                }
                            }
                            if (gameTranslatorTokens.size >= MAX_SESSIONS) {
                                false
                            } else {
                                gameTranslatorTokens[token] = GameTranslatorSseToken(
                                    clientIp = ip,
                                    expiresAtMs = monotonicMillis() + GAME_TRANSLATOR_TOKEN_TTL_MS,
                                    events = eventChannel
                                )
                                true
                            }
                        }
                        if (!tokenAccepted) {
                            eventChannel.close()
                            pairingAttempts.recordFailure(ip, monotonicMillis())
                            call.respond(HttpStatusCode.TooManyRequests)
                            return@post
                        }
                        pairingAttempts.recordSuccess(ip)
                        call.respondText(
                            JSONObject().put("token", token).put("expiresInSeconds", GAME_TRANSLATOR_TOKEN_TTL_MS / 1000L).toString(),
                            ContentType.Application.Json,
                            HttpStatusCode.OK
                        )
                    }
                    options("/events") {
                        allowGameTranslatorCors(call)
                        call.respond(HttpStatusCode.NoContent)
                    }
                    get("/events") {
                        allowGameTranslatorCors(call)
                        val tokenValue = call.request.queryParameters["token"].orEmpty()
                        if (!TOKEN_HEX.matches(tokenValue)) {
                            call.respond(HttpStatusCode.Unauthorized)
                            return@get
                        }
                        val token = gameTranslatorTokens[tokenValue]
                        val ip = call.request.local.remoteHost
                        if (token == null || token.clientIp != ip || token.expiresAtMs <= monotonicMillis()) {
                            gameTranslatorTokens.remove(tokenValue)?.events?.close()
                            call.respond(HttpStatusCode.Unauthorized)
                            return@get
                        }
                        call.response.headers.append(HttpHeaders.CacheControl, "no-cache, no-store, must-revalidate")
                        call.response.headers.append("X-Accel-Buffering", "no")
                        call.respondTextWriter(
                            contentType = ContentType.parse("text/event-stream; charset=utf-8"),
                            status = HttpStatusCode.OK
                        ) {
                            write("retry: 2500\n\n")
                            flush()
                            if (gameTranslatorOcrActive) token.events.trySend(latestGameTranslatorSseEvent)
                            while (token.expiresAtMs > monotonicMillis()) {
                                val next = withTimeoutOrNull(15_000L) { token.events.receiveCatching() }
                                if (next == null) {
                                    write(": keep-alive\n\n")
                                    flush()
                                } else if (next.isClosed) {
                                    break
                                } else {
                                    write(next.getOrThrow())
                                    flush()
                                }
                            }
                        }
                    }
                    // Phone-hosted Samsung/browser receiver. The page, WebSocket and HLS
                    // share one local HTTP origin, avoiding mixed-content WSS requirements.
                    get("/tv") {
                        call.respondWebReceiverAsset(
                            webReceiverAssets, "index.html", "text/html; charset=utf-8", true
                        )
                    }
                    get("/tv/") {
                        call.respondWebReceiverAsset(
                            webReceiverAssets, "index.html", "text/html; charset=utf-8", true
                        )
                    }
                    get("/tv/app.css") {
                        call.respondWebReceiverAsset(webReceiverAssets, "app.css", "text/css; charset=utf-8")
                    }
                    get("/tv/app.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "app.js", "application/javascript; charset=utf-8")
                    }
                    get("/tv/pslink-client.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "pslink-client.js", "application/javascript; charset=utf-8")
                    }
                    get("/tv/media-player.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "media-player.js", "application/javascript; charset=utf-8")
                    }
                    get("/tv/receiver-capabilities.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "receiver-capabilities.js", "application/javascript; charset=utf-8")
                    }
                    get("/tv/vendor/hls.min.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "vendor/hls.min.js", "application/javascript; charset=utf-8")
                    }
                    get("/shared/pslink-spatial-captions.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "shared/pslink-spatial-captions.js", "application/javascript; charset=utf-8")
                    }
                    get("/shared/tv-remote.js") {
                        call.respondWebReceiverAsset(webReceiverAssets, "shared/tv-remote.js", "application/javascript; charset=utf-8")
                    }

                    options("/hls/{token}/{name}") {
                        val origin = call.request.headers["Origin"]
                        if (origin != null && !isOriginAllowed(call.request.headers["Origin"])) {
                            call.respond(HttpStatusCode.Forbidden)
                            return@options
                        }
                        if (origin != null) {
                            call.response.headers.append(HttpHeaders.AccessControlAllowOrigin, origin)
                            call.response.headers.append(HttpHeaders.Vary, HttpHeaders.Origin)
                            call.response.headers.append(HttpHeaders.AccessControlAllowMethods, "GET, OPTIONS")
                        }
                        call.respond(HttpStatusCode.NoContent)
                    }
                    post("/receiver/roku/stream-url") {
                        val pairingSource = call.request.local.remoteHost
                        if (!isOriginAllowed(call.request.headers["Origin"])) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.Forbidden)
                            return@post
                        }
                        if (!pairingAttempts.isAllowed(pairingSource, monotonicMillis())) {
                            call.respond(HttpStatusCode.TooManyRequests)
                            return@post
                        }
                        val body = receiveLimitedJson(call, MAX_HTTP_BODY_BYTES)
                        if (body === LimitedJsonBody.TooLarge) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.PayloadTooLarge)
                            return@post
                        }
                        val request = (body as? LimitedJsonBody.Parsed)?.value
                        if (request == null) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.BadRequest)
                            return@post
                        }

                        val suppliedCode = PairingCode.normalize(
                            request.optString("code")
                        )

                        if (suppliedCode == null || suppliedCode != normalizedCode) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.Unauthorized)
                            return@post
                        }
                        pairingAttempts.recordSuccess(pairingSource)

                        if (!streamAvailable.get()) {
                            call.respond(HttpStatusCode.ServiceUnavailable)
                            return@post
                        }

                        val payload = streamUrlMessage()
                        if (payload == null) {
                            call.respond(HttpStatusCode.ServiceUnavailable)
                        } else {
                            call.respondText(
                                payload,
                                ContentType.Application.Json,
                                HttpStatusCode.OK
                            )
                        }
                    }

                    post("/receiver/roku/subtitle") {
                        val pairingSource = call.request.local.remoteHost
                        if (!isOriginAllowed(call.request.headers["Origin"])) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.Forbidden)
                            return@post
                        }
                        if (!pairingAttempts.isAllowed(pairingSource, monotonicMillis())) {
                            call.respond(HttpStatusCode.TooManyRequests)
                            return@post
                        }
                        val body = receiveLimitedJson(call, MAX_HTTP_BODY_BYTES)
                        if (body === LimitedJsonBody.TooLarge) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.PayloadTooLarge)
                            return@post
                        }
                        val request = (body as? LimitedJsonBody.Parsed)?.value
                        if (request == null) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.BadRequest)
                            return@post
                        }

                        val suppliedCode = PairingCode.normalize(
                            request.optString("code")
                        )

                        if (suppliedCode == null || suppliedCode != normalizedCode) {
                            pairingAttempts.recordFailure(pairingSource, monotonicMillis())
                            call.respond(HttpStatusCode.Unauthorized)
                            return@post
                        }
                        pairingAttempts.recordSuccess(pairingSource)

                        val after = request.optLong("after", 0L).coerceAtLeast(0L)

                        val snapshot = synchronized(subtitleHistoryLock) {
                            val oldest = subtitleHistory.firstOrNull()?.first
                                ?: (subtitleSequence + 1L)

                            val entries = subtitleHistory
                                .filter { it.first > after }
                                .take(50)

                            Triple(oldest, entries, subtitleSequence)
                        }

                        val items = org.json.JSONArray()

                        snapshot.second.forEach { entry ->
                            items.put(
                                JSONObject()
                                    .put("sequence", entry.first)
                                    .put("packet", JSONObject(entry.second))
                            )
                        }

                        val nextCursor = snapshot.second.lastOrNull()?.first ?: after

                        val response = JSONObject()
                            .put("items", items)
                            .put("nextCursor", nextCursor)
                            .put("oldestSequence", snapshot.first)
                            .put("latestSequence", snapshot.third)

                        call.respondText(
                            response.toString(),
                            ContentType.Application.Json,
                            HttpStatusCode.OK
                        )
                    }

                    get("/hls/{token}/index.m3u8") {
                        val origin = call.request.headers["Origin"]
                        if (!isOriginAllowed(call.request.headers["Origin"])) {
                            call.respond(HttpStatusCode.Forbidden)
                            return@get
                        }
                        if (!isValidStreamToken(call.parameters["token"])) {
                            call.respond(HttpStatusCode.NotFound)
                            return@get
                        }
                        val playlist = File(hlsDirectory, "index.m3u8")
                        if (!playlist.isFile) {
                            call.respond(HttpStatusCode.NotFound)
                        } else {
                            call.response.headers.append(
                                HttpHeaders.CacheControl,
                                "no-store, private"
                            )
                            call.response.headers.append(HttpHeaders.Vary, HttpHeaders.Origin)
                            if (origin != null) {
                                call.response.headers.append(
                                    HttpHeaders.AccessControlAllowOrigin,
                                    origin
                                )
                            }
                            call.respondBytes(
                                playlist.readBytes(),
                                ContentType.parse("application/vnd.apple.mpegurl")
                            )
                        }
                    }
                    get("/hls/{token}/{name}") {
                        val origin = call.request.headers["Origin"]
                        if (!isOriginAllowed(call.request.headers["Origin"])) {
                            call.respond(HttpStatusCode.Forbidden)
                            return@get
                        }
                        if (!isValidStreamToken(call.parameters["token"])) {
                            call.respond(HttpStatusCode.NotFound)
                            return@get
                        }
                        val name = call.parameters["name"].orEmpty()
                        if (!name.matches(Regex("pslink-segment-[0-9]{6}\\.ts"))) {
                            call.respond(HttpStatusCode.BadRequest)
                            return@get
                        }
                        val directory = hlsDirectory.canonicalFile
                        val segment = File(directory, name).canonicalFile
                        if (segment.parentFile != directory || !segment.isFile) {
                            call.respond(HttpStatusCode.NotFound)
                        } else {
                            call.response.headers.append(HttpHeaders.CacheControl, "no-store, private")
                            call.response.headers.append(HttpHeaders.Vary, HttpHeaders.Origin)
                            if (origin != null) {
                                call.response.headers.append(
                                    HttpHeaders.AccessControlAllowOrigin,
                                    origin
                                )
                            }
                            call.respondBytes(segment.readBytes(), ContentType.parse("video/mp2t"))
                        }
                    }
                    webSocket(PsLinkProtocol.PATH) {
                        val localWebReceiver = localReceiverOrigin != null &&
                            call.request.headers["Origin"] == localReceiverOrigin
                        val pairingSource = call.request.local.remoteHost
                        val connectionJob = coroutineContext[Job]
                            ?: throw IllegalStateException("WebSocket connection has no Job")
                        val connectionSlot = connectionSlots.tryAcquire()
                        if (connectionSlot == null) {
                            reject("TOO_MANY_CONNECTIONS", "تم بلوغ الحد الأقصى لاتصالات الهاتف", false)
                            return@webSocket
                        }
                        val connectionRegistered = synchronized(sessionLock) {
                            if (stopping.get()) false
                            else {
                                connectionLeases[connectionJob] = connectionSlot
                                true
                            }
                        }
                        if (!connectionRegistered) {
                            connectionSlot.close()
                            reject("SERVER_STOPPING", "خادم الهاتف قيد الإيقاف", false)
                            return@webSocket
                        }
                        connectionJob.invokeOnCompletion {
                            synchronized(sessionLock) {
                                connectionLeases.remove(connectionJob, connectionSlot)
                            }
                            connectionSlot.close()
                        }
                        if (!isOriginAllowed(call.request.headers["Origin"])) {
                            reject("ORIGIN_NOT_ALLOWED", "مصدر اتصال الويب غير مصرح به")
                            return@webSocket
                        }
                        if (!pairingAttempts.isAllowed(pairingSource, monotonicMillis())) {
                            reject("PAIRING_RATE_LIMITED", "محاولات كثيرة؛ انتظر دقيقة ثم أعد المحاولة", false)
                            return@webSocket
                        }
                        val authFrame = try {
                            withTimeoutOrNull(6_000L) { incoming.receive() }
                        } catch (_: ClosedReceiveChannelException) {
                            return@webSocket
                        } catch (_: CancellationException) {
                            return@webSocket
                        }
                        if (authFrame !is Frame.Text) {
                            reject("INVALID_AUTH_FRAME", "طلب الاقتران غير صالح")
                            return@webSocket
                        }
                        if (authFrame.data.size > MAX_AUTH_FRAME_BYTES) {
                            reject("AUTH_FRAME_TOO_LARGE", "بيانات الاقتران أكبر من الحد المسموح")
                            return@webSocket
                        }
                        val auth = runCatching { JSONObject(authFrame.readText()) }.getOrNull()
                        if (auth == null ||
                            auth.optInt("v", -1) != PsLinkProtocol.VERSION ||
                            auth.optString("kind") != PsLinkProtocol.KIND_AUTH) {
                            reject("INVALID_AUTH_REQUEST", "إصدار أو صيغة طلب الاقتران غير متوافقة")
                            return@webSocket
                        }
                        val supplied = PairingCode.normalize(auth.optString("code"))
                        if (supplied == null || supplied != normalizedCode) {
                            reject("INVALID_PAIRING_CODE", "رمز اقتران الهاتف غير صحيح")
                            return@webSocket
                        }
                        val authenticatedSessionId = SessionIds.validate(auth.optString("sessionId", ""))
                        if (authenticatedSessionId == null) {
                            reject("INVALID_SESSION_ID", "معرّف الجلسة فارغ أو أطول من الحد المسموح")
                            return@webSocket
                        }
                        val sessionSlot = sessionSlots.tryAcquire()
                        if (sessionSlot == null) {
                            reject("TOO_MANY_SESSIONS", "تم بلوغ الحد الأقصى لاتصالات الهاتف")
                            return@webSocket
                        }
                        val activeSession = ActivePhoneSession(
                            authenticatedSessionId,
                            sessionSlot,
                            localWebReceiver
                        )
                        try {
                            val registered = synchronized(sessionLock) {
                                if (stopping.get()) false
                                else {
                                    sessions[this] = activeSession
                                    true
                                }
                            }
                            if (!registered) {
                                reject("SERVER_STOPPING", "خادم الهاتف قيد الإيقاف")
                                return@webSocket
                            }
                            pairingAttempts.recordSuccess(pairingSource)
                            send(Frame.Text(JSONObject()
                                .put("v", PsLinkProtocol.VERSION)
                                .put("kind", PsLinkProtocol.KIND_READY)
                                .put("sessionId", authenticatedSessionId)
                                .toString()))
                            if (streamAvailable.get()) sendStreamUrl(this, authenticatedSessionId, activeSession.localWebReceiver)
                            for (frame in incoming) {
                                when (frame) {
                                    is Frame.Close -> break
                                    is Frame.Text -> {
                                        if (frame.data.size > MAX_CONTROL_FRAME_BYTES) {
                                            send(Frame.Text(JSONObject()
                                                .put("v", PsLinkProtocol.VERSION)
                                                .put("kind", "error")
                                                .put("errorCode", "CONTROL_FRAME_TOO_LARGE")
                                                .put("message", "رسالة التحكم أكبر من الحد المسموح")
                                                .put("sessionId", authenticatedSessionId)
                                                .toString()))
                                            close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, "CONTROL_FRAME_TOO_LARGE"))
                                            break
                                        }
                                        val message = runCatching {
                                            JSONObject(frame.readText())
                                        }.getOrNull()
                                        if (message?.optInt("v", -1) == PsLinkProtocol.VERSION &&
                                            message.optString("sessionId", "") == authenticatedSessionId &&
                                            message.optString("kind") == PsLinkProtocol.KIND_HEARTBEAT) {
                                            send(Frame.Text(JSONObject()
                                                .put("v", PsLinkProtocol.VERSION)
                                                .put("kind", PsLinkProtocol.KIND_HEARTBEAT_ACK)
                                                .put("sessionId", authenticatedSessionId)
                                                .toString()))
                                        }
                                    }
                                    else -> Unit
                                }
                            }
                        } finally {
                            synchronized(sessionLock) {
                                sessions.remove(this, activeSession)
                            }
                            sessionSlot.close()
                        }
                    }
                }
            }.start(wait = false)
            gameTranslatorOcrActive = desiredGameTranslatorOcrActive.get()
            activeServer = this
        } catch (error: Exception) {
            stopping.set(true)
            engine = null
            channel.close()
            broadcastChannel = null
            broadcastWorker = null
            scope.cancel()
            serverScope = null
            throw error
        }
    }

    private suspend fun DefaultWebSocketServerSession.reject(
        code: String,
        message: String,
        recordFailure: Boolean = true
    ) {
        if (recordFailure) {
            pairingAttempts.recordFailure(call.request.local.remoteHost, monotonicMillis())
        }
        runCatching {
            send(Frame.Text(JSONObject()
                .put("v", PsLinkProtocol.VERSION)
                .put("kind", "error")
                .put("errorCode", code)
                .put("message", message)
                .toString()))
            close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, code))
        }
    }

    private fun allowGameTranslatorCors(call: ApplicationCall) {
        call.response.headers.append(HttpHeaders.AccessControlAllowOrigin, "*")
        call.response.headers.append(HttpHeaders.AccessControlAllowMethods, "GET, POST, OPTIONS")
        call.response.headers.append(HttpHeaders.AccessControlAllowHeaders, "Content-Type")
        call.response.headers.append(HttpHeaders.CacheControl, "no-store")
    }

    private fun isGameTranslatorOriginAllowed(origin: String?): Boolean {
        if (origin.isNullOrBlank() || origin.equals("null", ignoreCase = true)) return true
        if (origin.startsWith("file://", ignoreCase = true) || origin.startsWith("app://", ignoreCase = true)) return true
        if (origin.matches(Regex("(?i)^https?://(localhost|127\\.0\\.0\\.1)(:[0-9]{1,5})?$"))) return true
        return isOriginAllowed(origin)
    }

    private fun pruneGameTranslatorTokens() {
        val now = monotonicMillis()
        for ((key, value) in gameTranslatorTokens.entries) {
            if (value.expiresAtMs <= now && gameTranslatorTokens.remove(key, value)) {
                value.events.close()
            }
        }
    }

    private fun newGameTranslatorToken(): String {
        val bytes = ByteArray(32)
        SecureRandom().nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }

    @Synchronized private fun publishGameTranslatorOcrCaptions(
        lines: List<LiveGameTranslator.CaptionLine>,
        timestampNs: Long
    ): Boolean {
        if (serverScope == null || timestampNs <= 0L) return false
        val ocr = lines.asSequence()
            .filter { it.sourceType == LiveGameTranslator.CaptionSource.OCR }
            .filter { it.translated.isNotBlank() }
            .take(8)
            .toList()
        val event = if (ocr.isEmpty()) {
            "event: clear\ndata: {}\n\n"
        } else {
            val text = ocr.joinToString("\n") { it.translated.trim().take(1000) }.take(4000)
            fun coordinate(value: Float) = (value.coerceIn(0f, 1f) * 200f).toInt() / 200f
            val left = coordinate(ocr.minOf { it.left })
            val top = coordinate(ocr.minOf { it.top })
            val right = coordinate(ocr.maxOf { it.right })
            val bottom = coordinate(ocr.maxOf { it.bottom })
            val box = JSONObject()
                .put("left", left.toDouble())
                .put("top", top.toDouble())
                .put("right", right.toDouble())
                .put("bottom", bottom.toDouble())
            val payload = JSONObject()
                .put("text", text)
                .put("duration", (2_000 + text.length * 60).coerceAtMost(8_000))
                .put("box", box)
                .put("source", box)
                .put("paragraphs", true)
                .put("line", 0)
                .put("sourceType", "ocr")
            "event: subtitle\ndata: ${payload}\n\n"
        }
        val changed = event != latestGameTranslatorSseEvent
        if (!changed && timestampNs - lastGameTranslatorSseTimestampNs < 4_000_000_000L) return true
        latestGameTranslatorSseEvent = event
        lastGameTranslatorSseTimestampNs = timestampNs
        pruneGameTranslatorTokens()
        gameTranslatorTokens.values.forEach { it.events.trySend(event) }
        return true
    }

    private fun monotonicMillis(): Long = System.nanoTime() / 1_000_000L

    private fun appendSubtitleHistory(payload: String) {
        synchronized(subtitleHistoryLock) {
            subtitleSequence += 1L
            subtitleHistory.add(subtitleSequence to payload)
            while (subtitleHistory.size > 100) {
                subtitleHistory.removeAt(0)
            }
        }
    }

    @Synchronized private fun broadcastBoundJson(baseJson: JSONObject): Boolean {
        if (serverScope == null || stopping.get()) return false
        val channel = broadcastChannel ?: return false
        val targets = sessions.entries.map { entry -> entry.key to entry.value }
        if (targets.isEmpty()) return true
        return channel.trySend(
            PendingBoundBroadcast(baseJson.toString(), targets)
        ).isSuccess
    }

    /**
     * Broadcast one translated subtitle packet to all authenticated TV receivers.
     * Returns false when the receiver server is stopped; true means the packet
     * was retained in history, not that a TV has displayed it.
     */
    private fun publishSubtitle(packet: SubtitlePacket): Boolean {
        if (serverScope == null) return false
        val payload = packet.toJson()
        appendSubtitleHistory(payload)
        return broadcastBoundJson(JSONObject(payload))
    }

    /**
     * Broadcast live OCR spatial captions to all authenticated phone-side WebSocket receivers
     * and record changed dialogue states in Roku's polling history.
     */
    @Synchronized private fun publishCaptions(
        lines: List<LiveGameTranslator.CaptionLine>,
        timestampNs: Long
    ): Boolean {
        if (serverScope == null || timestampNs <= 0L) return false
        if (timestampNs <= lastCaptionBroadcastTimestampNs) return false
        lastCaptionBroadcastTimestampNs = timestampNs
        val boundedLines = lines.take(8)
        val array = org.json.JSONArray()
        boundedLines.forEach { line ->
            val text = line.translated.take(1000).trim()
            if (text.isNotEmpty()) {
                array.put(JSONObject()
                    .put("text", text)
                    .put("sourceType", if (line.sourceType == LiveGameTranslator.CaptionSource.AUDIO) "audio" else "ocr")
                    .put("left", line.left.coerceIn(0f, 1f).toDouble())
                    .put("top", line.top.coerceIn(0f, 1f).toDouble())
                    .put("right", line.right.coerceIn(0f, 1f).toDouble())
                    .put("bottom", line.bottom.coerceIn(0f, 1f).toDouble()))
            }
        }
        val payload = JSONObject()
            .put("v", PsLinkProtocol.VERSION)
            .put("kind", "captions")
            .put("timestampNs", timestampNs)
            .put("lines", array)

        val combinedText = boundedLines
            .map { it.translated.take(1000).trim() }
            .filter { it.isNotEmpty() }
            .joinToString("\n")
        val rokuPacketJson = synchronized(subtitleHistoryLock) {
            if (combinedText == lastPublishedCaptionText) {
                null
            } else {
                lastPublishedCaptionText = combinedText
                JSONObject()
                    .put("v", PsLinkProtocol.VERSION)
                    .put("kind", PsLinkProtocol.KIND_SUBTITLE)
                    .put("game", "PS Link")
                    .put("source", boundedLines.joinToString("\n") { it.source.take(1000).trim() })
                    .put("translation", combinedText)
                    .put("sourceType", if (boundedLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }) "audio" else "ocr")
                    .put("clear", combinedText.isEmpty())
                    .put("timestamp", System.currentTimeMillis())
                    .toString()
            }
        }
        if (rokuPacketJson != null) appendSubtitleHistory(rokuPacketJson)
        return broadcastBoundJson(payload)
    }

    // PSLINK_HLS_FAILURE_RECOVERY_V1
    /** Stop advertising a failed HLS publisher; text/subtitle receiver sessions remain active. */
    fun notifyStreamUnavailable() {
        streamAvailable.set(false)
    }

    /** Called after the first complete IDR-aligned HLS segment is published. */
    fun notifyStreamAvailable() {
        if (stopping.get()) return
        streamAvailable.set(true)
        val scope = serverScope ?: return
        scope.launch {
            sessions.entries.toList().forEach { (session, activeSession) ->
                val messageReady = streamUrlMessage(activeSession.sessionId, activeSession.localWebReceiver) ?: return@forEach
                runCatching { session.send(Frame.Text(messageReady)) }
            }
        }
    }

    private suspend fun sendStreamUrl(
        session: DefaultWebSocketServerSession,
        sessionId: String,
        preferLocalOrigin: Boolean
    ) {
        val message = streamUrlMessage(sessionId, preferLocalOrigin) ?: return
        session.send(Frame.Text(message))
    }

    private fun isValidStreamToken(candidate: String?): Boolean {
        if (candidate == null) return false
        return MessageDigest.isEqual(
            candidate.toByteArray(Charsets.US_ASCII),
            streamToken.toByteArray(Charsets.US_ASCII)
        )
    }

    private fun normalizePublicBaseUrl(value: String): String? {
        val raw = value.trim()
        if (raw.isEmpty()) return null

        val parsed = runCatching { URI(raw) }.getOrElse {
            throw IllegalArgumentException("pslink.publicBaseUrl must be a valid HTTPS origin", it)
        }
        require(parsed.scheme.equals("https", ignoreCase = true)) {
            "pslink.publicBaseUrl must use HTTPS"
        }
        require(!parsed.host.isNullOrBlank() && parsed.rawAuthority != null) {
            "pslink.publicBaseUrl must include a valid host"
        }
        require(parsed.rawUserInfo == null && parsed.rawQuery == null && parsed.rawFragment == null) {
            "pslink.publicBaseUrl must not contain credentials, query, or fragment"
        }
        require(parsed.rawPath.isNullOrEmpty() || parsed.rawPath == "/") {
            "pslink.publicBaseUrl must be an origin without a path prefix"
        }
        val authority = requireNotNull(parsed.rawAuthority)
        require(!authority.any { it.isWhitespace() || it == '\\' || it == '%' }) {
            "pslink.publicBaseUrl contains an invalid authority"
        }
        require(parsed.port == -1 || parsed.port in 1..65535) {
            "pslink.publicBaseUrl contains an invalid port"
        }
        val portSuffix = if (authority.startsWith("[")) {
            val closingBracket = authority.indexOf(']')
            require(closingBracket > 0) {
                "pslink.publicBaseUrl contains an invalid IPv6 authority"
            }
            authority.substring(closingBracket + 1)
        } else {
            val colon = authority.lastIndexOf(':')
            if (colon >= 0) authority.substring(colon) else ""
        }
        require(
            portSuffix.isEmpty() ||
                (portSuffix.startsWith(":") &&
                    portSuffix.drop(1).isNotEmpty() &&
                    portSuffix.drop(1).all { it.isDigit() })
        ) {
            "pslink.publicBaseUrl contains a malformed port"
        }
        return "https://$authority"
    }

    private fun streamUrlMessage(
        sessionId: String? = null,
        preferLocalOrigin: Boolean = false
    ): String? {
        val localBase = localIpv4Address()?.let { "http://$it:${PsLinkProtocol.PORT}" }
        val base = if (preferLocalOrigin) {
            localBase
        } else {
            configuredPublicBaseUrl ?: localBase
        } ?: return null
        val message = JSONObject()
            .put("v", PsLinkProtocol.VERSION)
            .put("kind", "stream_url")
            .put("url", "$base/hls/$streamToken/index.m3u8")
        sessionId?.let { message.put("sessionId", it) }
        return message.toString()
    }

    @Synchronized fun stop() {
        stopping.set(true)
        synchronized(ownerLock) {
            if (activeServer === this) {
                activeServer = null
                serverOwners.clear()
                desiredGameTranslatorOcrActive.set(false)
            }
        }
        val stoppingEngine = engine
        engine = null
        val stoppingScope = serverScope
        serverScope = null
        broadcastChannel?.close()
        broadcastChannel = null
        broadcastWorker = null
        gameTranslatorTokens.values.forEach { it.events.close() }
        gameTranslatorTokens.clear()
        gameTranslatorOcrActive = false
        stoppingScope?.cancel()
        lastCaptionBroadcastTimestampNs = 0L
        streamAvailable.set(false)
        synchronized(subtitleHistoryLock) {
            subtitleHistory.clear()
            subtitleSequence = 0L
            lastPublishedCaptionText = ""
        }
        synchronized(sessionLock) {
            connectionLeases.values.forEach { it.close() }
            connectionLeases.clear()
            sessions.values.forEach { it.slot.close() }
            sessions.clear()
        }
        try {
            stoppingEngine?.stop(gracePeriodMillis = 300L, timeoutMillis = 1_000L)
        } finally {
            synchronized(sessionLock) {
                connectionLeases.values.forEach { it.close() }
                connectionLeases.clear()
                sessions.values.forEach { it.slot.close() }
                sessions.clear()
            }
        }
    }

    companion object {
        const val MAX_AUTH_FRAME_BYTES = PsLinkProtocol.MAX_AUTH_FRAME_BYTES
        const val MAX_CONTROL_FRAME_BYTES = PsLinkProtocol.MAX_CONTROL_FRAME_BYTES
        const val MAX_HTTP_BODY_BYTES = 32 * 1024
        const val MAX_SESSIONS = 8
        const val MAX_CONNECTIONS = 16
        const val SESSION_IDLE_TIMEOUT_MS = 90_000L
        // PSLINK_GAME_TRANSLATOR_SHARED_SERVER_LEASES_V1
        const val GAME_TRANSLATOR_TOKEN_TTL_MS = 12L * 60L * 60L * 1000L
        private val TOKEN_HEX = Regex("^[a-f0-9]{64}$")
        private const val OWNER_HLS = "hls"
        private val desiredGameTranslatorOcrActive = AtomicBoolean(false)
        private val ownerLock = Any()
        private val serverOwners = LinkedHashSet<String>()

        @Volatile
        private var activeServer: PhoneReceiverServer? = null

        /** Stable six-digit credential shared with the existing TranslationActivity receiver UI. */
        fun getOrCreatePairingCode(context: Context): String {
            val prefs = context.applicationContext.getSharedPreferences("pslink_phone_receiver", Context.MODE_PRIVATE)
            val existing = PairingCode.normalize(prefs.getString("code", "").orEmpty())
            if (existing != null) return existing
            val generated = SecureRandom().nextInt(1_000_000).toString().padStart(6, '0')
            prefs.edit().putString("code", generated).apply()
            return generated
        }

        /**
         * Acquire the shared phone HTTP/WebSocket service. OCR and MediaProjection/HLS own
         * independent leases, so stopping one feature cannot close the other's receiver.
         */
        fun acquire(
            context: Context,
            owner: String,
            pairingCode: String,
            hlsDirectory: File = File(context.applicationContext.cacheDir, "pslink-hls"),
            allowedOrigins: String = BuildConfig.PSLINK_ALLOWED_ORIGINS,
            publicBaseUrl: String = BuildConfig.PSLINK_PUBLIC_BASE_URL,
            webReceiverAssets: Map<String, ByteArray> = emptyMap()
        ): PhoneReceiverServer {
            require(owner.isNotBlank()) { "Phone receiver owner must not be blank" }
            val normalized = requireNotNull(PairingCode.normalize(pairingCode)) {
                "Phone receiver pairing code must contain exactly six digits"
            }
            synchronized(ownerLock) {
                val existing = activeServer
                if (existing != null) {
                    require(existing.normalizedCode == normalized) {
                        "A phone receiver is already active with a different pairing code"
                    }
                    if (webReceiverAssets.isNotEmpty()) existing.webReceiverAssets = webReceiverAssets
                    serverOwners.add(owner)
                    return existing
                }
                val created = PhoneReceiverServer(
                    normalized,
                    hlsDirectory,
                    allowedOrigins,
                    publicBaseUrl,
                    webReceiverAssets
                )
                created.start()
                serverOwners.add(owner)
                return created
            }
        }

        fun acquireOcr(context: Context, owner: String, pairingCode: String): PhoneReceiverServer =
            acquire(context, owner, pairingCode)

        fun acquireHls(
            context: Context,
            pairingCode: String,
            hlsDirectory: File,
            webReceiverAssets: Map<String, ByteArray>
        ): PhoneReceiverServer = acquire(
            context,
            OWNER_HLS,
            pairingCode,
            hlsDirectory,
            BuildConfig.PSLINK_ALLOWED_ORIGINS,
            BuildConfig.PSLINK_PUBLIC_BASE_URL,
            webReceiverAssets
        )

        fun release(owner: String) {
            synchronized(ownerLock) {
                serverOwners.remove(owner)
                if (serverOwners.isEmpty()) activeServer?.stop()
            }
        }

        /** OCR-only state switch; audio translation never calls this method. */
        fun setGameTranslatorOcrActive(active: Boolean) {
            desiredGameTranslatorOcrActive.set(active)
            activeServer?.gameTranslatorOcrActive = active
            if (!active) activeServer?.publishGameTranslatorOcrCaptions(emptyList(), System.nanoTime())
        }

        /** Send only OCR captions to the GameTranslator HDMI-overlay applications. */
        fun publishGameTranslatorOcrCaptions(
            lines: List<LiveGameTranslator.CaptionLine>,
            timestampNs: Long
        ): Boolean = activeServer?.publishGameTranslatorOcrCaptions(lines, timestampNs) ?: false

        fun isRunning(): Boolean = activeServer != null

        /**
         * Publish a subtitle to currently connected phone-side TV receivers.
         * This does not replace TvSubtitleClient's Android TV delivery.
         */
        fun publishToReceivers(packet: SubtitlePacket): Boolean {
            return activeServer?.publishSubtitle(packet) ?: false
        }

        /**
         * Broadcast live OCR spatial captions to phone-side WebSocket receivers and Roku history.
         */
        fun publishCaptionsToReceivers(
            lines: List<LiveGameTranslator.CaptionLine>,
            timestampNs: Long
        ): Boolean {
            return activeServer?.publishCaptions(lines, timestampNs) ?: false
        }

        /** URL for the browser receiver served by the active phone streaming server. */
        fun localWebReceiverUrl(): String? =
            localIpv4Address()?.let { "http://$it:${PsLinkProtocol.PORT}/tv" }

        /** Prefer Wi-Fi IPv4; return null rather than advertising loopback. */
        fun localIpv4Address(): String? {
            return runCatching {
                val interfaces = Collections.list(NetworkInterface.getNetworkInterfaces())
                val candidates = interfaces.filter { network ->
                    runCatching { network.isUp && !network.isLoopback && !network.isVirtual }.getOrDefault(false)
                }.flatMap { network ->
                    Collections.list(network.inetAddresses)
                        .filterIsInstance<Inet4Address>()
                        .filter { !it.isLoopbackAddress && !it.isLinkLocalAddress }
                        .map { address ->
                            val name = network.name.lowercase()
                            val rank = if (name.contains("wlan") || name.contains("wifi") || name.contains("ap")) 0 else 1
                            rank to address.hostAddress
                        }
                }
                candidates.sortedBy { it.first }.firstOrNull()?.second
            }.getOrNull()
        }
    }
}
