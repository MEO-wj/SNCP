from __future__ import annotations

import base64
import hashlib
import hmac

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class AiCredentialService:
    """用服务端主密钥加密渠道凭据，数据库不保存明文 API Key。"""

    def __init__(self, encoded_master_key: str | None) -> None:
        self._key = self._decode_key(encoded_master_key)

    @property
    def configured(self) -> bool:
        return self._key is not None

    def encrypt(self, channel_id: int, provider_type: str, credential: str) -> tuple[bytes, bytes, str, str]:
        if self._key is None:
            raise ValueError("AI_CHANNEL_MASTER_KEY 未配置，无法保存渠道密钥")
        normalized = credential.strip()
        if not normalized:
            raise ValueError("API Key 不能为空")
        nonce = __import__("secrets").token_bytes(12)
        aad = self._aad(channel_id, provider_type)
        ciphertext = AESGCM(self._key).encrypt(nonce, normalized.encode("utf-8"), aad)
        fingerprint = hmac.new(self._key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()
        return ciphertext, nonce, fingerprint, normalized[-4:]

    def decrypt(self, channel_id: int, provider_type: str, ciphertext: bytes, nonce: bytes) -> str:
        if self._key is None:
            raise ValueError("AI_CHANNEL_MASTER_KEY 未配置，无法读取渠道密钥")
        plaintext = AESGCM(self._key).decrypt(nonce, ciphertext, self._aad(channel_id, provider_type))
        return plaintext.decode("utf-8")

    @staticmethod
    def mask(last4: str | None) -> str | None:
        return f"••••••••{last4}" if last4 else None

    @staticmethod
    def _aad(channel_id: int, provider_type: str) -> bytes:
        return f"sncp-ai-channel:{channel_id}:{provider_type}".encode("utf-8")

    @staticmethod
    def _decode_key(value: str | None) -> bytes | None:
        if not value:
            return None
        try:
            key = base64.urlsafe_b64decode(value.encode("ascii"))
        except (ValueError, UnicodeError) as exc:
            raise ValueError("AI_CHANNEL_MASTER_KEY 必须是 Base64 编码") from exc
        if len(key) != 32:
            raise ValueError("AI_CHANNEL_MASTER_KEY 解码后必须为 32 字节")
        return key


__all__ = ["AiCredentialService"]
