"""PDF dos relatórios financeiros (DRE e contas por período), com reportlab."""

import io
from datetime import date, datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_CINZA = HexColor("#5A6078")
_LINHA = HexColor("#DCDFE8")
_FUNDO = HexColor("#F1F2F7")
_FUNDO_FORTE = HexColor("#E2E5EE")
_VERDE = HexColor("#2B7A4B")
_VERMELHO = HexColor("#BF3A30")

_P = ParagraphStyle("p", fontName="Helvetica", fontSize=8, leading=10)
_P_PEQ = ParagraphStyle("pp", parent=_P, fontSize=7, leading=8.5, textColor=_CINZA)
_TITULO = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=14, leading=17)
_SUB = ParagraphStyle("s", fontName="Helvetica", fontSize=9, leading=12, textColor=_CINZA)


def _moeda(v) -> str:
    f = float(v or 0)
    texto = f"{abs(f):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-R$ " if f < 0 else "R$ ") + texto


def _perc(v) -> str:
    return "" if v is None else f"{v:.1f}%".replace(".", ",")


def _br(iso) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def _txt(texto, estilo=_P) -> Paragraph:
    return Paragraph(escape(str(texto or "")), estilo)


def _rodape(empresa: str):
    gerado = datetime.now().strftime("%d/%m/%Y %H:%M")

    def desenhar(c, doc):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(_CINZA)
        largura = doc.pagesize[0]
        c.drawString(doc.leftMargin, 8 * mm, f"{empresa}  ·  Zion NFS-e  ·  gerado em {gerado}")
        c.drawRightString(largura - doc.rightMargin, 8 * mm, f"Página {doc.page}")
        c.restoreState()

    return desenhar


def _documento(pagesize, titulo: str) -> tuple:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=pagesize, title=titulo, author="Zion NFS-e",
                            leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=15 * mm)
    return buf, doc


def _cabecalho(titulo: str, empresa: str, linhas: list) -> list:
    partes = [_txt(titulo, _TITULO)]
    if empresa:
        partes.append(_txt(empresa, ParagraphStyle("e", parent=_SUB, textColor=colors.black,
                                                    fontName="Helvetica-Bold")))
    partes += [_txt(l, _SUB) for l in linhas]
    partes.append(Spacer(1, 5 * mm))
    return partes


# ------------------------------------------------------------------------ DRE
def dre(dados: dict, detalhar: bool, empresa: str = "") -> bytes:
    buf, doc = _documento(A4, "DRE")
    largura = doc.width
    col = [largura - 60 * mm, 36 * mm, 24 * mm]

    linhas = [["Descrição", "Valor", "% receita"]]
    estilos = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
        ("TEXTCOLOR", (0, 0), (-1, 0), _CINZA),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]

    def add(desc, valor, perc, estilo="normal", recuo=0):
        r = len(linhas)
        texto = desc if isinstance(desc, Paragraph) else _txt(desc)
        linhas.append([texto, valor, perc])
        if recuo:
            estilos.append(("LEFTPADDING", (0, r), (0, r), 6 + recuo))
        if estilo == "secao":
            estilos.extend([("BACKGROUND", (0, r), (-1, r), _FUNDO_FORTE),
                            ("FONT", (1, r), (-1, r), "Helvetica-Bold", 9)])
        elif estilo == "grupo":
            estilos.extend([("FONT", (1, r), (-1, r), "Helvetica-Bold", 8),
                            ("LINEABOVE", (0, r), (-1, r), 0.3, _LINHA)])
        elif estilo == "titulo":
            estilos.extend([("FONT", (1, r), (-1, r), "Helvetica", 7),
                            ("TEXTCOLOR", (1, r), (-1, r), _CINZA),
                            ("TOPPADDING", (0, r), (-1, r), 1),
                            ("BOTTOMPADDING", (0, r), (-1, r), 1)])
        else:
            estilos.append(("FONT", (1, r), (-1, r), "Helvetica", 8))
        return r

    def negrito(texto, tam=8):
        return Paragraph(f"<b>{escape(texto)}</b>", ParagraphStyle("b", parent=_P, fontSize=tam,
                                                                     leading=tam + 2))

    def titulos(lista, recuo):
        for t in lista:
            extra = f' · NFS-e {t["NUMERO_NFSE"]}' if t.get("NUMERO_NFSE") else ""
            desc = f'{_br(t["DATA_PAGAMENTO"])}  {t["PESSOA"] or "—"} — {t["DESCRICAO"] or ""}{extra}'
            add(_txt(desc, _P_PEQ), _moeda(t["VALOR"]), "", "titulo", recuo)

    def secao(nome, sec, sinal=""):
        add(negrito(f"{sinal}{nome}", 9), _moeda(sec["total"]), _perc(sec["perc"]), "secao")
        if not sec["grupos"]:
            add(_txt("Nenhum título quitado no período.", _P_PEQ), "", "", "titulo", 8)
        for g in sec["grupos"]:
            add(negrito(g["GRUPO"]), _moeda(g["total"]), _perc(g["perc"]), "grupo", 8)
            if g["tem_subgrupos"]:
                for s in g["subgrupos"]:
                    add(f'{s["SUBGRUPO"]} ({s["quantidade"]})', _moeda(s["total"]),
                        _perc(s["perc"]), "normal", 18)
                    if detalhar:
                        titulos(s["titulos"], 28)
            elif detalhar:
                titulos([t for s in g["subgrupos"] for t in s["titulos"]], 18)

    secao("RECEITAS", dados["receitas"])
    secao("DESPESAS", dados["despesas"], "(-) ")

    r = add(negrito("RESULTADO DO PERÍODO", 10), _moeda(dados["resultado"]),
            _perc(dados["margem"]), "secao")
    cor = _VERDE if dados["resultado"] >= 0 else _VERMELHO
    estilos.extend([("LINEABOVE", (0, r), (-1, r), 1, colors.black),
                    ("FONT", (1, r), (-1, r), "Helvetica-Bold", 10),
                    ("TEXTCOLOR", (1, r), (1, r), cor)])

    tabela = Table(linhas, colWidths=col, repeatRows=1)
    tabela.setStyle(TableStyle(estilos))

    historia = _cabecalho(
        "Demonstrativo de Resultado (DRE)", empresa,
        [f'Regime de caixa: títulos quitados de {_br(dados["inicio"])} a {_br(dados["fim"])}',
         f'{dados["receitas"]["quantidade"]} recebimento(s) · '
         f'{dados["despesas"]["quantidade"]} pagamento(s)'],
    ) + [tabela]
    doc.build(historia, onFirstPage=_rodape(empresa), onLaterPages=_rodape(empresa))
    return buf.getvalue()


