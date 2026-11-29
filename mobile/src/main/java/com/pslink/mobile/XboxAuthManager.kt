// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Context
import android.net.Uri
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.math.BigInteger
import java.net.URLEncoder
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal data class XboxSessionTokens(
    val webToken: String,
    val gsToken: String,
    val baseUri: String,
    val gamertag: String,
    val userHash: String
)

internal data class XboxConsoleInfo(
    val id: String,
    val name: String,
    val state: String
)

/** Xbox XAL / Sisu token flow, with Android Keystore-protected keys and token storage. */
internal class XboxAuthManager(context: Context) {
    private val appContext = context.applicationContext
    private val prefs = appContext.getSharedPreferences("pslink_xbox_remote_secure_v1", Context.MODE_PRIVATE)
    private val http = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .callTimeout(35, TimeUnit.SECONDS)
        .build()
    private val jsonType = "application/json; charset=utf-8".toMediaType()
    private val formType = "application/x-www-form-urlencoded; charset=utf-8".toMediaType()

    private val appId = "000000004c20a908"
    private val titleId = "328178078"
    private val redirectUri = "ms-xal-000000004c20a908://auth"
    private val redirectScheme = "ms-xal-000000004c20a908"
    private val proofAlias = "pslink.xbox.xal.p256.v1"
    private val encryptionAlias = "pslink.xbox.tokens.aes.v1"

    private fun keystore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun proofKeyPair(): KeyPair {
        val store = keystore()
        val privateKey = store.getKey(proofAlias, null) as? java.security.PrivateKey
        val publicKey = store.getCertificate(proofAlias)?.publicKey as? ECPublicKey
        if (privateKey != null && publicKey != null) return KeyPair(publicKey, privateKey)
        val generator = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        generator.initialize(
            KeyGenParameterSpec.Builder(
                proofAlias,
                KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY
            )
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .build()
        )
        return generator.generateKeyPair()
    }

    private fun aesKey(): SecretKey {
        val store = keystore()
        val existing = store.getKey(encryptionAlias, null) as? SecretKey
        if (existing != null) return existing
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                encryptionAlias,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }

