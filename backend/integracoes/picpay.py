"""Cliente da API Pix do PicPay Empresas.

Docs: https://developers-business.picpay.com/pix/en/docs/introduction

A API do PicPay NÃO tem extrato: só cria cobranças Pix (QR Code + copia e
cola, sem página de pagamento) e consulta/estorna cada uma. Por isso os
recebimentos daqui são os das cobranças geradas pelo próprio sistema, e o
link enviado ao cliente é a nossa página pública /pagar/{token}.

  1. POST /oauth2/token {grant_type: client_credentials, client_id,
     client_secret} -> {access_token, expires_in} (JWT de 5 minutos)
  2. POST /charge/pix {paymentSource: GATEWAY, merchantChargeId,
     transactions:[{paymentType: PIX, amount (centavos)}],
     pix:{expiration (segundos)}, customer?}
     -> {merchantChargeId, chargeStatus, transactions:[{pix:{qrCode,
        qrCodeBase64}}]}
  3. O cliente paga; o PicPay faz POST na "URL de notificação" cadastrada no
     Painel Empresas (Ajustes > Meu checkout), com o cabeçalho Authorization
     = token mostrado no painel. O aviso não tem assinatura: o pagamento é
     conferido em GET /charge/{merchantChargeId} (chargeStatus PAID).

Configuração em tb_config: PICPAY_CLIENT_ID, PICPAY_CLIENT_SECRET (cifrado),
PICPAY_AMBIENTE (producao | staging), PICPAY_WEBHOOK_AUTH (opcional, cifrado:
o token do painel, conferido no cabeçalho Authorization) e
PICPAY_WEBHOOK_TOKEN (gerado; vai no caminho da URL do webhook).
"""

import secrets
import threading
import time
from typing import Optional

import requests

from base.cripto import cifrar, decifrar
from cfg.config import Config
from infra.repositories import configRepository

_BASES = {
    "producao": "https://ecommerce-api.svcp.picpay.com",
    "staging": "https://ecommerce-api.svcp.ppay.me",
}
_TIMEOUT = 25

_CLIENT_ID = "PICPAY_CLIENT_ID"
_CLIENT_SECRET = "PICPAY_CLIENT_SECRET"
_AMBIENTE = "PICPAY_AMBIENTE"
_WEBHOOK_AUTH = "PICPAY_WEBHOOK_AUTH"
_TOKEN = "PICPAY_WEBHOOK_TOKEN"

# Validade pedida para o QR Code. A doc não informa o máximo: se o PicPay
# recusar, a cobrança é refeita com a validade padrão dele (15 min). A página
# de pagamento gera um QR novo sempre que o anterior expirou.
VALIDADE_QR = 24 * 3600

# Token OAuth em memória (vale 5 min; o serviço roda com 1 worker).
_cache = {"token": None, "expira": 0.0, "chave": None}
_trava = threading.Lock()


class PicPayErro(Exception):
    def __init__(self, msg: str, http: int = 0):
        super().__init__(msg)
        self.http = http


def ambiente() -> str:
    return configRepository.ler(_AMBIENTE) or "producao"


def _base() -> str:
    return _BASES.get(ambiente(), _BASES["producao"])


def client_id() -> str:
    return (configRepository.ler(_CLIENT_ID) or "").strip()


def _client_secret() -> str:
    return decifrar(configRepository.ler(_CLIENT_SECRET))


def webhook_auth() -> str:
    return decifrar(configRepository.ler(_WEBHOOK_AUTH))


def token_webhook() -> str:
    token = configRepository.ler(_TOKEN)
    if not token:
        token = secrets.token_urlsafe(24)
        configRepository.gravar(_TOKEN, token)
    return token


def webhook_url() -> Optional[str]:
    base = Config.API_PUBLIC_URL
    if not base:
        return None
    return f"{base}/picpay/webhook/{token_webhook()}"


def configurado() -> bool:
    return bool(client_id() and _client_secret())


