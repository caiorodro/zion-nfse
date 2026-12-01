"""WhatsApp: conexão do número (QR Code) e envio da cobrança ao cliente."""

import re

from fastapi import HTTPException, status

from base.qBase import qBase
from infra.repositories import configRepository
from infra.repositories.contaRepository import ContaRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.schema import agora
from integracoes import whatsapp
from models.conta import ABERTA

_MODELO = "WHATSAPP_MSG_COBRANCA"
MODELO_PADRAO = (
    "Olá, {cliente}! Tudo bem?\n\n"
    "Segue a cobrança de *{empresa}*:\n"
    "{descricao}\n"
    "Valor: *{valor}*\n"
    "Vencimento: {vencimento}\n\n"
    "Para pagar ({formas}), acesse:\n{link}\n\n"
    "Qualquer dúvida, é só responder esta mensagem."
)


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _br(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


class WhatsappView:
    def __init__(self):
        self.qBase = qBase()
        self._contas = ContaRepository()

    def status(self) -> dict:
        if not whatsapp.configurado():
            return {"configurado": False, "estado": "desconfigurado", "conectado": False,
                    "numero": None, "modelo": self.modelo()}
        try:
            est = whatsapp.estado()
        except whatsapp.WhatsappErro as ex:
            return {"configurado": True, "estado": "erro", "conectado": False, "numero": None,
                    "erro": str(ex), "modelo": self.modelo()}
        return {"configurado": True, "estado": est, "conectado": est == "open",
                "numero": whatsapp.numero_conectado() if est == "open" else None,
                "modelo": self.modelo()}

    def conectar(self) -> dict:
        try:
            return whatsapp.conectar()
        except whatsapp.WhatsappErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)

    def desconectar(self) -> dict:
        try:
            whatsapp.desconectar()
        except whatsapp.WhatsappErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        return self.status()

    # ------------------------------------------------------------- modelo
    def modelo(self) -> str:
        return configRepository.ler(_MODELO) or MODELO_PADRAO

    def salvar_modelo(self, texto: str) -> dict:
        texto = (texto or "").strip()
        if texto and "{link}" not in texto:
            _erro("O modelo precisa ter {link} (o link de pagamento).")
        configRepository.gravar(_MODELO, texto[:2000] or None)
        return {"modelo": self.modelo()}

    # ------------------------------------------------------------ cobrança
    def _conta_cobravel(self, id_conta: int):
        k = self._contas.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        if k.STATUS != ABERTA:
            _erro("Só contas abertas podem ser cobradas.", status.HTTP_409_CONFLICT)
        if not k.LINK_PAGAMENTO:
            _erro("Gere a cobrança (InfinitePay ou Cora) antes de enviar pelo WhatsApp.")
        return k

    def previa(self, id_conta: int) -> dict:
        k = self._conta_cobravel(id_conta)
        emit = EmitenteRepository().buscar(k.ID_EMITENTE) if k.ID_EMITENTE else None
        emit = emit or EmitenteRepository().buscar_padrao()
        cora = (k.COBRANCA_ORIGEM or "") == "CORA"
        venc = k.COBRANCA_VENCIMENTO or k.DATA_VENCIMENTO
        # MEI vem com o CNPJ no começo do nome ("30.030.722 FULANA"): tira.
        nome = re.sub(r"^[\d.\-/\s]+", "", (k.RAZAO_SOCIAL or k.NOME_PESSOA or "").strip())
        campos = {
            "cliente": nome.title() or "cliente",
            "empresa": (emit.NOME_FANTASIA or emit.RAZAO_SOCIAL) if emit else "",
            "descricao": k.DESCRICAO or "",
            "valor": _br(self.qBase.toFloat(k.VALOR)),
            "vencimento": venc.strftime("%d/%m/%Y"),
            "link": k.LINK_PAGAMENTO,
            "formas": ("Pix ou boleto" if cora else
                       "Pix" if k.COBRANCA_ORIGEM == "PICPAY" else "Pix ou cartão"),
        }
        try:
            texto = self.modelo().format(**campos)
        except (KeyError, IndexError, ValueError):
            texto = MODELO_PADRAO.format(**campos)  # modelo salvo com campo inválido
        return {"telefone": k.TELEFONE_CLIENTE or "", "mensagem": texto,
                "enviado_em": k.WHATSAPP_ENVIADO_EM.strftime("%d/%m/%Y %H:%M")
                if k.WHATSAPP_ENVIADO_EM else None}

    def enviar_cobranca(self, id_conta: int, telefone: str = "", mensagem: str = "") -> dict:
        previa = self.previa(id_conta)
        fone = (telefone or "").strip() or previa["telefone"]
        if not fone:
            _erro("O cliente não tem telefone cadastrado: informe o número.")
        texto = (mensagem or "").strip() or previa["mensagem"]
        try:
            whatsapp.enviar_texto(fone, texto[:4000])
        except whatsapp.WhatsappErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        self._contas.gravar_campos(id_conta, {"WHATSAPP_ENVIADO_EM": agora()}, agora())
        return {"ok": True, "numero": whatsapp.numero_whatsapp(fone)}