# ----------------------------------------------------------- contas por período
_BASE_TEXTO = {"vencimento": "vencimento", "pagamento": "pagamento", "lancamento": "lançamento"}


def contas(dados: dict, filtros: str = "", empresa: str = "") -> bytes:
    buf, doc = _documento(landscape(A4), "Contas por período")
    ambos = dados["tipo"] == "A"
    largura = doc.width

    cab = (["T"] if ambos else []) + ["Vencimento", "Pagamento", "Cliente / fornecedor",
                                     "Descrição", "Grupo", "Valor", "Valor pago", "Situação"]
    fixas = (8 * mm if ambos else 0) + 20 * mm + 20 * mm + 26 * mm + 26 * mm + 20 * mm
    livre = largura - fixas
    col = ([8 * mm] if ambos else []) + [20 * mm, 20 * mm, livre * 0.30, livre * 0.42,
                                        livre * 0.28, 26 * mm, 26 * mm, 20 * mm]
    linhas = [cab]
    estilos = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), _CINZA),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("ALIGN", (-3, 0), (-2, -1), "RIGHT"),
    ]
    for n, i in enumerate(dados["itens"], start=1):
        grupo = (i["GRUPO"] or "—") + (f' › {i["SUBGRUPO"]}' if i.get("SUBGRUPO") else "")
        desc = (i["DESCRICAO"] or "") + (f' · NFS-e {i["NUMERO_NFSE"]}' if i.get("NUMERO_NFSE") else "")
        linha = ([("C" if i["TIPO"] == "R" else "D")] if ambos else []) + [
            _br(i["DATA_VENCIMENTO"]), _br(i["DATA_PAGAMENTO"]),
            _txt(i["PESSOA"] or "—"), _txt(desc), _txt(grupo),
            _moeda(i["VALOR"]),
            _moeda(i["VALOR_PAGO"]) if i["VALOR_PAGO"] is not None else "",
            i["STATUS_TEXTO"],
        ]
        linhas.append(linha)
        if n % 2 == 0:
            estilos.append(("BACKGROUND", (0, n), (-1, n), _FUNDO))
        if i["VENCIDA"]:
            estilos.append(("TEXTCOLOR", (-1, n), (-1, n), _VERMELHO))
    if len(linhas) == 1:
        linhas.append([""] * len(cab))
        linhas[1][2 if ambos else 1] = "Nenhuma conta encontrada."

    tabela = Table(linhas, colWidths=col, repeatRows=1)
    tabela.setStyle(TableStyle(estilos))

    # Totais por tipo
    tot = [["", "Quantidade", "Valor", "Pago", "Em aberto", "Vencido"]]
    tipos = [("R", "Créditos"), ("P", "Débitos")] if ambos else \
        [(dados["tipo"], "Créditos" if dados["tipo"] == "R" else "Débitos")]
    for chave, nome in tipos:
        t = dados["totais"][chave]
        tot.append([nome, str(t["quantidade"]), _moeda(t["valor"]), _moeda(t["pago"]),
                    _moeda(t["aberto"]), _moeda(t["vencido"])])
    if ambos:
        r, p = dados["totais"]["R"], dados["totais"]["P"]
        tot.append(["Saldo (créditos - débitos)", "", _moeda(r["valor"] - p["valor"]),
                    _moeda(r["pago"] - p["pago"]), _moeda(r["aberto"] - p["aberto"]), ""])
    tabela_tot = Table(tot, colWidths=[60 * mm, 24 * mm, 32 * mm, 32 * mm, 32 * mm, 32 * mm],
                       hAlign="RIGHT")
    tabela_tot.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
        ("FONT", (0, 1), (0, -1), "Helvetica-Bold", 8),
        ("TEXTCOLOR", (0, 0), (-1, 0), _CINZA),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("BACKGROUND", (0, 1), (-1, -1), _FUNDO),
    ]))

    tipo_txt = {"R": "Contas de crédito (a receber)", "P": "Contas de débito (a pagar)",
                "A": "Contas a receber e a pagar"}[dados["tipo"]]
    sub = [f'Por data de {_BASE_TEXTO[dados["base"]]}: {_br(dados["inicio"])} a {_br(dados["fim"])}'
           + (f"  ·  {filtros}" if filtros else "")]
    if dados.get("cortado"):
        sub.append(f'Atenção: lista limitada às primeiras {dados["limite"]} contas. Reduza o período.')
    historia = _cabecalho(tipo_txt, empresa, sub) + [tabela, Spacer(1, 5 * mm), tabela_tot]
    doc.build(historia, onFirstPage=_rodape(empresa), onLaterPages=_rodape(empresa))
    return buf.getvalue()