def status() -> dict:
    url = webhook_url()
    quando = configRepository.atualizado_em(_CLIENT_ID)
    return {
        "configurado": configurado(),
        "client_id": client_id(),
        "ambiente": ambiente(),
        "tem_webhook_auth": bool(webhook_auth()),
        "webhook_url": url,
        "webhook_ok": bool(url),
        "atualizado_em": quando.strftime("%d/%m/%Y %H:%M") if quando else None,
    }


def salvar_config(novo_client_id: str, client_secret: Optional[str], novo_ambiente: str,
                  auth_webhook: Optional[str]) -> None:
    """client_secret / auth_webhook: None mantém o atual; "" remove."""
    cid = (novo_client_id or "").strip()
    if len(cid) > 200 or any(c.isspace() for c in cid):
        raise PicPayErro("client_id inválido (copie do Painel PicPay Empresas, sem espaços).")
    amb = (novo_ambiente or "producao").strip().lower()
    if amb not in _BASES:
        raise PicPayErro("Ambiente inválido (producao ou staging).")
    configRepository.gravar(_CLIENT_ID, cid or None)
    configRepository.gravar(_AMBIENTE, amb)
    if client_secret is not None:
        s = client_secret.strip()
        configRepository.gravar(_CLIENT_SECRET, cifrar(s) if s else None)
    if auth_webhook is not None:
        a = auth_webhook.strip()
        configRepository.gravar(_WEBHOOK_AUTH, cifrar(a) if a else None)
    _cache["token"] = None
    token_webhook()


# ------------------------------------------------------------------ HTTP
def _detalhe(r: requests.Response) -> str:
    try:
        dados = r.json()
    except ValueError:
        return (r.text or "")[:300]
    if isinstance(dados, dict):
        partes = [str(dados.get(k)) for k in ("message", "error_description", "error", "details",
                                               "errors") if dados.get(k)]
        if partes:
            return " · ".join(partes)[:300]
    return str(dados)[:300]


def _token() -> str:
    cid, segredo = client_id(), _client_secret()
    if not (cid and segredo):
        raise PicPayErro("Configure o client_id e o client_secret do PicPay em Integrações.")
    chave = (cid, segredo, ambiente())
    with _trava:
        if _cache["token"] and _cache["chave"] == chave and time.time() < _cache["expira"]:
            return _cache["token"]
        try:
            r = requests.post(f"{_base()}/oauth2/token", timeout=_TIMEOUT, json={
                "grant_type": "client_credentials", "client_id": cid, "client_secret": segredo,
            })
        except requests.RequestException as ex:
            raise PicPayErro(f"Sem conexão com o PicPay ({ex.__class__.__name__}).")
        if not r.ok:
            raise PicPayErro(f"PicPay recusou as credenciais (HTTP {r.status_code}): {_detalhe(r)}",
                             r.status_code)
        dados = r.json() if r.content else {}
        token = dados.get("access_token")
        if not token:
            raise PicPayErro("O PicPay não devolveu o token de acesso.")
        validade = int(dados.get("expires_in") or 300)
        _cache.update(token=token, chave=chave, expira=time.time() + max(validade - 30, 30))
        return token


def _chamar(metodo: str, caminho: str, corpo: Optional[dict] = None) -> dict:
    for tentativa in (1, 2):
        headers = {"Authorization": f"Bearer {_token()}", "Accept": "application/json"}
        try:
            r = requests.request(metodo, f"{_base()}{caminho}", json=corpo, headers=headers,
                                 timeout=_TIMEOUT)
        except requests.RequestException as ex:
            raise PicPayErro(f"Sem conexão com o PicPay ({ex.__class__.__name__}).")
        if r.status_code == 401 and tentativa == 1:
            _cache["token"] = None   # token vencido antes da hora: pede outro
            continue
        if not r.ok:
            raise PicPayErro(f"PicPay recusou (HTTP {r.status_code}): {_detalhe(r)}", r.status_code)
        try:
            dados = r.json()
        except ValueError:
            dados = {}
        return dados if isinstance(dados, dict) else {"dados": dados}
    raise PicPayErro("PicPay recusou o token de acesso.", 401)


