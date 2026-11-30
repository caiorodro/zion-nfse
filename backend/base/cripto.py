"""Cifra simétrica para segredos guardados no banco (senha do .pfx de cada
emitente, chave de API da InfinitePay).

A chave deriva da SECRET_KEY do .env: se ela for trocada, os segredos já
gravados deixam de abrir e precisam ser informados de novo na tela.
"""

import base64
import hashlib
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from cfg.config import Config


def _fernet() -> Fernet:
    chave = hashlib.sha256(("zion-nfse:" + Config.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(chave))


def cifrar(texto: Optional[str]) -> Optional[str]:
    if not texto:
        return None
    return _fernet().encrypt(texto.encode("utf-8")).decode("ascii")


def decifrar(texto: Optional[str]) -> str:
    if not texto:
        return ""
    try:
        return _fernet().decrypt(texto.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""