    private fun putEncrypted(key: String, value: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, aesKey())
        val encrypted = cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        val packed = cipher.iv + encrypted
        prefs.edit().putString(key, Base64.encodeToString(packed, Base64.NO_WRAP)).apply()
    }

    private fun getEncrypted(key: String): String? {
        val packed = prefs.getString(key, null) ?: return null
        return try {
            val bytes = Base64.decode(packed, Base64.NO_WRAP)
            if (bytes.size <= 12) return null
            val iv = bytes.copyOfRange(0, 12)
            val cipherText = bytes.copyOfRange(12, bytes.size)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, aesKey(), GCMParameterSpec(128, iv))
            String(cipher.doFinal(cipherText), Charsets.UTF_8)
        } catch (_: Exception) {
            null
        }
    }

    private fun fixed32(value: BigInteger): ByteArray {
        var bytes = value.toByteArray()
        if (bytes.size > 32 && bytes[0] == 0.toByte()) bytes = bytes.copyOfRange(1, bytes.size)
        require(bytes.size <= 32) { "Invalid P-256 public key coordinate" }
        return ByteArray(32).also { System.arraycopy(bytes, 0, it, 32 - bytes.size, bytes.size) }
    }

    private fun base64Url(bytes: ByteArray): String =
        Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)

    private fun proofJson(): JSONObject {
        val public = proofKeyPair().public as ECPublicKey
        return JSONObject()
            .put("use", "sig")
            .put("alg", "ES256")
            .put("kty", "EC")
            .put("crv", "P-256")
            .put("x", base64Url(fixed32(public.w.affineX)))
            .put("y", base64Url(fixed32(public.w.affineY)))
    }

    private fun derEcdsaToJose(der: ByteArray): ByteArray {
        require(der.size >= 8 && der[0] == 0x30.toByte()) { "Invalid ECDSA DER signature" }
        var offset = 2
        if ((der[1].toInt() and 0xff) == 0x81) offset = 3
        require(der[offset++].toInt() == 0x02) { "Invalid ECDSA R integer" }
        val rLength = der[offset++].toInt() and 0xff
        require(rLength > 0 && offset + rLength < der.size) { "Invalid ECDSA R length" }
        var r = der.copyOfRange(offset, offset + rLength)
        offset += rLength
        require(der[offset++].toInt() == 0x02) { "Invalid ECDSA S integer" }
        val sLength = der[offset++].toInt() and 0xff
        require(sLength > 0 && offset + sLength <= der.size) { "Invalid ECDSA S length" }
        var s = der.copyOfRange(offset, offset + sLength)
        while (r.size > 32 && r[0] == 0.toByte()) r = r.copyOfRange(1, r.size)
        while (s.size > 32 && s[0] == 0.toByte()) s = s.copyOfRange(1, s.size)
        require(r.size <= 32 && s.size <= 32) { "ECDSA coordinate exceeds P-256 size" }
        return ByteArray(64).also {
            System.arraycopy(r, 0, it, 32 - r.size, r.size)
            System.arraycopy(s, 0, it, 64 - s.size, s.size)
        }
    }

    private fun signedHeader(url: String, body: String): String {
        val pair = proofKeyPair()
        val timestamp = (System.currentTimeMillis() / 1000L + 11644473600L) * 10000000L
        val path = URL(url).path.ifEmpty { "/" }
        val bytes = ByteArrayOutputStream()
        val buffer = ByteBuffer.allocate(4).order(ByteOrder.BIG_ENDIAN).putInt(1).array()
        bytes.write(buffer)
        bytes.write(0)
        bytes.write(ByteBuffer.allocate(8).order(ByteOrder.BIG_ENDIAN).putLong(timestamp).array())
        bytes.write(0)
        bytes.write("POST".toByteArray(Charsets.UTF_8)); bytes.write(0)
        bytes.write(path.toByteArray(Charsets.UTF_8)); bytes.write(0)
        bytes.write(ByteArray(0)); bytes.write(0)
        bytes.write(body.toByteArray(Charsets.UTF_8)); bytes.write(0)

        val signer = Signature.getInstance("SHA256withECDSA")
        signer.initSign(pair.private)
        signer.update(bytes.toByteArray())
        val jose = derEcdsaToJose(signer.sign())
        val header = ByteBuffer.allocate(12 + jose.size).order(ByteOrder.BIG_ENDIAN)
            .putInt(1).putLong(timestamp).put(jose).array()
        return Base64.encodeToString(header, Base64.NO_WRAP)
    }

    private suspend fun postSignedJson(url: String, body: String): JSONObject = withContext(Dispatchers.IO) {
        val requestBody = body.toRequestBody(jsonType)
        val request = Request.Builder()
            .url(url)
            .header("x-xbl-contract-version", "1")
            .header("Cache-Control", "no-store, must-revalidate, no-cache")
            .header("Signature", signedHeader(url, body))
            .post(requestBody)
            .build()
        executeJson(request, url)
    }

    private suspend fun postJson(url: String, body: JSONObject, extraHeaders: Map<String, String> = emptyMap()): JSONObject = withContext(Dispatchers.IO) {
        val builder = Request.Builder().url(url)
            .header("Content-Type", "application/json")
            .header("Cache-Control", "no-store, must-revalidate, no-cache")
        extraHeaders.forEach { (key, value) -> builder.header(key, value) }
        executeJson(builder.post(body.toString().toRequestBody(jsonType)).build(), url)
    }

    private suspend fun postForm(url: String, values: Map<String, String>): JSONObject = withContext(Dispatchers.IO) {
        val body = values.entries.joinToString("&") {
            URLEncoder.encode(it.key, "UTF-8") + "=" + URLEncoder.encode(it.value, "UTF-8")
        }
        val request = Request.Builder().url(url)
            .header("Cache-Control", "no-store, must-revalidate, no-cache")
            .post(body.toRequestBody(formType)).build()
        executeJson(request, url)
    }

    private fun executeJson(request: Request, endpoint: String): JSONObject {
        http.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                val safeMessage = try {
                    val json = JSONObject(body)
                    json.optString("Message").ifBlank { json.optString("error_description") }
                } catch (_: Exception) { "" }
                throw IOException("Xbox request failed (${response.code}) at ${URL(endpoint).host}${if (safeMessage.isNotBlank()) ": $safeMessage" else ""}")
            }
            return if (body.isBlank()) JSONObject() else JSONObject(body)
        }
    }

    private suspend fun requestDeviceToken(): String {
        val proof = proofJson()
        val properties = JSONObject()
            .put("AuthMethod", "ProofOfPossession")
            .put("Id", "{${UUID.randomUUID()}}")
            .put("DeviceType", "Android")
            .put("SerialNumber", "{${UUID.randomUUID()}}")
            .put("Version", "15.0")
            .put("ProofKey", proof)
        val body = JSONObject()
            .put("Properties", properties)
            .put("RelyingParty", "http://auth.xboxlive.com")
            .put("TokenType", "JWT")
            .toString()
        val result = postSignedJson("https://device.auth.xboxlive.com/device/authenticate", body)
        return result.getString("Token")
    }

    private fun createPkce(): Pair<String, String> {
        val verifierBytes = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val verifier = base64Url(verifierBytes)
        val challenge = base64Url(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII)))
        return verifier to challenge
    }

    suspend fun beginMicrosoftLogin(): String {
        val deviceToken = requestDeviceToken()
        val (verifier, challenge) = createPkce()
        val state = base64Url(ByteArray(64).also { SecureRandom().nextBytes(it) })
        val query = JSONObject()
            .put("display", "android_phone")
            .put("code_challenge", challenge)
            .put("code_challenge_method", "S256")
            .put("state", state)
        val payload = JSONObject()
            .put("AppId", appId)
            .put("TitleId", titleId)
            .put("RedirectUri", redirectUri)
            .put("DeviceToken", deviceToken)
            .put("Sandbox", "RETAIL")
            .put("TokenType", "code")
            .put("Offers", JSONArray().put("service::user.auth.xboxlive.com::MBI_SSL"))
            .put("Query", query)
        val response = postSignedJson("https://sisu.xboxlive.com/authenticate", payload.toString())
        val authData = response.optJSONObject("data") ?: response
        val loginUrl = authData.optString("MsaOauthRedirect")
        if (loginUrl.isBlank() || !loginUrl.startsWith("https://login.live.com/")) {
            throw IOException("Microsoft did not return a valid Xbox login URL")
        }
        val pending = JSONObject()
            .put("state", state)
            .put("verifier", verifier)
            .put("deviceToken", deviceToken)
        putEncrypted("pending_login", pending.toString())
        return loginUrl
    }

    suspend fun completeMicrosoftLogin(uri: Uri): XboxSessionTokens {
        if (uri.scheme != redirectScheme || uri.host != "auth") throw IOException("Unexpected Microsoft redirect URI")
        val pendingText = getEncrypted("pending_login") ?: throw IOException("Login expired; start again")
        val pending = JSONObject(pendingText)
        val returnedState = uri.getQueryParameter("state").orEmpty()
        if (returnedState.isBlank() || returnedState != pending.optString("state")) {
            throw IOException("Microsoft login state validation failed")
        }
        val error = uri.getQueryParameter("error")
        if (!error.isNullOrBlank()) throw IOException("Microsoft login was cancelled or rejected: $error")
        val code = uri.getQueryParameter("code").orEmpty()
        if (code.isBlank()) throw IOException("Microsoft redirect did not include an authorization code")
        val user = postForm("https://login.live.com/oauth20_token.srf", mapOf(
            "client_id" to appId,
            "code" to code,
            "code_verifier" to pending.getString("verifier"),
            "grant_type" to "authorization_code",
            "redirect_uri" to redirectUri,
            "scope" to "service::user.auth.xboxlive.com::MBI_SSL"
        ))
        val deviceToken = pending.getString("deviceToken")
        user.optString("refresh_token").takeIf { it.isNotBlank() }?.let { putEncrypted("user_refresh_token", it) }
        val tokens = buildXboxTokens(user, deviceToken)
        prefs.edit().remove("pending_login").apply()
        return tokens
    }

    suspend fun restoreOrRefresh(): XboxSessionTokens {
        val refreshToken = getEncrypted("user_refresh_token")?.takeIf { it.isNotBlank() }
            ?: throw IOException("No saved Microsoft login")
        val user = postForm("https://login.live.com/oauth20_token.srf", mapOf(
            "client_id" to appId,
            "grant_type" to "refresh_token",
            "refresh_token" to refreshToken,
            "scope" to "service::user.auth.xboxlive.com::MBI_SSL"
        ))
        user.optString("refresh_token").takeIf { it.isNotBlank() }?.let { putEncrypted("user_refresh_token", it) }
        val deviceToken = requestDeviceToken()
        val tokens = buildXboxTokens(user, deviceToken)
        return tokens
    }

    private suspend fun buildXboxTokens(user: JSONObject, deviceToken: String): XboxSessionTokens {
        val accessToken = user.optString("access_token")
        if (accessToken.isBlank()) throw IOException("Microsoft user access token is missing")
        val sisuBody = JSONObject()
            .put("AccessToken", "t=$accessToken")
            .put("AppId", appId)
            .put("DeviceToken", deviceToken)
            .put("Sandbox", "RETAIL")
            .put("SiteName", "user.auth.xboxlive.com")
            .put("UseModernGamertag", true)
            .put("ProofKey", proofJson())
        val sisu = postSignedJson("https://sisu.xboxlive.com/authorize", sisuBody.toString())
        val sisuUserToken = sisu.optJSONObject("UserToken")?.optString("Token").orEmpty()
        if (sisuUserToken.isBlank()) throw IOException("Xbox Sisu authorization returned no user token")

        val web = authorizeXsts(sisuUserToken, "http://xboxlive.com")
        val gssv = authorizeXsts(sisuUserToken, "http://gssv.xboxlive.com/")
        val gssvToken = gssv.optString("Token")
        if (web.optString("Token").isBlank() || gssvToken.isBlank()) {
            throw IOException("Xbox XSTS authorization returned incomplete tokens")
        }
        val stream = postJson(
            "https://xhome.gssv-play-prod.xboxlive.com/v2/login/user",
            JSONObject().put("token", gssvToken).put("offeringId", "xhome"),
            mapOf("x-gssv-client" to "XboxComBrowser")
        )
        val gsToken = stream.optString("gsToken")
        val regions = stream.optJSONObject("offeringSettings")?.optJSONArray("regions")
        if (gsToken.isBlank() || regions == null || regions.length() == 0) {
            throw IOException("Xbox did not return a home streaming token or region")
        }
        var baseUri = ""
        for (i in 0 until regions.length()) {
            val region = regions.optJSONObject(i) ?: continue
            if (region.optBoolean("isDefault", false)) {
                baseUri = region.optString("baseUri")
                break
            }
        }
        if (baseUri.isBlank()) baseUri = regions.optJSONObject(0)?.optString("baseUri").orEmpty()
        if (baseUri.isBlank()) throw IOException("Xbox home streaming region has no base URI")
        val claims = web.optJSONObject("DisplayClaims")?.optJSONArray("xui")?.optJSONObject(0)
        val gamertag = claims?.optString("gtg").orEmpty()
        val userHash = claims?.optString("uhs").orEmpty()
        return XboxSessionTokens(web.optString("Token"), gsToken, baseUri, gamertag, userHash)
    }

    private suspend fun authorizeXsts(userToken: String, relyingParty: String): JSONObject {
        val body = JSONObject()
            .put("Properties", JSONObject()
                .put("SandboxId", "RETAIL")
                .put("UserTokens", JSONArray().put(userToken)))
            .put("RelyingParty", relyingParty)
            .put("TokenType", "JWT")
        return postSignedJson("https://xsts.auth.xboxlive.com/xsts/authorize", body.toString())
    }

    suspend fun discoverHomeConsoles(tokens: XboxSessionTokens): List<XboxConsoleInfo> = withContext(Dispatchers.IO) {
        val deviceInfo = JSONObject()
            .put("appInfo", JSONObject().put("env", JSONObject()
                .put("clientAppId", "www.xbox.com")
                .put("clientAppType", "browser")
                .put("clientAppVersion", "26.1.97")
                .put("clientSdkVersion", "10.3.7")
                .put("httpEnvironment", "prod")
                .put("sdkInstallId", "")))
            .put("dev", JSONObject()
                .put("hw", JSONObject().put("make", "Microsoft").put("model", "unknown").put("sdktype", "web"))
                .put("os", JSONObject().put("name", "windows").put("ver", "22631.2715").put("platform", "desktop"))
                .put("displayInfo", JSONObject().put("dimensions", JSONObject().put("widthInPixels", 1920).put("heightInPixels", 1080)).put("pixelDensity", JSONObject().put("dpiX", 1).put("dpiY", 1)))
                .put("browser", JSONObject().put("browserName", "chrome").put("browserVersion", "130.0")))
        val url = tokens.baseUri.trimEnd('/') + "/v6/servers/home?mr=50"
        val request = Request.Builder().url(url)
            .header("Authorization", "Bearer ${tokens.gsToken}")
            .header("Content-Type", "application/json")
            .header("X-MS-Device-Info", deviceInfo.toString())
            .get().build()
        val primary = try {
            val response = executeJson(request, url)
            parseHomeConsoleList(response.optJSONArray("results") ?: JSONArray())
        } catch (_: Exception) {
            emptyList()
        }
        if (primary.isNotEmpty()) return@withContext primary

        // Compatibility fallback used by XStreaming when the xHome server list is empty.
        if (tokens.userHash.isBlank()) return@withContext emptyList()
        val fallbackUrl = "https://xccs.xboxlive.com/lists/devices?queryCurrentDevice=false&includeStorageDevices=true"
        val fallbackRequest = Request.Builder().url(fallbackUrl)
            .header("Authorization", "XBL3.0 x=${tokens.userHash};${tokens.webToken}")
            .header("Accept-Language", "en-US")
            .header("x-xbl-contract-version", "2")
            .header("x-xbl-client-name", "XboxApp")
            .header("x-xbl-client-type", "UWA")
            .header("x-xbl-client-version", "39.39.22001.0")
            .get().build()
        try {
            val response = executeJson(fallbackRequest, fallbackUrl)
            parseHomeConsoleList(response.optJSONArray("result") ?: JSONArray())
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun parseHomeConsoleList(results: JSONArray): List<XboxConsoleInfo> {
        val consoles = ArrayList<XboxConsoleInfo>()
        for (i in 0 until results.length()) {
            val item = results.optJSONObject(i) ?: continue
            val id = item.optString("serverId").ifBlank { item.optString("id") }
            if (id.isBlank()) continue
            val name = item.optString("deviceName").ifBlank { item.optString("name", id) }
            val state = item.optString("state").ifBlank { item.optString("powerState") }
            consoles.add(XboxConsoleInfo(id, name, state))
        }
        return consoles
    }

    fun clearLogin() {
        prefs.edit().remove("user_refresh_token").remove("xbox_session").remove("pending_login").apply()
    }

    fun hasSavedLogin(): Boolean = !getEncrypted("user_refresh_token").isNullOrBlank()
}