# -------------------------------------------------------------- cobrança
def _cliente_picpay(cliente: Optional[dict]) -> Optional[dict]:
    """Dados do pagador no formato do PicPay; só vai se estiver completo
    (nome, e-mail e CPF/CNPJ), senão a cobrança sai sem pagador."""
    if not cliente:
        return None
    import re

    nome = re.sub(r"[^\w &]", " ", cliente.get("nome") or "", flags=re.UNICODE)
    nome = re.sub(r"[_\s]+", " ", nome).strip()[:100]
    doc = "".join(c for c in (cliente.get("documento") or "") if c.isdigit())
    email = (cliente.get("email") or "").strip()
    if not (nome and email and len(doc) in (11, 14)):
        return None
    dados = {"name": nome, "email": email, "documentType": "CPF" if len(doc) == 11 else "CNPJ",
             "document": doc}
    fone = "".join(c for c in (cliente.get("telefone") or "") if c.isdigit())
    if len(fone) in (10, 11):
        dados["phone"] = {"countryCode": "55", "areaCode": fone[:2], "number": fone[2:],
                          "type": "MOBILE" if len(fone) == 11 else "COMMERCIAL"}
    return dados


def criar_cobranca(merchant_charge_id: str, valor: float, descricao: str,
                   cliente: Optional[dict] = None) -> dict:
    """Cria a cobrança Pix. Devolve {id, emv, status, validade_s}."""
    centavos = int(round(valor * 100))
    if centavos < 1:
        raise PicPayErro("Valor da cobrança inválido.")
    corpo = {
        "paymentSource": "GATEWAY",
        "merchantChargeId": merchant_charge_id,
        "transactions": [{"paymentType": "PIX", "amount": centavos,
                          "softDescriptor": (descricao or "Servicos")[:22]}],
        "pix": {"expiration": VALIDADE_QR},
    }
    pagador = _cliente_picpay(cliente)
    if pagador:
        corpo["customer"] = pagador
    try:
        dados = _chamar("POST", "/charge/pix", corpo)
        validade = VALIDADE_QR
    except PicPayErro as ex:
        if ex.http not in (400, 422):
            raise
        # Validade (ou pagador) não aceita: tenta no padrão do PicPay.
        corpo.pop("pix", None)
        corpo.pop("customer", None)
        dados = _chamar("POST", "/charge/pix", corpo)
        validade = 900
    emv = qr_code(dados)
    if not emv:
        raise PicPayErro("O PicPay criou a cobrança mas não devolveu o código Pix.")
    return {"id": dados.get("merchantChargeId") or merchant_charge_id, "emv": emv,
            "status": dados.get("chargeStatus"), "validade_s": validade}


def consultar_cobranca(merchant_charge_id: str) -> dict:
    return _chamar("GET", f"/charge/{merchant_charge_id}")


def qr_code(cobranca: dict) -> Optional[str]:
    for t in cobranca.get("transactions") or []:
        emv = ((t or {}).get("pix") or {}).get("qrCode")
        if emv:
            return emv
    return None


def transacao_pix(cobranca: dict) -> dict:
    """A transação Pix da cobrança (a paga, se houver)."""
    trs = [t for t in (cobranca.get("transactions") or []) if isinstance(t, dict)]
    pagas = [t for t in trs if str(t.get("transactionStatus") or "").upper() == "PAID"]
    return (pagas or trs or [{}])[0]


def esta_paga(cobranca: dict) -> bool:
    return str(cobranca.get("chargeStatus") or "").upper() == "PAID"


def esta_pendente(cobranca: dict) -> bool:
    """QR ainda pagável (não pago, não expirado, não cancelado)."""
    if str(cobranca.get("chargeStatus") or "").upper() in (
            "PAID", "CANCELED", "DENIED", "ERROR", "REFUNDED", "CHARGEBACK", "PARTIAL"):
        return False
    situacao = str(transacao_pix(cobranca).get("transactionStatus") or "").upper()
    return situacao in ("", "PENDING", "CREATED", "WAITING")
