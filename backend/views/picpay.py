"""PicPay: configuração, cobrança Pix de uma conta a receber e recebimento do
pagamento pelo aviso (webhook) ou pela consulta.

Fluxo: conta a receber -> "Gerar cobrança" (PicPay) -> POST /charge/pix -> a
conta guarda o merchantChargeId (COBRANCA_ID), o Pix copia e cola (PIX_EMV) e
o token da página pública /pagar/{token}, que é o link enviado ao cliente.

O QR Code do PicPay expira (pedimos 24 h; o padrão dele é 15 min). Ao abrir a
página, se o QR anterior expirou, uma cobrança nova é criada na hora (novo
merchantChargeId, mesma conta). O merchantChargeId leva o ID_CONTA
("ZNFSE-{id}-{aleatório}"), então o aviso de uma cobrança antiga ainda acha
a conta.

Pagamento: o aviso do PicPay ou "Consultar pagamento" conferem a cobrança em
GET /charge/{id}; paga -> vira recebimento (origem PICPAY) e a conta é
baixada. Como na InfinitePay, não há extrato: o recebimento nasce aqui.
"""

import hmac
import secrets
import sys
from datetime import date
from html import escape
from typing import Optional

from fastapi import HTTPException, status

from base.documento import so_digitos
from base.qBase import qBase
from infra import db
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.contaRepository import ContaRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.recebimentoRepository import RecebimentoRepository
from infra.schema import agora
from integracoes import picpay
from models.conta import (
    ABERTA, EMISSAO_AGUARDANDO, EMISSAO_FALHOU, EMISSAO_NAO, PAGA, RECEBER, Cobranca,
)
from views.cobranca import opcoes_emissao
from views.coraCobranca import _br, _fmt_doc, _html, _qr_svg, link_pagamento

ORIGEM = "PICPAY"
_NOMES = {"CORA": "pelo Cora", "INFINITEPAY": "pela InfinitePay", "PICPAY": "pelo PicPay"}


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _novo_id(id_conta: int) -> str:
    # 6 a 36 caracteres, só letras, números e hífen (regra do PicPay).
    return f"ZNFSE-{id_conta}-{secrets.token_hex(5)}"


def id_conta_do_charge(merchant_charge_id: str) -> Optional[int]:
    partes = (merchant_charge_id or "").split("-")
    if len(partes) == 3 and partes[0] == "ZNFSE" and partes[1].isdigit():
        return int(partes[1])
    return None


