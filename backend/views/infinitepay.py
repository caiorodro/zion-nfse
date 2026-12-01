"""InfinitePay: configuração, cobrança de uma conta a receber por link de
pagamento e recebimento do pagamento pelo webhook.

Fluxo: conta a receber -> "Cobrar via InfinitePay" (gera o link) -> o
cliente paga -> webhook -> conferência em /payment_check -> vira recebimento
(origem INFINITEPAY) e a conta é baixada. Se a conta já tiver NFS-e, o
recebimento já nasce ligado a ela; senão aparece em Recebimentos "a faturar".
"""

import hmac
import secrets
import sys

from fastapi import HTTPException, status

from base.qBase import qBase
from infra import db
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.contaRepository import ContaRepository
from infra.repositories.recebimentoRepository import RecebimentoRepository
from infra.schema import agora
from integracoes import infinitepay
from models.conta import (
    ABERTA, EMISSAO_AGUARDANDO, EMISSAO_FALHOU, EMISSAO_FEITA, EMISSAO_NAO, PAGA, RECEBER,
    Cobranca,
)
from models.nfse import AUTORIZADA
from views.cobranca import ligar_recebimento_a_nota, opcoes_emissao


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


class InfinitePayView:
    def __init__(self):
        self.qBase = qBase()
        self._contas = ContaRepository()

    def status(self) -> dict:
        return infinitepay.status()

    def salvar_config(self, handle: str, api_key) -> dict:
        try:
            infinitepay.salvar_config(handle, api_key)
        except infinitepay.InfinitePayErro as ex:
            _erro(str(ex))
        return infinitepay.status()

    def cobrar(self, id_conta: int, op: Cobranca = None) -> dict:
        k = self._contas.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        if k.TIPO != RECEBER or k.STATUS != ABERTA:
            _erro("Só contas a receber abertas podem ser cobradas.", status.HTTP_409_CONFLICT)
        if k.COBRANCA_ID and (k.COBRANCA_ORIGEM or "INFINITEPAY") != "INFINITEPAY":
            _erro("Esta conta já tem cobrança " +
                  ("pelo PicPay." if k.COBRANCA_ORIGEM == "PICPAY" else "pelo Cora."),
                  status.HTTP_409_CONFLICT)
        if op is not None:
            self._contas.gravar_campos(id_conta, opcoes_emissao(k, op), agora())
        if k.LINK_PAGAMENTO and k.COBRANCA_ID:
            return {"url": k.LINK_PAGAMENTO, "nova": False,
                    "webhook_ok": bool(infinitepay.webhook_url())}

        cliente = None
        if k.ID_CLIENTE:
            c = ClienteRepository().buscar(k.ID_CLIENTE)
            if c is not None:
                fone = "".join(ch for ch in (c.TELEFONE or "") if ch.isdigit())
                cliente = {
                    "name": c.RAZAO_SOCIAL,
                    "email": c.EMAIL,
                    "phone_number": f"+55{fone}" if len(fone) in (10, 11) else None,
                }
        order_nsu = f"ZNFSE-{id_conta}-{secrets.token_hex(4)}"
        try:
            url = infinitepay.criar_link(order_nsu, k.DESCRICAO, self.qBase.toFloat(k.VALOR), cliente)
        except infinitepay.InfinitePayErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        self._contas.gravar_campos(id_conta, {"COBRANCA_ID": order_nsu, "LINK_PAGAMENTO": url[:500],
                                              "COBRANCA_ORIGEM": "INFINITEPAY"}, agora())
        return {"url": url, "nova": True, "webhook_ok": bool(infinitepay.webhook_url())}

    def webhook(self, token: str, corpo: dict) -> dict:
        esperado = infinitepay.token_webhook()
        if not hmac.compare_digest(token or "", esperado):
            _erro("Não encontrado.", status.HTTP_404_NOT_FOUND)

        order_nsu = str(corpo.get("order_nsu") or "")
        transaction_nsu = str(corpo.get("transaction_nsu") or "")
        slug = str(corpo.get("invoice_slug") or corpo.get("slug") or "")
        if not (order_nsu and transaction_nsu and slug):
            _erro("Webhook sem order_nsu/transaction_nsu/invoice_slug.")

        k = self._contas.por_cobranca(order_nsu)
        if k is None:
            # Cobrança que não é deste sistema: responde 200 para não haver retentativa.
            return {"ok": True, "ignorado": "cobrança desconhecida"}

        try:
            conf = infinitepay.conferir_pagamento(order_nsu, transaction_nsu, slug)
        except infinitepay.InfinitePayErro as ex:
            # Erro na conferência: 4xx/5xx faz a InfinitePay tentar de novo.
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        if not (conf.get("success") and conf.get("paid")):
            return {"ok": True, "pago": False}

        # Valor efetivamente pago (com os juros do parcelamento, se houver).
        centavos = (conf.get("paid_amount") or conf.get("amount")
                    or corpo.get("paid_amount") or corpo.get("amount") or 0)
        valor = round(int(centavos) / 100, 2)
        from views.recebimento import RecebimentoView

        metodo = {"pix": "PIX", "credit_card": "CARTAO"}.get(
            str(conf.get("capture_method") or corpo.get("capture_method") or ""), "INFINITEPAY")
        id_rec = RecebimentoView().registrar_externo(
            "INFINITEPAY", f"IP:{transaction_nsu}", agora(), valor,
            f"InfinitePay · {k.DESCRICAO}", id_cliente=k.ID_CLIENTE,
            nome=k.RAZAO_SOCIAL or k.NOME_PESSOA, doc=k.CNPJ or k.DOC_PESSOA, tipo=metodo,
        )

        baixada_aqui = k.STATUS == PAGA and k.ID_RECEBIMENTO == id_rec  # webhook repetido
        try:
            if k.STATUS == ABERTA:
                self._contas.gravar_campos(k.ID_CONTA, {
                    "STATUS": PAGA, "DATA_PAGAMENTO": agora().date(), "VALOR_PAGO": valor,
                    "ID_RECEBIMENTO": id_rec,
                }, agora())
                baixada_aqui = True
            if k.ID_NFSE and k.EMITIR_AO_RECEBER == EMISSAO_NAO:
                with db.transaction() as conn:
                    RecebimentoRepository().vincular_nfse_in(conn, id_rec, k.ID_NFSE)
        except Exception as ex:  # noqa: BLE001
            print(f"[infinitepay] baixa da conta {k.ID_CONTA}: {ex}", file=sys.stderr)
        resposta = {"ok": True, "pago": True, "id_recebimento": id_rec}
        if baixada_aqui and k.EMITIR_AO_RECEBER in (EMISSAO_AGUARDANDO, EMISSAO_FALHOU):
            # A rota agenda emitir_nfse_da_conta em segundo plano: o webhook
            # responde já e a InfinitePay não reenvia por demora da Sefin.
            resposta["emitir_conta"] = k.ID_CONTA
        return resposta

    def emitir_nfse_da_conta(self, id_conta: int) -> None:
        emitir_nfse_da_conta(id_conta)


