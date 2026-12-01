"""Cliente da API do banco Cora.

Docs: https://developers.cora.com.br/docs/instrucoes-iniciais
Dois modos, escolhidos pelo .env:

Integração Direta (mTLS) — CORA_CLIENT_ID + CORA_CERT_PATH/CORA_KEY_PATH
  Token: POST matls-clients.api[.stage].cora.com.br/token (client_credentials)

Parceria Cora (OAuth) — CORA_CLIENT_ID "app-..." + CORA_CLIENT_SECRET
  1. Consentimento único do titular: {base}/oauth/authorize?client_id&
     response_type=code&redirect_uri&scopes=account  -> volta com ?code (60 s)
  2. POST {base}/oauth/token (Basic client_id:secret) grant_type=
     authorization_code -> access_token (24 h) + refresh_token (sem prazo; a
     sessão cai após 60 dias sem uso). Cada refresh devolve um refresh_token
     novo, que é o que fica guardado (tb_config).
  base: partners.stage.cora.com.br (testes) / partners.cora.com.br (produção)
  (até 04/12/2026 era api[.stage].cora.com.br). A Cora só aceita chamadas
  dos IPs de origem cadastrados no Cora Web (Parceria Cora > Indicar IP).

Extrato (os dois): GET {base}/bank-statement/statement?start&end&type=CREDIT|DEBIT&
page&perPage — valores em CENTAVOS; entry.transaction.counterParty {name, identity}.
CREDIT vira recebimento (e conta a receber); DEBIT vira conta a pagar.

Cobrança (escopo `invoice`): POST {base}/v2/invoices/ (Idempotency-Key)
-> boleto registrado + Pix (payment_forms BANK_SLIP, PIX); valores em
CENTAVOS, mínimo 500. GET/DELETE {base}/v2/invoices/{id}. O pagamento chega
pelo webhook registrado em POST {base}/endpoints {url, resource "invoice",
trigger "paid"}: POST sem corpo, com os cabeçalhos webhook-event-type
("invoice.PAID") e webhook-resource-id ("inv_..."); o estado é conferido em
GET /v2/invoices/{id} (status PAID, total_paid, occurrence_date).
"""

import secrets
import sys
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import requests

from cfg.config import Config
from infra.repositories import configRepository

_TIMEOUT = 40
_POR_PAGINA = 200


class CoraErro(Exception):
    pass


class CoraNaoAutorizado(CoraErro):
    """Parceria sem consentimento (ou sessão expirada): precisa 'Conectar Cora'."""


_token = {"valor": None, "expira": 0.0}
_lock = threading.Lock()


def _chave_refresh() -> str:
    return f"CORA_REFRESH_TOKEN_{Config.CORA_AMBIENTE.upper()}"


def _caminho(p: str) -> str:
    caminho = Path(p)
    if not caminho.is_absolute():
        caminho = Path(__file__).resolve().parent.parent / caminho
    return str(caminho)


def _exige_client_id() -> None:
    if not Config.CORA_CLIENT_ID:
        raise CoraErro("Integração Cora não configurada: defina CORA_CLIENT_ID no .env.")


def _cert():
    """Certificado do mTLS (só Integração Direta)."""
    if Config.cora_parceria():
        return None
    _exige_client_id()
    cert, chave = _caminho(Config.CORA_CERT_PATH), _caminho(Config.CORA_KEY_PATH)
    for arq in (cert, chave):
        if not Path(arq).exists():
            raise CoraErro(f"Arquivo da integração Cora não encontrado: {arq}")
    return cert, chave


def _post_token(dados: dict) -> dict:
    """POST no endpoint de token do modo atual; devolve o JSON."""
    try:
        if Config.cora_parceria():
            r = requests.post(
                f"{Config.cora_base_url()}/oauth/token",
                auth=(Config.CORA_CLIENT_ID, Config.CORA_CLIENT_SECRET),
                data=dados,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=_TIMEOUT,
            )
        else:
            r = requests.post(
                f"{Config.cora_base_url()}/token",
                cert=_cert(),
                data={**dados, "client_id": Config.CORA_CLIENT_ID},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=_TIMEOUT,
            )
    except requests.RequestException as ex:
        raise CoraErro(f"Sem conexão com o Cora ({ex.__class__.__name__}).")
    if not r.ok:
        corpo = r.text[:300]
        if Config.cora_parceria() and r.status_code in (400, 401) and "invalid_grant" in corpo:
            raise CoraNaoAutorizado(
                "A autorização do Cora expirou ou foi revogada. Clique em 'Conectar Cora'."
            )
        raise CoraErro(f"Cora recusou a autenticação (HTTP {r.status_code}): {corpo}")
    return r.json()


