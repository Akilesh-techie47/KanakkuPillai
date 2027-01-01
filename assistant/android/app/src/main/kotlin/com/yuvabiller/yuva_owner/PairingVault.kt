package com.yuvabiller.yuva_owner

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

// The key never leaves Android Keystore. No plaintext fallback on decryption failure.
internal class PairingVault(context: Context, private val command: Boolean = false) {
    private val encrypted = AtomicFile(File(context.noBackupFilesDir,
        if (command) "command.v1.enc" else "shop.v1.enc"))
    private val legacy = AtomicFile(File(context.noBackupFilesDir, "shop.json"))
    private val scope = if (command) "owner-command" else "pairing"
    private val alias = "kanakkupillai.assistant.$scope.v1"
    private val aad = "kanakkupillai-$scope-v1".toByteArray(Charsets.UTF_8)

    private fun key(create: Boolean): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = store.getKey(alias, null) as? SecretKey
        if (existing != null) return existing
        check(create) { "Pairing key unavailable" }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    private fun read(file: AtomicFile): ByteArray = file.openRead().use { stream ->
        val out = java.io.ByteArrayOutputStream()
        val buffer = ByteArray(2048)
        while (true) {
            val n = stream.read(buffer)
            if (n < 0) break
            require(out.size() + n <= 16384)
            out.write(buffer, 0, n)
        }
        out.toByteArray()
    }

    private fun decrypt(): ByteArray {
        val bytes = read(encrypted)
        require(bytes.size >= 29 && bytes[0] == 1.toByte())
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(false), GCMParameterSpec(128, bytes.copyOfRange(1, 13)))
        cipher.updateAAD(aad)
        return cipher.doFinal(bytes.copyOfRange(13, bytes.size))
    }

    @Synchronized fun save(value: String) {
        val plain = value.toByteArray(Charsets.UTF_8)
        require(plain.isNotEmpty() && plain.size <= 8192)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key(true))
        require(cipher.iv.size == 12)
        cipher.updateAAD(aad)
        val record = byteArrayOf(1) + cipher.iv + cipher.doFinal(plain)
        val stream = encrypted.startWrite()
        try {
            stream.write(record)
            encrypted.finishWrite(stream)
        } catch (e: Exception) {
            encrypted.failWrite(stream)
            throw e
        }
        check(decrypt().contentEquals(plain)) { "Pairing verification failed" }
        if (!command) legacy.delete()
    }

    @Synchronized fun load(): String? {
        // openRead also recovers AtomicFile backups. Never fall back to legacy
        // when an encrypted record exists but cannot be authenticated.
        val backup = File(encrypted.baseFile.path + ".bak")
        if (encrypted.baseFile.exists() || backup.exists()) return decrypt().toString(Charsets.UTF_8)
        if (command) return null
        val legacyBackup = File(legacy.baseFile.path + ".bak")
        if (!legacy.baseFile.exists() && !legacyBackup.exists()) return null
        val value = read(legacy).toString(Charsets.UTF_8)
        save(value) // deletes legacy only after authenticated read-back
        return value
    }

    @Synchronized fun clear() {
        // Remove the plaintext predecessor first. It must never be re-imported
        // if removal of the current pairing fails.
        fun remove(file: AtomicFile) {
            file.delete()
            val base = file.baseFile
            check(!base.exists() && !File(base.path + ".bak").exists() &&
                !File(base.path + ".new").exists()) { "Could not remove pairing" }
        }
        if (!command) remove(legacy)
        remove(encrypted)
    }
}
