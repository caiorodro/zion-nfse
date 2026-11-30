"""Envio de mensagens por WhatsApp via Evolution API (v2), instalada no
próprio servidor e ouvindo só em 127.0.0.1.

.env: EVOLUTION_URL (padrão http://127.0.0.1:8080), EVOLUTION_API_KEY (a
AUTHENTICATION_API_KEY da Evolution) e EVOLUTION_INSTANCIA (padrão zion-nfse).

Endpoints usados (cabeçalho `apikey`):
  POST   /instance/create                 {instanceName, integration, qrcode}
  GET    /instance/connect/{inst}         -> {base64 (QR), code, pairingCode}
  GET    /instance/connectionState/{inst} -> {instance: {state: open|connecting|close}}
  DELETE /instance/logout/{inst}
  POST   /message/sendText/{inst}         {number: "5511...", text}
"""

import os
from typing import Optional

import requests

from base.documento import so_digitos

_TIMEOUT = 30


class WhatsappErro(Exception):
    pass


def _url() -> str:
    return (os.getenv("EVOLUTION_URL") or "http://127.0.0.1:8080").rstrip("/")


def _chave() -> str:
    return os.getenv("EVOLUTION_API_KEY") or ""


def instancia() -> str:
    return os.getenv("EVOLUTION_INSTANCIA") or "zion-nfse"


def configurado() -> bool:
    return bool(_chave())


def _req(metodo: str, caminho: str, corpo: Optional[dict] = None) -> requests.Response:
    if not configurado():
        raise WhatsappErro("WhatsApp não configurado no servidor (EVOLUTION_API_KEY no .env).")
    try:
        return requests.request(metodo, f"{_url()}{caminho}", json=corpo,
                                headers={"apikey": _chave(), "Content-Type": "application/json"},
                                timeout=_TIMEOUT)
    except requests.RequestException as ex:
        raise WhatsappErro(f"Serviço de WhatsApp fora do ar ({ex.__class__.__name__}).")


def _detalhe(r: requests.Response) -> str:
    try:
        dados = r.json()
        resp = dados.get("response") if isinstance(dados, dict) else None
        msg = (resp or {}).get("message") if isinstance(resp, dict) else None
        return str(msg or dados.get("message") or dados.get("error") or r.text[:300])
    except ValueError:
        return r.text[:300]


def estado() -> str:
    """open (conectado) | connecting | close | inexistente."""
    r = _req("GET", f"/instance/connectionState/{instancia()}")
    if r.status_code == 404:
        return "inexistente"
    if not r.ok:
        raise WhatsappErro(f"WhatsApp: {_detalhe(r)}")
    dados = r.json()
    return str(((dados.get("instance") or {}).get("state")) or dados.get("state") or "close")


def numero_conectado() -> Optional[str]:
    r = _req("GET", f"/instance/fetchInstances?instanceName={instancia()}")
    if not r.ok:
        return None
    try:
        dados = r.json()
        item = dados[0] if isinstance(dados, list) and dados else dados
        dono = (item.get("ownerJid") or (item.get("instance") or {}).get("owner") or "")
        return so_digitos(dono.split("@")[0]) or None
    except (ValueError, AttributeError, IndexError):
        return None


def conectar() -> dict:
    """Cria a instância se preciso e devolve o QR Code ({qr_base64, codigo})."""
    if estado() == "inexistente":
        r = _req("POST", "/instance/create", {"instanceName": instancia(),
                                              "integration": "WHATSAPP-BAILEYS", "qrcode": True})
        if not r.ok:
            raise WhatsappErro(f"Não foi possível criar a conexão: {_detalhe(r)}")
    r = _req("GET", f"/instance/connect/{instancia()}")
    if not r.ok:
        raise WhatsappErro(f"Não foi possível gerar o QR Code: {_detalhe(r)}")
    dados = r.json()
    qr = dados.get("base64") or ((dados.get("qrcode") or {}).get("base64")) or ""
    if "," in qr[:40]:
        qr = qr.split(",", 1)[1]  # tira o "data:image/png;base64,"
    return {"qr_base64": qr or None, "codigo_pareamento": dados.get("pairingCode")}


def desconectar() -> None:
    r = _req("DELETE", f"/instance/logout/{instancia()}")
    if not r.ok and r.status_code != 404:
        raise WhatsappErro(f"Não foi possível desconectar: {_detalhe(r)}")


def numero_whatsapp(telefone: str) -> str:
    """Telefone brasileiro -> 55 + DDD + número (só dígitos)."""
    d = so_digitos(telefone)
    if len(d) in (10, 11):
        d = "55" + d
    if not (12 <= len(d) <= 13 and d.startswith("55")):
        raise WhatsappErro("Telefone inválido para WhatsApp (use DDD + número).")
    return d


def enviar_texto(telefone: str, texto: str) -> None:
    r = _req("POST", f"/message/sendText/{instancia()}",
             {"number": numero_whatsapp(telefone), "text": texto})
    if not r.ok:
        detalhe = _detalhe(r)
        if "exists" in detalhe.lower() and "false" in r.text.lower():
            raise WhatsappErro("Este número não tem WhatsApp.")
        raise WhatsappErro(f"WhatsApp não enviou: {detalhe}")
