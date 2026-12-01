"""Cobrança pelo Cora: boleto registrado + Pix a partir de uma conta a receber.

Fluxo: conta a receber -> "Cobrar via Cora" -> POST /v2/invoices -> a conta
guarda o id do boleto (COBRANCA_ID), linha digitável, PDF, Pix copia-e-cola e
o token da página pública /pagar/{token} (o link enviado ao cliente).

Pagamento: o webhook do Cora (invoice.PAID) ou "Consultar pagamento" conferem
o boleto em GET /v2/invoices/{id} e baixam a conta (valor e data do Cora). O
recebimento NÃO é criado aqui: o crédito entra pelo extrato do Cora e a
conciliação liga esse recebimento à conta já paga (sem duplicar a conta).
"""

import secrets
from datetime import date
from html import escape

from fastapi import HTTPException, status

from base.documento import documento_valido, so_digitos
from base.qBase import qBase
from cfg.config import Config
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.contaRepository import ContaRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.schema import agora
from integracoes import cora
from models.conta import ABERTA, EMISSAO_AGUARDANDO, EMISSAO_FALHOU, PAGA, RECEBER, Cobranca
from views.cobranca import opcoes_emissao

ORIGEM = "CORA"
_MINIMO = 5.00  # o Cora não emite boleto abaixo de R$ 5,00


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _br(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def link_pagamento(token: str) -> str:
    base = Config.API_PUBLIC_URL or "http://127.0.0.1:8020"
    return f"{base}/pagar/{token}"


class CoraCobrancaView:
    def __init__(self):
        self.qBase = qBase()
        self._contas = ContaRepository()

    # ------------------------------------------------------------- emissão
    def cobrar(self, id_conta: int, op: Cobranca = None) -> dict:
        k = self._contas.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        if k.TIPO != RECEBER or k.STATUS != ABERTA:
            _erro("Só contas a receber abertas podem ser cobradas.", status.HTTP_409_CONFLICT)
        if k.COBRANCA_ID and k.COBRANCA_ORIGEM != ORIGEM:
            _erro("Esta conta já tem cobrança " +
                  ("pelo PicPay." if k.COBRANCA_ORIGEM == "PICPAY" else "pela InfinitePay."),
                  status.HTTP_409_CONFLICT)
        if op is not None:
            self._contas.gravar_campos(id_conta, opcoes_emissao(k, op), agora())
        if k.COBRANCA_ID:
            return self._resposta(self._contas.buscar(id_conta), nova=False)

        valor = round(self.qBase.toFloat(k.VALOR), 2)
        if valor < _MINIMO:
            _erro(f"O Cora só emite boletos a partir de {_br(_MINIMO)}.")
        c = ClienteRepository().buscar(k.ID_CLIENTE) if k.ID_CLIENTE else None
        if c is None:
            _erro("Para cobrar pelo Cora, a conta precisa de um cliente cadastrado.")
        doc = so_digitos(c.CNPJ)
        if not doc or not documento_valido(doc):
            _erro(f"O cliente {c.RAZAO_SOCIAL} não tem CNPJ/CPF válido (exigido no boleto).")

        cliente = {"name": (c.RAZAO_SOCIAL or "")[:255],
                   "document": {"identity": doc, "type": "CPF" if len(doc) == 11 else "CNPJ"}}
        if c.EMAIL:
            cliente["email"] = c.EMAIL
        cep = so_digitos(c.CEP)
        if c.ENDERECO and c.NUMERO_ENDERECO and c.BAIRRO and c.MUNICIPIO and c.UF and len(cep) == 8:
            cliente["address"] = {
                "street": c.ENDERECO[:100], "number": c.NUMERO_ENDERECO[:10],
                "district": c.BAIRRO[:60], "city": c.MUNICIPIO[:60], "state": c.UF[:2],
                "zip_code": cep, **({"complement": c.COMPLEMENTO[:60]}
                                    if getattr(c, "COMPLEMENTO", None) else {}),
            }
        vencimento = max(k.DATA_VENCIMENTO, date.today())
        corpo = {
            "code": f"ZNFSE-{id_conta}",
            "customer": cliente,
            "services": [{"name": (k.DESCRICAO or "Serviços")[:255],
                          "amount": int(round(valor * 100))}],
            "payment_terms": {"due_date": vencimento.isoformat()},
            "payment_forms": ["BANK_SLIP", "PIX"],
        }
        try:
            inv = cora.criar_boleto(corpo)
        except cora.CoraErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)

        boleto = (inv.get("payment_options") or {}).get("bank_slip") or {}
        token = secrets.token_urlsafe(16)
        self._contas.gravar_campos(id_conta, {
            "COBRANCA_ID": inv.get("id"),
            "COBRANCA_ORIGEM": ORIGEM,
            "PAGAMENTO_TOKEN": token,
            "LINK_PAGAMENTO": link_pagamento(token)[:500],
            "BOLETO_URL": (boleto.get("url") or "")[:500] or None,
            "LINHA_DIGITAVEL": (boleto.get("digitable") or "")[:80] or None,
            "PIX_EMV": ((inv.get("pix") or {}).get("emv") or "")[:600] or None,
            "COBRANCA_VENCIMENTO": vencimento,
        }, agora())
        try:
            webhook_ok = cora.garantir_webhook()
        except cora.CoraErro:
            webhook_ok = False
        return self._resposta(self._contas.buscar(id_conta), nova=True, webhook_ok=webhook_ok)

    def _resposta(self, k, nova: bool, webhook_ok=None) -> dict:
        if webhook_ok is None:
            webhook_ok = cora.webhook_registrado()
        return {
            "url": k.LINK_PAGAMENTO, "nova": nova, "webhook_ok": webhook_ok,
            "origem": ORIGEM, "boleto_url": k.BOLETO_URL, "linha_digitavel": k.LINHA_DIGITAVEL,
            "pix": bool(k.PIX_EMV),
            "vencimento": k.COBRANCA_VENCIMENTO.isoformat() if k.COBRANCA_VENCIMENTO else None,
        }

    # ------------------------------------------------------------ pagamento
    def _aplicar(self, k, inv: dict) -> dict:
        """Baixa a conta se o boleto está pago. Devolve {pago, status,
        emitir_conta?}."""
        situacao = str(inv.get("status") or "").upper()
        if situacao != "PAID":
            return {"pago": False, "status": situacao}
        centavos = inv.get("total_paid") or inv.get("total_amount") or 0
        valor = round(int(centavos) / 100, 2) if centavos else self.qBase.toFloat(k.VALOR)
        try:
            dia = date.fromisoformat(str(inv.get("occurrence_date"))[:10])
        except ValueError:
            dia = date.today()
        if k.STATUS == ABERTA:
            self._contas.gravar_campos(k.ID_CONTA, {
                "STATUS": PAGA, "DATA_PAGAMENTO": dia, "VALOR_PAGO": valor,
            }, agora())
        resposta = {"pago": True, "status": situacao}
        atual = self._contas.buscar(k.ID_CONTA)
        if atual.STATUS == PAGA and atual.EMITIR_AO_RECEBER in (EMISSAO_AGUARDANDO, EMISSAO_FALHOU):
            resposta["emitir_conta"] = k.ID_CONTA
        return resposta

    def webhook(self, token: str, tipo_evento: str, id_recurso: str) -> dict:
        import hmac

        if not hmac.compare_digest(token or "", cora.token_webhook()):
            _erro("Não encontrado.", status.HTTP_404_NOT_FOUND)
        if (tipo_evento or "").lower() != "invoice.paid" or not id_recurso:
            return {"ok": True, "ignorado": tipo_evento or "sem tipo"}
        k = self._contas.por_cobranca(id_recurso)
        if k is None or k.COBRANCA_ORIGEM != ORIGEM:
            return {"ok": True, "ignorado": "boleto desconhecido"}
        try:
            inv = cora.consultar_boleto(id_recurso)
        except cora.CoraErro as ex:
            # Erro na conferência: 5xx faz o Cora tentar de novo.
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        return {"ok": True, **self._aplicar(k, inv)}

    def consultar(self, id_conta: int) -> dict:
        """"Consultar pagamento" na tela: confere o boleto no Cora agora."""
        k = self._contas.buscar(id_conta)
        if k is None:
            _erro("Conta não encontrada.", status.HTTP_404_NOT_FOUND)
        if not k.COBRANCA_ID or k.COBRANCA_ORIGEM != ORIGEM:
            _erro("Esta conta não tem cobrança pelo Cora.")
        try:
            inv = cora.consultar_boleto(k.COBRANCA_ID)
        except cora.CoraErro as ex:
            _erro(str(ex), status.HTTP_502_BAD_GATEWAY)
        return self._aplicar(k, inv)

    def cancelar_boleto_da_conta(self, k) -> None:
        """Conta cancelada com boleto do Cora em aberto: cancela o boleto."""
        try:
            cora.cancelar_boleto(k.COBRANCA_ID)
        except cora.CoraErro as ex:
            _erro(f"Não foi possível cancelar o boleto no Cora: {ex}", status.HTTP_502_BAD_GATEWAY)

    # ------------------------------------------------------ página pública
    def pagina(self, token: str) -> str:
        k = self._contas.por_token_pagamento(token) if token else None
        if k is None or k.COBRANCA_ORIGEM != ORIGEM:
            return _html("Cobrança não encontrada",
                         "<p class='muted'>Este link de pagamento não existe ou foi removido.</p>")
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
                         "Obrigado!</div>")
        if k.STATUS != ABERTA:
            return _html(f"Cobrança cancelada · {empresa}", cab +
                         "<div class='aviso'>Esta cobrança foi cancelada.</div>")
        partes = [cab]
        if k.PIX_EMV:
            partes.append(
                "<section><h2>Pagar com Pix</h2>"
                f"<div class='qr'>{_qr_svg(k.PIX_EMV)}</div>"
                "<p class='muted'>Abra o app do seu banco, escolha Pix e leia o QR Code, "
                "ou use o código copia e cola:</p>"
                f"<textarea id='pix' readonly>{escape(k.PIX_EMV)}</textarea>"
                "<button onclick=\"copiar('pix', this)\">Copiar código Pix</button></section>")
        if k.LINHA_DIGITAVEL or k.BOLETO_URL:
            boleto = ["<section><h2>Pagar com boleto</h2>"]
            if k.LINHA_DIGITAVEL:
                boleto.append(f"<textarea id='linha' readonly class='linha'>"
                              f"{escape(k.LINHA_DIGITAVEL)}</textarea>"
                              "<button onclick=\"copiar('linha', this)\">Copiar linha digitável"
                              "</button>")
            if k.BOLETO_URL:
                boleto.append(f"<a class='bt2' href='{escape(k.BOLETO_URL)}' target='_blank' "
                              "rel='noopener'>Baixar boleto (PDF)</a>")
            boleto.append("</section>")
            partes.append("".join(boleto))
        partes.append("<p class='rodape'>Cobrança emitida pelo banco Cora. Após o pagamento, "
                      "esta página mostra a confirmação.</p>")
        return _html(f"Pagamento · {empresa}", "".join(partes))


