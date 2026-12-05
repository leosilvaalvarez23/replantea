"""Cifrado de secretos en base de datos (tokens de IngeMAX)."""
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet() -> Fernet:
    if not settings.CLAVE_CIFRADO:
        raise ImproperlyConfigured(
            "Falta CLAVE_CIFRADO. Genérala con: "
            'python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"'
        )
    return Fernet(settings.CLAVE_CIFRADO.encode())


def cifrar(texto: str) -> str:
    return _fernet().encrypt(texto.encode()).decode() if texto else ""


def descifrar(texto: str) -> str:
    return _fernet().decrypt(texto.encode()).decode() if texto else ""