class PicPayView:
    def __init__(self):
        self.qBase = qBase()
        self._contas = ContaRepository()

    # -------------------------------------------------------- configuração
    def status(self) -> dict:
        return picpay.status()

    def salvar_config(self, client_id: str, client_secret, ambiente: str, webhook_auth) -> dict:
        try:
            picpay.salvar_config(client_id, client_secret, ambiente, webhook_auth)
        except picpay.PicPayErro as ex:
            _erro(str(ex))
        return picpay.status()

    def testar(self) -> dict:
        """Pede um token ao PicPay para conferir as credenciais."""
        try:
            picpay._token()
        except picpay.PicPayErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        return {"ok": True, "ambiente": picpay.ambiente()}

    # ------------------------------------------------------------- emissão
    def _cliente(self, k) -> Optional[dict]:
        c = ClienteRepository().buscar(k.ID_CLIENTE) if k.ID_CLIENTE else None
        if c is None:
            return None
        return {"nome": c.RAZAO_SOCIAL, "email": c.EMAIL, "documento": so_digitos(c.CNPJ),
                "telefone": c.TELEFONE}

    def _criar(self, k) -> dict:
        try:
            return picpay.criar_cobranca(_novo_id(k.ID_CONTA), self.qBase.toFloat(k.VALOR),
                                         k.DESCRICAO, self._cliente(k))
        except picpay.PicPayErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)

    def cobrar(self, id_conta: int, op: Cobranca = None) -> dict:
        k = self._contas.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        if k.TIPO != RECEBER or k.STATUS != ABERTA:
            _erro("Só contas a receber abertas podem ser cobradas.", status.HTTP_409_CONFLICT)
        origem = k.COBRANCA_ORIGEM or ("INFINITEPAY" if k.COBRANCA_ID else None)
        if k.COBRANCA_ID and origem != ORIGEM:
            _erro(f"Esta conta já tem cobrança {_NOMES.get(origem, origem)}.", status.HTTP_409_CONFLICT)
        if op is not None:
            self._contas.gravar_campos(id_conta, opcoes_emissao(k, op), agora())
        if k.COBRANCA_ID:
            return self._resposta(self._contas.buscar(id_conta), nova=False)

        cob = self._criar(k)
        token = secrets.token_urlsafe(16)
        self._contas.gravar_campos(id_conta, {
            "COBRANCA_ID": cob["id"][:80],
            "COBRANCA_ORIGEM": ORIGEM,
            "PAGAMENTO_TOKEN": token,
            "LINK_PAGAMENTO": link_pagamento(token)[:500],
            "PIX_EMV": cob["emv"][:600],
            "COBRANCA_VENCIMENTO": max(k.DATA_VENCIMENTO, date.today()),
        }, agora())
        return self._resposta(self._contas.buscar(id_conta), nova=True)

    def _resposta(self, k, nova: bool) -> dict:
        return {
            "url": k.LINK_PAGAMENTO, "nova": nova, "webhook_ok": bool(picpay.webhook_url()),
            "origem": ORIGEM, "pix": bool(k.PIX_EMV),
            "vencimento": k.COBRANCA_VENCIMENTO.isoformat() if k.COBRANCA_VENCIMENTO else None,
        }

    # ------------------------------------------------------------ pagamento
    def _aplicar(self, k, cob: dict) -> dict:
        """Cobrança paga -> recebimento + baixa da conta. Devolve {pago,
        status, emitir_conta?}."""
        situacao = str(cob.get("chargeStatus") or "").upper()
        if not picpay.esta_paga(cob):
            return {"pago": False, "status": situacao}
        trx = picpay.transacao_pix(cob)
        centavos = (trx.get("originalAmount") or trx.get("amount")
                    or cob.get("originalAmount") or cob.get("amount") or 0)
        valor = round(int(centavos) / 100, 2) if centavos else self.qBase.toFloat(k.VALOR)
        charge_id = str(cob.get("merchantChargeId") or k.COBRANCA_ID)
        from views.recebimento import RecebimentoView

        id_rec = RecebimentoView().registrar_externo(
            ORIGEM, f"PP:{charge_id}", agora(), valor, f"PicPay · {k.DESCRICAO}",
            id_cliente=k.ID_CLIENTE, nome=k.RAZAO_SOCIAL or k.NOME_PESSOA,
            doc=k.CNPJ or k.DOC_PESSOA, tipo="PIX",
        )
        baixada_aqui = k.STATUS == PAGA and k.ID_RECEBIMENTO == id_rec  # aviso repetido
        try:
            if k.STATUS == ABERTA:
                self._contas.gravar_campos(k.ID_CONTA, {
                    "STATUS": PAGA, "DATA_PAGAMENTO": agora().date(), "VALOR_PAGO": valor,
                    "ID_RECEBIMENTO": id_rec, "COBRANCA_ID": charge_id[:80],
                }, agora())
                baixada_aqui = True
            if k.ID_NFSE and k.EMITIR_AO_RECEBER == EMISSAO_NAO:
                with db.transaction() as conn:
                    RecebimentoRepository().vincular_nfse_in(conn, id_rec, k.ID_NFSE)
        except Exception as ex:  # noqa: BLE001
            print(f"[picpay] baixa da conta {k.ID_CONTA}: {ex}", file=sys.stderr)
        resposta = {"pago": True, "status": situacao, "id_recebimento": id_rec}
        if baixada_aqui and k.EMITIR_AO_RECEBER in (EMISSAO_AGUARDANDO, EMISSAO_FALHOU):
            resposta["emitir_conta"] = k.ID_CONTA
        return resposta

    @staticmethod
    def _charge_id_do_aviso(corpo: dict) -> str:
        """O aviso não tem formato fixo na doc: procura o merchantChargeId nos
        lugares prováveis (um id nosso começa com ZNFSE-)."""
        dados = corpo.get("data") if isinstance(corpo.get("data"), dict) else {}
        candidatos = [dados.get("merchantChargeId"), corpo.get("merchantChargeId"),
                      dados.get("id"), corpo.get("id")]
        for t in dados.get("transactions") or []:
            if isinstance(t, dict):
                candidatos.append(t.get("merchantChargeId"))
        for c in candidatos:
            if isinstance(c, str) and id_conta_do_charge(c):
                return c
        return ""

    def webhook(self, token: str, autorizacao: str, corpo: dict) -> dict:
        if not hmac.compare_digest(token or "", picpay.token_webhook()):
            _erro("Não encontrado.", status.HTTP_404_NOT_FOUND)
        esperado = picpay.webhook_auth()
        if esperado:
            recebido = (autorizacao or "").strip()
            if recebido.lower().startswith("bearer "):
                recebido = recebido[7:].strip()
            if not hmac.compare_digest(recebido, esperado):
                _erro("Não autorizado.", status.HTTP_401_UNAUTHORIZED)

        charge_id = self._charge_id_do_aviso(corpo)
        k = self._contas.buscar(id_conta_do_charge(charge_id)) if charge_id else None
        if k is None or k.COBRANCA_ORIGEM != ORIGEM:
            # Cobrança que não é deste sistema: 200 para não haver retentativa.
            return {"ok": True, "ignorado": "cobrança desconhecida"}
        try:
            cob = picpay.consultar_cobranca(charge_id)
        except picpay.PicPayErro as ex:
            # Erro na conferência: 5xx faz o PicPay tentar de novo.
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        return {"ok": True, **self._aplicar(k, cob)}

    def consultar(self, id_conta: int) -> dict:
        """"Consultar pagamento" na tela: confere a cobrança no PicPay agora."""
        k = self._contas.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        if not k.COBRANCA_ID or k.COBRANCA_ORIGEM != ORIGEM:
            _erro("Esta conta não tem cobrança pelo PicPay.")
        try:
            cob = picpay.consultar_cobranca(k.COBRANCA_ID)
        except picpay.PicPayErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        return self._aplicar(k, cob)

    def _qr_atual(self, k) -> tuple:
        """(conta, emitir_conta) com o QR pagável: confere a cobrança atual e,
        se expirou, cria outra. Paga lá -> baixa aqui. Falha do PicPay ->
        mantém o QR que já temos."""
        try:
            cob = picpay.consultar_cobranca(k.COBRANCA_ID)
        except picpay.PicPayErro as ex:
            print(f"[picpay] consulta da conta {k.ID_CONTA}: {ex}", file=sys.stderr)
            return k, None
        if picpay.esta_paga(cob):
            r = self._aplicar(k, cob)
            return self._contas.buscar(k.ID_CONTA), r.get("emitir_conta")
        if picpay.esta_pendente(cob) and k.PIX_EMV:
            return k, None
        try:
            nova = picpay.criar_cobranca(_novo_id(k.ID_CONTA), self.qBase.toFloat(k.VALOR),
                                         k.DESCRICAO, self._cliente(k))
        except picpay.PicPayErro as ex:
            print(f"[picpay] novo QR da conta {k.ID_CONTA}: {ex}", file=sys.stderr)
            return k, None
        self._contas.gravar_campos(k.ID_CONTA, {"COBRANCA_ID": nova["id"][:80],
                                                "PIX_EMV": nova["emv"][:600]}, agora())
        return self._contas.buscar(k.ID_CONTA), None

    # ------------------------------------------------------ página pública
    def pagina(self, k) -> tuple:
        """(html, emitir_conta) da página /pagar/{token} de uma conta PicPay."""
        emitir = None
        if k.STATUS == ABERTA:
            k, emitir = self._qr_atual(k)
        emit = EmitenteRepository().buscar(k.ID_EMITENTE) if k.ID_EMITENTE else None
        if emit is None:
            emit = EmitenteRepository().buscar_padrao()
        empresa = (emit.NOME_FANTASIA or emit.RAZAO_SOCIAL) if emit else "Zion NFS-e"
        doc_emp = _fmt_doc(emit.CNPJ) if emit else ""
        valor = self.qBase.toFloat(k.VALOR)
        venc = k.COBRANCA_VENCIMENTO or k.DATA_VENCIMENTO
        cab = (f"<div class='emp'>{escape(empresa)}<span>{escape(doc_emp)}</span></div>"
               f"<h1>{escape(_br(valor))}</h1>"
               f"<p class='muted'>{escape(k.DESCRICAO or '')}</p>"
               f"<p class='muted'>Para <b>{escape(k.RAZAO_SOCIAL or k.NOME_PESSOA or '')}</b>"
               f" · vencimento {venc.strftime('%d/%m/%Y')}</p>")
        if k.STATUS == PAGA:
            quando = k.DATA_PAGAMENTO.strftime("%d/%m/%Y") if k.DATA_PAGAMENTO else ""
            return _html(f"Pago · {empresa}", cab +
                         f"<div class='ok'>Pagamento confirmado {('em ' + quando) if quando else ''}. "
                         "Obrigado!</div>"), emitir
        if k.STATUS != ABERTA:
            return _html(f"Cobrança cancelada · {empresa}", cab +
                         "<div class='aviso'>Esta cobrança foi cancelada.</div>"), emitir
        if not k.PIX_EMV:
            return _html(f"Pagamento · {empresa}", cab +
                         "<div class='aviso'>Não foi possível gerar o Pix agora. Tente de novo "
                         "em alguns minutos.</div>"), emitir
        corpo = (cab +
                 "<section><h2>Pagar com Pix</h2>"
                 f"<div class='qr'>{_qr_svg(k.PIX_EMV)}</div>"
                 "<p class='muted'>Abra o app do seu banco, escolha Pix e leia o QR Code, "
                 "ou use o código copia e cola:</p>"
                 f"<textarea id='pix' readonly>{escape(k.PIX_EMV)}</textarea>"
                 "<button onclick=\"copiar('pix', this)\">Copiar código Pix</button></section>"
                 "<p class='rodape'>Pix gerado pelo PicPay. O código vale por tempo limitado: se "
                 "expirar, abra este link de novo para gerar outro. Após o pagamento, esta "
                 "página mostra a confirmação.</p>")
        return _html(f"Pagamento · {empresa}", corpo), emitir
