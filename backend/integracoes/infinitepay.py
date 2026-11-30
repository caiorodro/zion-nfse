"""Cliente do Checkout Integrado da InfinitePay.

Docs: https://www.infinitepay.io/checkout-documentacao

A API pública da InfinitePay NÃO tem extrato: só cria links de pagamento e
confere se um pagamento foi aprovado. Por isso os recebimentos daqui são os
das cobranças geradas pelo próprio sistema:

  1. POST https://api.checkout.infinitepay.io/links
     {handle, items:[{quantity, price (centavos), description}], order_nsu,
      webhook_url, customer?}  ->  JSON com a URL do checkout
  2. O cliente paga; a InfinitePay faz POST no webhook_url com
     {invoice_slug, amount, paid_amount, installments, capture_method,
      transaction_nsu, order_nsu, receipt_url, items}
  3. O webhook não tem assinatura: o pagamento é conferido em
     POST /payment_check {handle, order_nsu, transaction_nsu, slug}
     -> {success, paid, amount, paid_amount, installments, capture_method}

Pagamentos feitos fora dessas cobranças (maquininha, Pix direto, link criado
no app) não chegam pela API.

Configuração em tb_config: INFINITEPAY_HANDLE (InfiniteTag sem $),
INFINITEPAY_API_KEY (opcional, "inchk_...", cifrada) e
INFINITEPAY_WEBHOOK_TOKEN (gerado; vai no caminho da URL do webhook).
A URL pública da API vem de API_PUBLIC_URL no .env.
"""

import secrets
from typing import Optional

import requests

from base.cripto import cifrar, decifrar
from cfg.config import Config
from infra.repositories import configRepository

BASE = "https://api.checkout.infinitepay.io"
_TIMEOUT = 25

_HANDLE = "INFINITEPAY_HANDLE"
_API_KEY = "INFINITEPAY_API_KEY"
_TOKEN = "INFINITEPAY_WEBHOOK_TOKEN"


class InfinitePayErro(Exception):
    pass


def handle() -> str:
    return (configRepository.ler(_HANDLE) or "").strip()


def _api_key() -> str:
    return decifrar(configRepository.ler(_API_KEY))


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
    return f"{base}/infinitepay/webhook/{token_webhook()}"


def status() -> dict:
    h = handle()
    url = webhook_url()
    quando = configRepository.atualizado_em(_HANDLE)
    return {
        "configurado": bool(h),
        "handle": h,
        "tem_api_key": bool(_api_key()),
        "webhook_url": url,
        "webhook_ok": bool(url),
        "atualizado_em": quando.strftime("%d/%m/%Y %H:%M") if quando else None,
    }


def salvar_config(novo_handle: str, api_key: Optional[str]) -> None:
    """api_key None mantém a atual; "" remove."""
    h = (novo_handle or "").strip().lstrip("$").lower()
    if h and (len(h) > 60 or not all(c.isalnum() or c in "-_." for c in h)):
        raise InfinitePayErro("InfiniteTag inválida (use só a tag, sem $ e sem espaços).")
    chave = None if api_key is None else api_key.strip()
    if chave and not chave.startswith("inchk_"):
        raise InfinitePayErro("A chave de API do Checkout começa com 'inchk_'.")
    configRepository.gravar(_HANDLE, h or None)
    if chave is not None:
        configRepository.gravar(_API_KEY, cifrar(chave) if chave else None)
    token_webhook()


def _post(caminho: str, corpo: dict) -> dict:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    chave = _api_key()
    if chave:
        headers["X-Api-Key"] = chave
    try:
        r = requests.post(f"{BASE}{caminho}", json=corpo, headers=headers, timeout=_TIMEOUT)
    except requests.RequestException as ex:
        raise InfinitePayErro(f"Sem conexão com a InfinitePay ({ex.__class__.__name__}).")
    try:
        dados = r.json()
    except ValueError:
        dados = {}
    if not r.ok:
        detalhe = ""
        if isinstance(dados, dict):
            detalhe = str(dados.get("message") or dados.get("error") or dados.get("errors") or "")
        if "external_checkout_not_enabled" in (r.text or ""):
            detalhe = "o Checkout Integrado não está habilitado nesta conta InfinitePay"
        raise InfinitePayErro(
            f"InfinitePay recusou (HTTP {r.status_code}): {detalhe or r.text[:300]}"
        )
    return dados if isinstance(dados, dict) else {"dados": dados}


def _achar_url(dados) -> Optional[str]:
    """A doc não fixa o nome do campo com a URL do checkout: procura os
    nomes usuais e, por fim, qualquer URL https do checkout na resposta."""
    if isinstance(dados, dict):
        for chave in ("url", "link", "checkout_url", "payment_url", "short_url"):
            v = dados.get(chave)
            if isinstance(v, str) and v.startswith("http"):
                return v
        for v in dados.values():
            achada = _achar_url(v)
            if achada:
                return achada
    elif isinstance(dados, list):
        for v in dados:
            achada = _achar_url(v)
            if achada:
                return achada
    elif isinstance(dados, str) and dados.startswith("https://") and "infinitepay" in dados:
        return dados
    return None


def criar_link(order_nsu: str, descricao: str, valor: float, cliente: Optional[dict] = None) -> str:
    h = handle()
    if not h:
        raise InfinitePayErro("Configure a InfiniteTag em Integrações.")
    centavos = int(round(valor * 100))
    if centavos < 100:
        raise InfinitePayErro("A InfinitePay só aceita cobranças a partir de R$ 1,00.")
    corpo = {
        "handle": h,
        "order_nsu": order_nsu,
        "items": [{"quantity": 1, "price": centavos, "description": (descricao or "Serviço")[:120]}],
    }
    url_wh = webhook_url()
    if url_wh:
        corpo["webhook_url"] = url_wh
    if cliente:
        dados_cli = {k: v for k, v in cliente.items() if v}
        if dados_cli:
            corpo["customer"] = dados_cli
    url = _achar_url(_post("/links", corpo))
    if not url:
        raise InfinitePayErro("A InfinitePay criou a cobrança mas não devolveu o link.")
    return url


def conferir_pagamento(order_nsu: str, transaction_nsu: str, slug: str) -> dict:
    return _post("/payment_check", {
        "handle": handle(),
        "order_nsu": order_nsu,
        "transaction_nsu": transaction_nsu,
        "slug": slug,
    })
