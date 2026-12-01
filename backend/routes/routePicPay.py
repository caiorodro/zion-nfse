"""PicPay: configuração e cobrança (logado) + aviso de pagamento (público).

O aviso do PicPay não tem assinatura; a proteção é o token secreto no caminho
da URL, o token do painel no cabeçalho Authorization (se configurado) e a
conferência de cada cobrança em GET /charge/{id}.
"""

from dataclasses import dataclass
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from base.authentication import usuario_atual
from models.conta import Cobranca
from views.picpay import PicPayView

router = APIRouter(prefix="/picpay", tags=["picpay"])


@dataclass
class ConfigPicPay:
    CLIENT_ID: str = ""
    CLIENT_SECRET: Optional[str] = None   # None mantém o atual; "" remove
    AMBIENTE: str = "producao"            # producao | staging
    WEBHOOK_AUTH: Optional[str] = None    # token do painel; None mantém, "" remove


@router.get("/status", dependencies=[Depends(usuario_atual)])
def status() -> dict:
    return PicPayView().status()


@router.post("/config", dependencies=[Depends(usuario_atual)])
def salvar_config(dados: ConfigPicPay) -> dict:
    return PicPayView().salvar_config(dados.CLIENT_ID, dados.CLIENT_SECRET, dados.AMBIENTE,
                                      dados.WEBHOOK_AUTH)


@router.post("/testar", dependencies=[Depends(usuario_atual)])
def testar() -> dict:
    return PicPayView().testar()


@router.post("/cobranca/{id_conta}", dependencies=[Depends(usuario_atual)])
def cobrar(id_conta: int, opcoes: Optional[Cobranca] = None) -> dict:
    """Gera (ou devolve) a cobrança Pix da conta a receber."""
    return PicPayView().cobrar(id_conta, opcoes)


@router.post("/cobranca/{id_conta}/consultar", dependencies=[Depends(usuario_atual)])
def consultar(id_conta: int, tarefas: BackgroundTasks) -> dict:
    """Confere agora no PicPay se a cobrança foi paga (se o aviso não chegou)."""
    resposta = PicPayView().consultar(id_conta)
    agendar_nfse(resposta, tarefas)
    return resposta


@router.post("/webhook/{token}", include_in_schema=False)
async def webhook(token: str, request: Request, tarefas: BackgroundTasks) -> dict:
    try:
        corpo = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="JSON inválido.")
    if not isinstance(corpo, dict):
        raise HTTPException(status_code=400, detail="JSON inválido.")
    from starlette.concurrency import run_in_threadpool

    resposta = await run_in_threadpool(PicPayView().webhook, token,
                                       request.headers.get("authorization", ""), corpo)
    agendar_nfse(resposta, tarefas)
    return resposta


def agendar_nfse(resposta: dict, tarefas: BackgroundTasks) -> None:
    id_conta = resposta.pop("emitir_conta", None)
    if id_conta:
        from views.infinitepay import emitir_nfse_da_conta

        tarefas.add_task(emitir_nfse_da_conta, id_conta)
        resposta["nfse"] = "emitindo"
