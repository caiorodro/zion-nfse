from dataclasses import dataclass

from fastapi import APIRouter, Depends

from base.authentication import usuario_atual
from models.conta import EnvioWhatsapp
from views.whatsapp import WhatsappView

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"], dependencies=[Depends(usuario_atual)])


@dataclass
class ModeloWhatsapp:
    MODELO: str = ""


@router.get("/status")
def status() -> dict:
    return WhatsappView().status()


@router.post("/conectar")
def conectar() -> dict:
    """Devolve o QR Code para ler no WhatsApp do celular."""
    return WhatsappView().conectar()


@router.post("/desconectar")
def desconectar() -> dict:
    return WhatsappView().desconectar()


@router.post("/modelo")
def salvar_modelo(dados: ModeloWhatsapp) -> dict:
    return WhatsappView().salvar_modelo(dados.MODELO)


@router.get("/cobranca/{id_conta}")
def previa(id_conta: int) -> dict:
    """Telefone do cliente e a mensagem pronta (para revisar antes de enviar)."""
    return WhatsappView().previa(id_conta)


@router.post("/cobranca/{id_conta}")
def enviar(id_conta: int, dados: EnvioWhatsapp) -> dict:
    return WhatsappView().enviar_cobranca(id_conta, dados.TELEFONE, dados.MENSAGEM)