def _guardar(dados: dict) -> str:
    _token["valor"] = dados["access_token"]
    _token["expira"] = time.time() + int(dados.get("expires_in") or 3600)
    if dados.get("refresh_token"):
        configRepository.gravar(_chave_refresh(), dados["refresh_token"])
    return _token["valor"]


def _obter_token() -> str:
    with _lock:
        if _token["valor"] and time.time() < _token["expira"] - 60:
            return _token["valor"]
        _exige_client_id()
        if not Config.cora_parceria():
            return _guardar(_post_token({"grant_type": "client_credentials"}))
        refresh = configRepository.ler(_chave_refresh())
        if not refresh:
            raise CoraNaoAutorizado("Cora ainda não autorizado. Clique em 'Conectar Cora'.")
        return _guardar(_post_token({"grant_type": "refresh_token", "refresh_token": refresh}))


# ---------------------------------------------------------------- consentimento
def url_autorizacao(state: str) -> str:
    _exige_client_id()
    if not Config.cora_parceria():
        raise CoraErro("A Integração Direta não usa consentimento.")
    if not Config.CORA_REDIRECT_URI:
        raise CoraErro("Defina CORA_REDIRECT_URI no .env (a mesma cadastrada no app Cora).")
    q = urlencode({
        "client_id": Config.CORA_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": Config.CORA_REDIRECT_URI,
        # account = extrato; invoice = emissão de boletos (cobrança)
        "scopes": "account invoice",
        "state": state,
    })
    return f"{Config.cora_base_url()}/oauth/authorize?{q}"


def concluir_autorizacao(code: str) -> None:
    """Troca o code do consentimento pelos tokens e guarda o refresh token."""
    with _lock:
        _guardar(_post_token({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": Config.CORA_REDIRECT_URI,
        }))


def desconectar() -> None:
    with _lock:
        configRepository.gravar(_chave_refresh(), None)
        _token["valor"] = None


def status() -> dict:
    parceria = Config.cora_parceria()
    configurado = bool(Config.CORA_CLIENT_ID) and (
        parceria or (bool(Config.CORA_CERT_PATH) and bool(Config.CORA_KEY_PATH))
    )
    autorizado = configurado and (
        not parceria or bool(configRepository.ler(_chave_refresh()))
    )
    quando = configRepository.atualizado_em(_chave_refresh()) if parceria else None
    return {
        "modo": "parceria" if parceria else "direta",
        "ambiente": Config.CORA_AMBIENTE,
        "configurado": configurado,
        "autorizado": autorizado,
        "precisa_consentimento": parceria,
        "renovado_em": quando.strftime("%d/%m/%Y %H:%M") if quando else None,
    }


# ---------------------------------------------------------------- extrato
def _get(caminho: str, params: dict) -> dict:
    for tentativa in (1, 2):
        try:
            r = requests.get(
                f"{Config.cora_base_url()}{caminho}",
                cert=_cert(),
                params=params,
                headers={"Authorization": f"Bearer {_obter_token()}"},
                timeout=_TIMEOUT,
            )
        except requests.RequestException as ex:
            raise CoraErro(f"Sem conexão com o Cora ({ex.__class__.__name__}).")
        if r.status_code == 401 and tentativa == 1:
            _token["valor"] = None  # token expirou antes do previsto: renova e repete
            continue
        if not r.ok:
            raise CoraErro(f"Erro no Cora (HTTP {r.status_code}): {r.text[:300]}")
        return r.json()
    raise CoraErro("Cora recusou o token de acesso.")


def _req(metodo: str, caminho: str, corpo: Optional[dict] = None,
         idempotente: bool = False) -> requests.Response:
    """Chamada autenticada (POST/GET/DELETE) com renovação do token em 401."""
    chave = str(uuid.uuid4()) if idempotente else None
    for tentativa in (1, 2):
        headers = {"Authorization": f"Bearer {_obter_token()}", "Accept": "application/json"}
        if corpo is not None:
            headers["Content-Type"] = "application/json"
        if chave:
            headers["Idempotency-Key"] = chave  # a mesma na repetição: não duplica
        try:
            r = requests.request(metodo, f"{Config.cora_base_url()}{caminho}", cert=_cert(),
                                 json=corpo, headers=headers, timeout=_TIMEOUT)
        except requests.RequestException as ex:
            raise CoraErro(f"Sem conexão com o Cora ({ex.__class__.__name__}).")
        if r.status_code == 401 and tentativa == 1:
            _token["valor"] = None
            continue
        return r
    return r


