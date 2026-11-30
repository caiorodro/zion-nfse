"""DANFSe (PDF) gerado localmente a partir do XML autorizado da NFS-e.

A API nacional de DANFSe foi suspensa (NT SE/CGNFS-e 008/2026); o leiaute
segue a NT 008 de forma simplificada: uma página A4 com chave de acesso e
QR Code apontando para a consulta pública do Portal Nacional.
"""

import io
from datetime import datetime

from lxml import etree
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

_CONSULTA = "https://www.nfse.gov.br/ConsultaPublica/?tpc=1&chave={chave}"
_CINZA = HexColor("#555555")
_LINHA = HexColor("#999999")


# --------------------------------------------------------------- leitura XML
def _filhos(el, nome):
    return [c for c in el if isinstance(c.tag, str) and etree.QName(c).localname == nome]


def _no(el, caminho: str):
    atual = el
    for parte in caminho.split("/"):
        if atual is None:
            return None
        achados = _filhos(atual, parte)
        atual = achados[0] if achados else None
    return atual


def _t(el, caminho: str, padrao: str = "") -> str:
    no = _no(el, caminho)
    return (no.text or "").strip() if no is not None and no.text else padrao


def _doc_fmt(d: str) -> str:
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d


def _moeda(v: str) -> str:
    try:
        f = float(v or 0)
    except ValueError:
        f = 0.0
    return "R$ " + f"{f:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _data(v: str, com_hora=False) -> str:
    try:
        dt = datetime.fromisoformat(v)
    except (TypeError, ValueError):
        return v or ""
    return dt.strftime("%d/%m/%Y %H:%M:%S" if com_hora else "%d/%m/%Y")


def _end(e) -> str:
    if e is None:
        return ""
    partes = [_t(e, "xLgr"), _t(e, "nro"), _t(e, "xCpl"), _t(e, "xBairro")]
    cep = _t(e, "CEP") or _t(e, "endNac/CEP")
    linha = ", ".join(p for p in partes if p)
    uf = _t(e, "UF")
    return f"{linha}{' - ' + uf if uf else ''}{'  CEP ' + cep if cep else ''}"


def _dados(xml: str) -> dict:
    raiz = etree.fromstring(xml.encode("utf-8"))
    inf = _no(raiz, "infNFSe") if etree.QName(raiz).localname == "NFSe" else raiz
    dps = _no(inf, "DPS/infDPS")
    emit = _no(inf, "emit")
    toma = _no(dps, "toma") if dps is not None else None
    chave = (inf.get("Id") or "").replace("NFS", "")
    doc_toma = ""
    if toma is not None:
        doc_toma = _t(toma, "CNPJ") or _t(toma, "CPF")
    return {
        "chave": chave,
        "numero": _t(inf, "nNFSe"),
        "dh_proc": _data(_t(inf, "dhProc"), True),
        "local_emissao": _t(inf, "xLocEmi"),
        "local_prest": _t(inf, "xLocPrestacao"),
        "trib_nac": _t(inf, "xTribNac"),
        "competencia": _data(_t(dps, "dCompet")) if dps is not None else "",
        "dps": f'{_t(dps, "serie")}/{_t(dps, "nDPS")}' if dps is not None else "",
        "emit_nome": _t(emit, "xNome"),
        "emit_doc": _doc_fmt(_t(emit, "CNPJ") or _t(emit, "CPF")),
        "emit_im": _t(emit, "IM"),
        "emit_end": _end(_no(emit, "enderNac")),
        "emit_contato": " · ".join(p for p in (_t(emit, "fone"), _t(emit, "email")) if p),
        "toma_nome": _t(toma, "xNome") if toma is not None else "",
        "toma_doc": _doc_fmt(doc_toma),
        "toma_end": _end(_no(toma, "end")) if toma is not None else "",
        "toma_contato": " · ".join(
            p for p in (_t(toma, "fone"), _t(toma, "email")) if p
        ) if toma is not None else "",
        "cod_trib": _t(dps, "serv/cServ/cTribNac") if dps is not None else "",
        "descricao": _t(dps, "serv/cServ/xDescServ") if dps is not None else "",
        "v_serv": _t(dps, "valores/vServPrest/vServ") if dps is not None else "0",
        "v_bc": _t(inf, "valores/vBC"),
        "aliq": _t(inf, "valores/pAliqAplic"),
        "v_iss": _t(inf, "valores/vISSQN"),
        "v_liq": _t(inf, "valores/vLiq"),
    }