def _fmt_doc(doc: str) -> str:
    d = so_digitos(doc)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d


def _qr_svg(texto: str) -> str:
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing

    w = QrCodeWidget(texto, barLevel="M")
    x0, y0, x1, y1 = w.getBounds()
    tam = 240
    d = Drawing(tam, tam, transform=[tam / (x1 - x0), 0, 0, tam / (y1 - y0), 0, 0])
    d.add(w)
    svg = renderSVG.drawToString(d)
    return svg[svg.find("<svg"):]  # sem o cabeçalho XML/DOCTYPE


def _html(titulo: str, corpo: str) -> str:
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{escape(titulo)}</title>
<style>
:root{{--bg:#EEF0F5;--card:#fff;--ink:#1F2333;--muted:#5A6078;--line:#DCDFE8;--acc:#D4511A;--ok:#2B7A4B}}
@media (prefers-color-scheme: dark){{:root{{--bg:#2E3349;--card:#363C56;--ink:#EDEFF5;--muted:#A7ACC4;
--line:#4A5170;--acc:#FF7A45;--ok:#4E9A6F}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:480px;margin:0 auto;padding:20px 16px 40px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px}}
.emp{{font-weight:600;font-size:14px;display:flex;flex-direction:column}}
.emp span{{font-weight:400;color:var(--muted);font-size:12px}}
h1{{font-size:32px;margin:14px 0 4px}}
h2{{font-size:16px;margin:0 0 10px}}
.muted{{color:var(--muted);margin:4px 0}}
section{{border-top:1px solid var(--line);margin-top:18px;padding-top:16px}}
.qr{{background:#fff;border-radius:10px;padding:10px;width:max-content;margin:0 auto 10px}}
.qr svg{{display:block;width:220px;height:220px}}
textarea{{width:100%;min-height:76px;resize:none;border:1px solid var(--line);border-radius:8px;
padding:8px;font:12px/1.4 ui-monospace,Consolas,monospace;background:transparent;color:var(--ink);word-break:break-all}}
textarea.linha{{min-height:44px}}
button,.bt2{{display:block;width:100%;margin-top:8px;padding:12px;border-radius:10px;border:0;
font:600 15px system-ui,sans-serif;text-align:center;text-decoration:none;cursor:pointer}}
button{{background:var(--acc);color:#fff}}
.bt2{{background:transparent;color:var(--ink);border:1px solid var(--line)}}
.ok{{margin-top:16px;padding:14px;border-radius:10px;border:1px solid var(--ok);color:var(--ok);font-weight:600}}
.aviso{{margin-top:16px;padding:14px;border-radius:10px;border:1px solid var(--line);color:var(--muted)}}
.rodape{{color:var(--muted);font-size:12px;margin-top:18px}}
</style></head>
<body><main><div class="card">{corpo}</div></main>
<script>
function copiar(id, bt){{var t=document.getElementById(id);t.select();
(navigator.clipboard?navigator.clipboard.writeText(t.value):Promise.reject()).catch(function(){{document.execCommand('copy')}});
var o=bt.textContent;bt.textContent='Copiado!';setTimeout(function(){{bt.textContent=o}},1800)}}
</script></body></html>"""
