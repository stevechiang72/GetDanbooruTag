"""Secrets live in Windows Credential Manager (ADR 0005)."""

import keyring


class WindowsCredentialStore:
    service_name = "Danbooru Tag Explorer"

    def set(self, name: str, value: str) -> None:
        keyring.set_password(self.service_name, name, value)

    def is_configured(self, name: str) -> bool:
        return bool(keyring.get_password(self.service_name, name))

    def get_secret(self, name: str) -> str | None:
        return keyring.get_password(self.service_name, name)