# ---------------------------------------------------------------- desenho
def _quebrar(c, texto: str, largura: float, fonte: str, tamanho: float) -> list:
    linhas = []
    for paragrafo in (texto or "").splitlines() or [""]:
        atual = ""
        for palavra in paragrafo.split():
            teste = f"{atual} {palavra}".strip()
            if c.stringWidth(teste, fonte, tamanho) <= largura:
                atual = teste
            else:
                if atual:
                    linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    return linhas


def gerar_pdf(xml: str, cancelada: bool = False, homologacao: bool = False) -> bytes:
    d = _dados(xml)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"DANFSe {d['numero']}")
    larg, alt = A4
    m = 12 * mm
    x0, x1 = m, larg - m
    y = alt - m

    def caixa(topo: float, altura: float, titulo: str):
        c.setStrokeColor(_LINHA)
        c.rect(x0, topo - altura, x1 - x0, altura, stroke=1, fill=0)
        c.setFont("Helvetica-Bold", 7)
        c.setFillColor(_CINZA)
        c.drawString(x0 + 2 * mm, topo - 3.5 * mm, titulo.upper())
        c.setFillColorRGB(0, 0, 0)

    def campo(rotulo: str, valor: str, x: float, yy: float, largura=None):
        c.setFont("Helvetica", 6.5)
        c.setFillColor(_CINZA)
        c.drawString(x, yy, rotulo)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Helvetica", 8.5)
        texto = valor or "-"
        if largura:
            while c.stringWidth(texto, "Helvetica", 8.5) > largura and len(texto) > 3:
                texto = texto[:-4] + "…"
        c.drawString(x, yy - 3.6 * mm, texto)

    # --- cabeçalho
    altura_cab = 30 * mm
    caixa(y, altura_cab, "")
    c.setFont("Helvetica-Bold", 13)
    c.drawString(x0 + 4 * mm, y - 9 * mm, "DANFSe")
    c.setFont("Helvetica", 8)
    c.drawString(x0 + 4 * mm, y - 13.5 * mm, "Documento Auxiliar da NFS-e")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x0 + 60 * mm, y - 9 * mm, f"NFS-e nº {d['numero']}")
    c.setFont("Helvetica", 8)
    c.drawString(x0 + 60 * mm, y - 13.5 * mm, f"Emitida em {d['dh_proc']}")
    c.drawString(x0 + 60 * mm, y - 17.5 * mm, f"Competência {d['competencia']}   ·   DPS {d['dps']}")
    c.setFont("Helvetica", 6.5)
    c.setFillColor(_CINZA)
    c.drawString(x0 + 4 * mm, y - 23 * mm, "CHAVE DE ACESSO")
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Courier-Bold", 8.5)
    c.drawString(x0 + 4 * mm, y - 27 * mm, d["chave"])

    qr = QrCodeWidget(_CONSULTA.format(chave=d["chave"]))
    b = qr.getBounds()
    lado = 26 * mm
    desenho = Drawing(lado, lado, transform=[lado / (b[2] - b[0]), 0, 0, lado / (b[3] - b[1]), 0, 0])
    desenho.add(qr)
    renderPDF.draw(desenho, c, x1 - lado - 2 * mm, y - altura_cab + 2 * mm)
    y -= altura_cab + 2 * mm

    meio = x0 + (x1 - x0) / 2

    # --- prestador
    caixa(y, 22 * mm, "Prestador do serviço")
    campo("Nome / razão social", d["emit_nome"], x0 + 2 * mm, y - 7 * mm, 110 * mm)
    campo("CNPJ / CPF", d["emit_doc"], x0 + 120 * mm, y - 7 * mm)
    campo("Inscrição municipal", d["emit_im"], x0 + 155 * mm, y - 7 * mm)
    campo("Endereço", d["emit_end"], x0 + 2 * mm, y - 15 * mm, 115 * mm)
    campo("Contato", d["emit_contato"], x0 + 120 * mm, y - 15 * mm, 62 * mm)
    y -= 24 * mm

    # --- tomador
    caixa(y, 22 * mm, "Tomador do serviço")
    campo("Nome / razão social", d["toma_nome"], x0 + 2 * mm, y - 7 * mm, 115 * mm)
    campo("CNPJ / CPF", d["toma_doc"], x0 + 120 * mm, y - 7 * mm)
    campo("Endereço", d["toma_end"], x0 + 2 * mm, y - 15 * mm, 115 * mm)
    campo("Contato", d["toma_contato"], x0 + 120 * mm, y - 15 * mm, 62 * mm)
    y -= 24 * mm

    # --- serviço
    linhas = _quebrar(c, d["descricao"], x1 - x0 - 6 * mm, "Helvetica", 8.5)
    altura_serv = max(40 * mm, (22 + len(linhas) * 4) * mm)
    caixa(y, altura_serv, "Serviço prestado")
    campo("Código de tributação nacional", f'{d["cod_trib"]} - {d["trib_nac"]}', x0 + 2 * mm,
          y - 7 * mm, 120 * mm)
    campo("Local da prestação", d["local_prest"], meio + 40 * mm, y - 7 * mm, 50 * mm)
    c.setFont("Helvetica", 6.5)
    c.setFillColor(_CINZA)
    c.drawString(x0 + 2 * mm, y - 15 * mm, "Descrição")
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica", 8.5)
    yy = y - 19 * mm
    for ln in linhas:
        c.drawString(x0 + 2 * mm, yy, ln)
        yy -= 4 * mm
    y -= altura_serv + 2 * mm

    # --- valores
    caixa(y, 16 * mm, "Valores")
    col = (x1 - x0) / 5
    for i, (rot, val) in enumerate((
        ("Valor do serviço", _moeda(d["v_serv"])),
        ("Base de cálculo", _moeda(d["v_bc"]) if d["v_bc"] else "-"),
        ("Alíquota ISS", f'{float(d["aliq"]):.2f}%'.replace(".", ",") if d["aliq"] else "-"),
        ("ISS", _moeda(d["v_iss"]) if d["v_iss"] else "-"),
        ("Valor líquido", _moeda(d["v_liq"] or d["v_serv"])),
    )):
        campo(rot, val, x0 + 2 * mm + i * col, y - 8 * mm)
    y -= 18 * mm

    c.setFont("Helvetica", 7)
    c.setFillColor(_CINZA)
    c.drawString(x0, y - 2 * mm,
                 "Consulte a autenticidade em www.nfse.gov.br/ConsultaPublica com a chave de acesso "
                 "ou pelo QR Code.")
    c.drawString(x0, y - 6 * mm, f"Local de emissão: {d['local_emissao']}")

    # --- tarjas
    for ativo, texto, cor in (
        (cancelada, "CANCELADA", HexColor("#C0392B")),
        (homologacao, "SEM VALOR FISCAL - PRODUÇÃO RESTRITA", HexColor("#B9770E")),
    ):
        if ativo:
            c.saveState()
            c.setFillColor(cor)
            c.setFillAlpha(0.18)
            c.setFont("Helvetica-Bold", 44 if texto == "CANCELADA" else 24)
            c.translate(larg / 2, alt / 2 - (0 if texto == "CANCELADA" else 30 * mm))
            c.rotate(30)
            c.drawCentredString(0, 0, texto)
            c.restoreState()

    c.showPage()
    c.save()
    return buf.getvalue()