def _erro_resposta(r: requests.Response, acao: str) -> CoraErro:
    texto = r.text[:400]
    if r.status_code in (401, 403):
        return CoraNaoAutorizado(
            f"O Cora recusou {acao} (HTTP {r.status_code}). Clique em 'Conectar Cora' de novo e "
            "aprove também a emissão de boletos; se continuar, peça ao Cora a liberação do "
            "escopo 'invoice' para o aplicativo.")
    try:
        dados = r.json()
        erros = dados.get("errors") or []
        if erros:
            texto = "; ".join(str(e.get("message") or e) for e in erros if e)
        elif dados.get("message"):
            texto = str(dados["message"])
    except ValueError:
        pass
    return CoraErro(f"O Cora recusou {acao} (HTTP {r.status_code}): {texto}")


def criar_boleto(corpo: dict) -> dict:
    r = _req("POST", "/v2/invoices/", corpo, idempotente=True)
    if not r.ok:
        raise _erro_resposta(r, "a emissão do boleto")
    return r.json()


def consultar_boleto(id_boleto: str) -> dict:
    r = _req("GET", f"/v2/invoices/{id_boleto}")
    if not r.ok:
        raise _erro_resposta(r, "a consulta do boleto")
    return r.json()


def cancelar_boleto(id_boleto: str) -> None:
    r = _req("DELETE", f"/v2/invoices/{id_boleto}")
    if r.status_code not in (200, 204):
        raise _erro_resposta(r, "o cancelamento do boleto")


# ---------------------------------------------------------------- webhook
_WEBHOOK_TOKEN = "CORA_WEBHOOK_TOKEN"


def token_webhook() -> str:
    token = configRepository.ler(_WEBHOOK_TOKEN)
    if not token:
        token = secrets.token_urlsafe(24)
        configRepository.gravar(_WEBHOOK_TOKEN, token)
    return token


def webhook_url() -> Optional[str]:
    base = Config.API_PUBLIC_URL
    return f"{base}/cora/webhook/{token_webhook()}" if base else None


def _chave_endpoint() -> str:
    return f"CORA_WEBHOOK_ENDPOINT_{Config.CORA_AMBIENTE.upper()}"


def garantir_webhook() -> bool:
    """Registra no Cora (uma vez por ambiente/URL) o aviso de boleto pago.
    Devolve False se não houver URL pública ou o registro falhar."""
    url = webhook_url()
    if not url:
        return False
    registrado = configRepository.ler(_chave_endpoint()) or ""
    if registrado.endswith("|" + url):
        return True
    r = _req("POST", "/endpoints", {"url": url, "resource": "invoice", "trigger": "paid"},
             idempotente=True)
    if not r.ok:
        print(f"[cora] registro do webhook falhou: HTTP {r.status_code} {r.text[:300]}",
              file=sys.stderr)
        return False
    try:
        id_endpoint = r.json().get("id") or "?"
    except ValueError:
        id_endpoint = "?"
    configRepository.gravar(_chave_endpoint(), f"{id_endpoint}|{url}")
    return True


def webhook_registrado() -> bool:
    url = webhook_url()
    return bool(url) and (configRepository.ler(_chave_endpoint()) or "").endswith("|" + url)


def entradas(inicio: date, fim: date) -> list:
    """Todas as entradas (CREDIT) do período, já paginadas.

    Devolve a lista crua de `entries` do extrato.
    """
    return _extrato(inicio, fim, "CREDIT")


def saidas(inicio: date, fim: date) -> list:
    """Todas as saídas (DEBIT) do período — alimentam o contas a pagar."""
    return _extrato(inicio, fim, "DEBIT")


def _extrato(inicio: date, fim: date, tipo: str) -> list:
    def pagina_(n: int) -> list:
        dados = _get(
            "/bank-statement/statement",
            {
                "start": inicio.isoformat(),
                "end": fim.isoformat(),
                "type": tipo,
                "page": n,
                "perPage": _POR_PAGINA,
                "aggr": "false",
            },
        )
        return dados.get("entries") or []

    # A doc do Cora diz page default 1 na referência e "começa em 0" na seção
    # de paginação. Se a página 1 vier vazia, tenta a 0 e segue nessa base.
    # Duplicados (se a base for outra) são descartados pelo id da entry.
    todas: list = []
    vistos: set = set()
    pagina = 1
    lote = pagina_(pagina)
    if not lote:
        pagina = 0
        lote = pagina_(pagina)
    while True:
        for e in lote:
            chave = e.get("id") or id(e)
            if chave not in vistos:
                vistos.add(chave)
                todas.append(e)
        if len(lote) < _POR_PAGINA:
            break
        pagina += 1
        if pagina > 200:  # trava de segurança contra paginação que não termina
            break
        lote = pagina_(pagina)
    return todas
