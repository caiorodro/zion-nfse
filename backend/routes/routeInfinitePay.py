"""InfinitePay: configuração e cobrança (logado) + webhook (público).

O webhook não tem assinatura na InfinitePay; a proteção é o token secreto no
caminho da URL e a conferência de cada pagamento em /payment_check.
"""

from dataclasses import dataclass
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from base.authentication import usuario_atual
from models.conta import Cobranca
from views.infinitepay import InfinitePayView

router = APIRouter(prefix="/infinitepay", tags=["infinitepay"])


@dataclass
class ConfigInfinitePay:
    HANDLE: str = ""
    API_KEY: Optional[str] = None   # None mantém a atual; "" remove


@router.get("/status", dependencies=[Depends(usuario_atual)])
def status() -> dict:
    return InfinitePayView().status()


@router.post("/config", dependencies=[Depends(usuario_atual)])
def salvar_config(dados: ConfigInfinitePay) -> dict:
    return InfinitePayView().salvar_config(dados.HANDLE, dados.API_KEY)


@router.post("/cobranca/{id_conta}", dependencies=[Depends(usuario_atual)])
def cobrar(id_conta: int, opcoes: Optional[Cobranca] = None) -> dict:
    """Gera (ou devolve) o link. Com `opcoes`, grava também se a NFS-e deve
    ser emitida sozinha no pagamento (emitente e descrição já confirmados)."""
    return InfinitePayView().cobrar(id_conta, opcoes)


@router.post("/webhook/{token}", include_in_schema=False)
async def webhook(token: str, request: Request, tarefas: BackgroundTasks) -> dict:
    try:
        corpo = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="JSON inválido.")
    if not isinstance(corpo, dict):
        raise HTTPException(status_code=400, detail="JSON inválido.")
    # A view faz I/O bloqueante (banco e InfinitePay): roda fora do event loop.
    from starlette.concurrency import run_in_threadpool

    resposta = await run_in_threadpool(InfinitePayView().webhook, token, corpo)
    id_conta = resposta.pop("emitir_conta", None)
    if id_conta:
        # Roda depois da resposta (função síncrona -> threadpool do Starlette).
        tarefas.add_task(InfinitePayView().emitir_nfse_da_conta, id_conta)
        resposta["nfse"] = "emitindo"
    return resposta
