"""Conexão com o Cora (Parceria/OAuth): status, consentimento e callback.

O callback é público (o navegador volta do Cora sem o nosso token); a
proteção é o `state`, um JWT curto assinado com a SECRET_KEY e emitido só
para usuário logado em /cora/autorizar.
"""

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from base.authentication import usuario_atual
from cfg.config import Config
from integracoes import cora
from models.conta import Cobranca
from views.coraCobranca import CoraCobrancaView

router = APIRouter(prefix="/cora", tags=["cora"])

_FINALIDADE = "cora-consentimento"


@router.get("/status", dependencies=[Depends(usuario_atual)])
def status() -> dict:
    return cora.status()


@router.get("/autorizar", dependencies=[Depends(usuario_atual)])
def autorizar() -> dict:
    state = jwt.encode(
        {"fin": _FINALIDADE, "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        Config.SECRET_KEY,
        algorithm=Config.JWT_ALGORITHM,
    )
    try:
        return {"url": cora.url_autorizacao(state)}
    except cora.CoraErro as ex:
        raise HTTPException(status_code=400, detail=str(ex))


@router.post("/desconectar", dependencies=[Depends(usuario_atual)])
def desconectar() -> dict:
    cora.desconectar()
    return cora.status()


# ------------------------------------------------------------ cobrança
@router.post("/cobranca/{id_conta}", dependencies=[Depends(usuario_atual)])
def cobrar(id_conta: int, opcoes: Optional[Cobranca] = None) -> dict:
    """Emite (ou devolve) o boleto + Pix da conta a receber."""
    return CoraCobrancaView().cobrar(id_conta, opcoes)


@router.post("/cobranca/{id_conta}/consultar", dependencies=[Depends(usuario_atual)])
def consultar(id_conta: int, tarefas: BackgroundTasks) -> dict:
    """Confere agora no Cora se o boleto foi pago (se o aviso não chegou)."""
    resposta = CoraCobrancaView().consultar(id_conta)
    _agendar_nfse(resposta, tarefas)
    return resposta


@router.post("/webhook/{token}", include_in_schema=False)
async def webhook(token: str, request: Request, tarefas: BackgroundTasks) -> dict:
    """Aviso do Cora: POST sem corpo; o evento vem nos cabeçalhos."""
    from starlette.concurrency import run_in_threadpool

    resposta = await run_in_threadpool(
        CoraCobrancaView().webhook, token,
        request.headers.get("webhook-event-type", ""),
        request.headers.get("webhook-resource-id", ""),
    )
    _agendar_nfse(resposta, tarefas)
    return resposta


def _agendar_nfse(resposta: dict, tarefas: BackgroundTasks) -> None:
    id_conta = resposta.pop("emitir_conta", None)
    if id_conta:
        from views.infinitepay import emitir_nfse_da_conta

        tarefas.add_task(emitir_nfse_da_conta, id_conta)
        resposta["nfse"] = "emitindo"


# Página pública de pagamento (link enviado ao cliente)
router_pagar = APIRouter(tags=["pagamento"])


@router_pagar.get("/pagar/{token}", include_in_schema=False, response_class=HTMLResponse)
def pagar(token: str, tarefas: BackgroundTasks) -> HTMLResponse:
    from infra.repositories.contaRepository import ContaRepository

    k = ContaRepository().por_token_pagamento(token) if token else None
    if k is not None and k.COBRANCA_ORIGEM == "PICPAY":
        # PicPay: a página confere a cobrança e renova o QR se ele expirou.
        from views.picpay import PicPayView

        html, id_conta = PicPayView().pagina(k)
        _agendar_nfse({"emitir_conta": id_conta}, tarefas)
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})
    return HTMLResponse(CoraCobrancaView().pagina(token))


def _pagina(titulo: str, msg: str, ok: bool) -> HTMLResponse:
    cor = "#4E9A6F" if ok else "#C9564F"
    volta = escape(Config.FRONT_URL.rstrip("/") + "/recebimentos")
    html = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Zion NFS-e · Cora</title>
<style>body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#2E3349;color:#EDEFF5;font-family:system-ui,sans-serif;padding:16px}}
.c{{background:#363C56;border:1px solid #4A5170;border-radius:12px;padding:28px;max-width:440px}}
h1{{font-size:20px;margin:0 0 10px;color:{cor}}}p{{color:#A7ACC4;line-height:1.5}}
a{{display:inline-block;margin-top:12px;background:#FF7A45;color:#1A1208;padding:10px 16px;
border-radius:8px;text-decoration:none;font-weight:600}}</style></head>
<body><div class="c"><h1>{escape(titulo)}</h1><p>{escape(msg)}</p>
<a href="{volta}">Voltar ao Zion NFS-e</a></div></body></html>"""
    return HTMLResponse(html, status_code=200 if ok else 400)


@router.get("/callback", include_in_schema=False)
def callback(code: str = "", state: str = "", error: str = "", error_description: str = ""):
    if error:
        return _pagina("Autorização não concluída", error_description or error, False)
    try:
        dados = jwt.decode(state, Config.SECRET_KEY, algorithms=[Config.JWT_ALGORITHM])
        if dados.get("fin") != _FINALIDADE:
            raise jwt.InvalidTokenError()
    except jwt.InvalidTokenError:
        return _pagina("Link inválido ou expirado",
                       "Volte ao sistema e clique em 'Conectar Cora' de novo.", False)
    if not code:
        return _pagina("Autorização não concluída", "O Cora não devolveu o código.", False)
    try:
        cora.concluir_autorizacao(code)
    except cora.CoraErro as ex:
        return _pagina("Falha ao concluir a autorização", str(ex), False)
    return _pagina("Cora conectado",
                   "Autorização concluída. Já dá para sincronizar os recebimentos.", True)