def emitir_nfse_da_conta(id_conta: int) -> None:
    """Emite a NFS-e de uma conta paga por cobrança (InfinitePay ou Cora) com
    "Emitir a NFS-e ao receber". Roda em segundo plano; o resultado fica na
    conta (EMITIR_AO_RECEBER 3 emitida / 4 falhou + NFSE_AUTO_MSG). Se falhar,
    a nota fica como rascunho já confirmado, para emitir à mão em Notas."""
    from views.nfse import NfseView

    contas = ContaRepository()
    if not contas.reivindicar_emissao(id_conta, agora()):
        return  # outra chamada já está emitindo (ou já emitiu)
    msg = None
    try:
        notas = NfseView()
        nota = notas.preparar_automatica(id_conta)
        if nota["STATUS"] != AUTORIZADA:
            nota = notas.emitir(nota["ID_NFSE"])
        if nota["STATUS"] != AUTORIZADA:
            msg = nota.get("MENSAGEM_RETORNO") or "A nota não foi autorizada."
    except HTTPException as ex:
        msg = str(ex.detail)
    except Exception as ex:  # noqa: BLE001
        msg = f"{ex.__class__.__name__}: {ex}"
    if msg:
        print(f"[cobranca] NFS-e da conta {id_conta} falhou: {msg}", file=sys.stderr)
    try:
        contas.gravar_campos(id_conta, {
            "EMITIR_AO_RECEBER": EMISSAO_FALHOU if msg else EMISSAO_FEITA,
            "NFSE_AUTO_MSG": (msg or "")[:500] or None,
        }, agora())
        if not msg:
            ligar_recebimento_a_nota(id_conta)
    except Exception as ex:  # noqa: BLE001
        print(f"[cobranca] gravar resultado da conta {id_conta}: {ex}", file=sys.stderr)
