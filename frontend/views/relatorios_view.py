"""Relatórios financeiros.

- DRE (regime de caixa): créditos e débitos QUITADOS no período, por grupo >
  subgrupo de contas, com % sobre a receita. Clique numa linha para ver os
  títulos dela; "Detalhar títulos" abre todas. PDF pelo botão.
- Contas por período: lista de contas a receber e/ou a pagar pela data de
  vencimento, pagamento ou lançamento, com totais, PDF e planilha (CSV).
"""

import calendar
from datetime import date, timedelta

import flet as ft

import theme as T
from api import ApiError
from components.ui import br_para_iso, data_br, dropdown, ghost_button, iso_para_br, moeda, primary_button, text_field, toast

_PERIODOS = [("mes", "Este mês"), ("mes_passado", "Mês passado"), ("ano", "Este ano"),
             ("ano_passado", "Ano passado"), ("livre", "Personalizado")]
_TIPOS = [("R", "Crédito (a receber)"), ("P", "Débito (a pagar)"), ("A", "Crédito e débito")]
_BASES = [("vencimento", "Vencimento"), ("pagamento", "Pagamento"), ("lancamento", "Lançamento")]
_SITUACOES = [("todas", "Abertas e pagas"), ("aberta", "Abertas"), ("vencida", "Vencidas"),
              ("paga", "Pagas"), ("cancelada", "Canceladas")]


def _intervalo(chave: str):
    hoje = date.today()
    if chave == "mes":
        return hoje.replace(day=1), hoje.replace(day=calendar.monthrange(hoje.year, hoje.month)[1])
    if chave == "mes_passado":
        fim = hoje.replace(day=1) - timedelta(days=1)
        return fim.replace(day=1), fim
    if chave == "ano":
        return date(hoje.year, 1, 1), date(hoje.year, 12, 31)
    if chave == "ano_passado":
        return date(hoje.year - 1, 1, 1), date(hoje.year - 1, 12, 31)
    return None


def _filtro_periodo(on_change):
    """Combo de atalhos + campos de/até. Editar uma data passa a combo para
    "Personalizado"."""
    ini, fim = _intervalo("mes")
    f_per = dropdown("Período", _PERIODOS, value="mes", width=170)
    f_ini = text_field("De", value=data_br(ini), width=130, mono=True)
    f_fim = text_field("Até", value=data_br(fim), width=130, mono=True)

    def atalho(_):
        r = _intervalo(f_per.value or "livre")
        if r:
            f_ini.value, f_fim.value = data_br(r[0]), data_br(r[1])
            on_change()

    def editou(_):
        if f_per.value != "livre":
            f_per.value = "livre"
            f_per.update()

    f_per.on_change = atalho
    for f in (f_ini, f_fim):
        f.on_change = editou
        f.on_submit = lambda _: on_change()
    return f_per, f_ini, f_fim


def _datas(page, f_ini, f_fim):
    ini, fim = br_para_iso(f_ini.value), br_para_iso(f_fim.value)
    if not ini or not fim:
        toast(page, "Datas no formato dd/mm/aaaa.", erro=True)
        return None
    if fim < ini:
        toast(page, "A data final é anterior à inicial.", erro=True)
        return None
    return ini, fim


def _bloco(rotulo: str, valor: ft.Control) -> ft.Column:
    return ft.Column(spacing=0, tight=True, controls=[T.section_label(rotulo), valor])


def _numero(cor=None) -> ft.Text:
    return ft.Text("—", size=20, weight=ft.FontWeight.W_700, color=cor or T.INK, font_family=T.MONO)


def _perc(v) -> str:
    return "" if v is None else f"{v:.1f}%".replace(".", ",")


def _filtros_card(campos: list, totais: list) -> ft.Container:
    # Filtros quebram linha à esquerda; totais fixos à direita. (Row com
    # wrap=True não aceita filho com expand: vira caixa cinza no navegador.)
    direita = []
    for i, t in enumerate(totais):
        if i:
            direita.append(ft.Container(width=8))
        direita.append(t)
    return T.card(ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
        ft.Row(wrap=True, expand=True, spacing=12, run_spacing=8,
               vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=campos),
        *direita,
    ]))


def _painel(cabecalho: ft.Control, lista: ft.ListView) -> ft.Container:
    return ft.Container(
        expand=True, bgcolor=T.SURFACE, border=ft.border.all(1, T.LINE),
        border_radius=T.RADIUS, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=ft.Column(spacing=0, expand=True, controls=[cabecalho, lista]),
    )


def _h(t, **kw) -> ft.Text:
    return ft.Text(t, size=11, weight=ft.FontWeight.W_700, color=T.MUTED, **kw)


# ============================================================================ DRE
def build_dre(page: ft.Page, state, api) -> ft.Control:
    dados = {"r": None}
    alternados: set = set()      # linhas cujo "aberto/fechado" difere do padrão

    f_per, f_ini, f_fim = _filtro_periodo(lambda: carregar())
    f_det = ft.Checkbox(label="Detalhar títulos", value=False, active_color=T.PRIMARY,
                        label_style=ft.TextStyle(color=T.INK, size=13))

    r_rec, r_desp, r_res = _numero(T.OK), _numero(T.DANGER), _numero()
    r_margem = ft.Text("", size=11, color=T.MUTED)
    lista = ft.ListView(expand=True, spacing=0)

    def aberto(chave) -> bool:
        return bool(f_det.value) != (chave in alternados)

    def alternar(chave):
        (alternados.discard if chave in alternados else alternados.add)(chave)
        desenhar()

    def detalhar_mudou(_):
        alternados.clear()
        desenhar()

    f_det.on_change = detalhar_mudou

    # ------------------------------------------------------------- linhas
    def linha(texto, valor, perc, nivel=0, forte=False, cor=None, fundo=None, chave=None,
              qtd=None):
        icone = ft.Container(width=18)
        if chave is not None:
            icone = ft.Icon(ft.Icons.EXPAND_MORE if aberto(chave) else ft.Icons.CHEVRON_RIGHT,
                            size=18, color=T.MUTED)
        rotulo = [ft.Text(texto, size=14 if nivel == 0 else 13, color=T.INK,
                          weight=ft.FontWeight.W_700 if forte else ft.FontWeight.W_500,
                          max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)]
        if qtd is not None:
            rotulo.insert(1, ft.Text(f"{qtd} título(s)", size=11, color=T.MUTED))
        return ft.Container(
            bgcolor=fundo,
            padding=ft.padding.only(left=14 + nivel * 22, right=14, top=8, bottom=8),
            border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
            on_click=(lambda _, c=chave: alternar(c)) if chave is not None else None,
            content=ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                icone,
                ft.Row(rotulo, spacing=10, expand=True),
                ft.Container(ft.Text(valor, font_family=T.MONO, size=14 if forte else 13,
                                     weight=ft.FontWeight.W_700 if forte else None,
                                     color=cor or T.INK),
                             width=150, alignment=ft.alignment.center_right),
                ft.Container(ft.Text(perc, font_family=T.MONO, size=12, color=T.MUTED),
                             width=80, alignment=ft.alignment.center_right),
            ]),
        )

    def linhas_titulos(titulos, nivel):
        saida = []
        for t in titulos:
            sub = t["DESCRICAO"] or ""
            if t.get("NUMERO_NFSE"):
                sub += f'  ·  NFS-e {t["NUMERO_NFSE"]}'
            saida.append(ft.Container(
                padding=ft.padding.only(left=14 + nivel * 22 + 26, right=14, top=5, bottom=5),
                border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
                bgcolor=T.SURFACE_ALT,
                content=ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                    ft.Container(T.mono(iso_para_br(t["DATA_PAGAMENTO"]), 12, T.MUTED), width=90),
                    ft.Column(spacing=0, expand=True, controls=[
                        ft.Text(t["PESSOA"] or "—", size=12, color=T.INK, weight=ft.FontWeight.W_600,
                                max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Text(sub, size=11, color=T.MUTED, max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS),
                    ]),
                    ft.Container(ft.Text(moeda(t["VALOR"]), font_family=T.MONO, size=12, color=T.INK),
                                 width=150, alignment=ft.alignment.center_right),
                    ft.Container(width=80),
                ]),
            ))
        return saida

    def secao(tipo, nome, sec, cor):
        controles = [linha(nome, moeda(sec["total"]), _perc(sec["perc"]), forte=True, cor=cor,
                           fundo=T.SURFACE_ALT)]
        if not sec["grupos"]:
            controles.append(ft.Container(
                padding=ft.padding.symmetric(horizontal=40, vertical=10),
                content=ft.Text("Nenhum título quitado no período.", size=12, color=T.MUTED)))
        for g in sec["grupos"]:
            if g["tem_subgrupos"]:
                controles.append(linha(g["GRUPO"], moeda(g["total"]), _perc(g["perc"]), nivel=1,
                                       forte=True))
                for s in g["subgrupos"]:
                    chave = f'{tipo}:{g["ID_GRUPO"]}:{s["ID_SUBGRUPO"] or 0}'
                    controles.append(linha(s["SUBGRUPO"], moeda(s["total"]), _perc(s["perc"]),
                                           nivel=2, chave=chave, qtd=s["quantidade"]))
                    if aberto(chave):
                        controles += linhas_titulos(s["titulos"], 2)
            else:
                chave = f'{tipo}:{g["ID_GRUPO"]}'
                controles.append(linha(g["GRUPO"], moeda(g["total"]), _perc(g["perc"]), nivel=1,
                                       forte=True, chave=chave, qtd=g["quantidade"]))
                if aberto(chave):
                    controles += linhas_titulos([t for s in g["subgrupos"] for t in s["titulos"]], 1)
        return controles

    def desenhar():
        r = dados["r"]
        if r is None:
            return
        positivo = r["resultado"] >= 0
        lista.controls = (
            secao("R", "RECEITAS", r["receitas"], T.OK)
            + [ft.Container(height=10)]
            + secao("P", "(−) DESPESAS", r["despesas"], T.DANGER)
            + [ft.Container(height=10),
               linha("RESULTADO DO PERÍODO", moeda(r["resultado"]), _perc(r["margem"]), forte=True,
                     cor=T.OK if positivo else T.DANGER, fundo=T.PRIMARY_CONTAINER)]
        )
        page.update()

    def carregar(_=None):
        periodo = _datas(page, f_ini, f_fim)
        if not periodo:
            return
        try:
            r = api.get("/relatorios/dre", params={"inicio": periodo[0], "fim": periodo[1]})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        dados["r"] = r
        alternados.clear()
        r_rec.value = moeda(r["receitas"]["total"])
        r_desp.value = moeda(r["despesas"]["total"])
        r_res.value = moeda(r["resultado"])
        r_res.color = T.OK if r["resultado"] >= 0 else T.DANGER
        r_margem.value = f'margem {_perc(r["margem"])}' if r["margem"] is not None else ""
        desenhar()

    def pdf(_):
        periodo = _datas(page, f_ini, f_fim)
        if periodo:
            page.launch_url(api.url_navegador("/relatorios-arquivo/dre.pdf", {
                "inicio": periodo[0], "fim": periodo[1], "detalhar": 1 if f_det.value else 0}))

    filtros = _filtros_card(
        [f_per, f_ini, f_fim, f_det,
         primary_button("Gerar", carregar, icon=ft.Icons.PLAY_ARROW),
         ghost_button("PDF", pdf, icon=ft.Icons.PICTURE_AS_PDF_OUTLINED)],
        [_bloco("Receitas", r_rec), _bloco("Despesas", r_desp),
         ft.Column(spacing=0, tight=True, controls=[T.section_label("Resultado"), r_res, r_margem])],
    )
    explica = ft.Text("Regime de caixa: entram as contas quitadas (data de pagamento dentro do "
                      "período), pelo valor pago. Clique numa linha para ver os títulos.",
                      size=12, color=T.MUTED)
    cabecalho = ft.Container(
        padding=ft.padding.symmetric(horizontal=14, vertical=8), bgcolor=T.SURFACE_ALT,
        content=ft.Row(spacing=8, controls=[
            ft.Container(width=18), ft.Container(_h("GRUPO / SUBGRUPO"), expand=True),
            ft.Container(_h("VALOR", text_align=ft.TextAlign.RIGHT), width=150,
                         alignment=ft.alignment.center_right),
            ft.Container(_h("% RECEITA", text_align=ft.TextAlign.RIGHT), width=80,
                         alignment=ft.alignment.center_right),
        ]),
    )
    carregar()
    return ft.Column(expand=True, spacing=12, controls=[filtros, explica, _painel(cabecalho, lista)])


# ============================================================ contas por período
def build_relatorio_contas(page: ft.Page, state, api) -> ft.Control:
    try:
        emitentes = [e for e in api.get("/emitentes") if e["ATIVO"]]
    except ApiError:
        emitentes = []
    try:
        grupos = api.get("/grupos-conta")
    except ApiError:
        grupos = []

    tela = {"tipo": page.session.get("rel_contas_tipo") or "A"}

    f_tipo = dropdown("Tipo", _TIPOS, value=tela["tipo"], width=200)
    f_base = dropdown("Data base", _BASES, value="vencimento", width=150,
                      on_change=lambda _: carregar())
    f_per, f_ini, f_fim = _filtro_periodo(lambda: carregar())
    f_sit = dropdown("Situação", _SITUACOES, value="todas", width=170, on_change=lambda _: carregar())
    f_grupo = dropdown("Grupo", [], value="0", width=210, on_change=lambda _: carregar())
    f_emit = dropdown("Emitente", [("0", "Todos os emitentes")] +
                      [(e["ID_EMITENTE"], e["NOME_FANTASIA"] or e["RAZAO_SOCIAL"]) for e in emitentes],
                      value="0", width=210, on_change=lambda _: carregar())

    # Totais: com um tipo só, valor / pago / aberto / vencido; com os dois,
    # créditos / débitos / saldo.
    t1, t2, t3, t4 = _numero(), _numero(T.OK), _numero(T.ACCENT), _numero(T.DANGER)
    l1, l2, l3, l4 = (ft.Text("", style=ft.TextStyle(size=11, weight=ft.FontWeight.W_600,
                                                    color=T.MUTED, letter_spacing=0.6))
                      for _ in range(4))
    b4 = ft.Column(spacing=0, tight=True, controls=[l4, t4])
    aviso = ft.Text("", size=12, color=T.ACCENT, visible=False)
    cabecalho = ft.Container()
    lista = ft.ListView(expand=True, spacing=0)

    def ambos() -> bool:
        return tela["tipo"] == "A"

    def opcoes_grupo():
        atual = f_grupo.value or "0"
        f_grupo.options = [ft.dropdown.Option(key="0", text="Todos os grupos")] + [
            ft.dropdown.Option(key=str(g["ID_GRUPO"]),
                               text=g["NOME"] + ("" if g["ATIVO"] else " (inativo)"))
            for g in grupos if ambos() or g["TIPO"] in (tela["tipo"], "A")
        ]
        f_grupo.value = atual if atual in {o.key for o in f_grupo.options} else "0"

    def _cab():
        return ft.Container(
            padding=ft.padding.symmetric(horizontal=14, vertical=8), bgcolor=T.SURFACE_ALT,
            content=ft.Row(spacing=12, controls=[
                *([ft.Container(_h("TIPO"), width=60)] if ambos() else []),
                ft.Container(_h("VENCIMENTO"), width=95),
                ft.Container(_h("PAGAMENTO"), width=95),
                ft.Container(_h("CLIENTE / FORNECEDOR" if ambos() else
                                ("CLIENTE" if tela["tipo"] == "R" else "FORNECEDOR")), expand=True),
                ft.Container(_h("GRUPO"), width=190),
                ft.Container(_h("VALOR", text_align=ft.TextAlign.RIGHT), width=120,
                             alignment=ft.alignment.center_right),
                ft.Container(_h("VALOR PAGO", text_align=ft.TextAlign.RIGHT), width=120,
                             alignment=ft.alignment.center_right),
                ft.Container(_h("SITUAÇÃO"), width=100),
            ]),
        )

    def aplicar_tipo():
        f_emit.visible = tela["tipo"] == "R" and len(emitentes) > 1
        opcoes_grupo()
        novo = _cab()
        cabecalho.content, cabecalho.padding, cabecalho.bgcolor = novo.content, novo.padding, novo.bgcolor

    def tipo_mudou(_):
        tela["tipo"] = f_tipo.value or "A"
        page.session.set("rel_contas_tipo", tela["tipo"])
        aplicar_tipo()
        carregar()

    f_tipo.on_change = tipo_mudou

    def _cor(item):
        if item["VENCIDA"]:
            return T.DANGER
        return {0: T.ACCENT, 1: T.OK, 2: T.MUTED}.get(item["STATUS"], T.MUTED)

    def _linha(i):
        grupo = (i["GRUPO"] or "—") + (f' › {i["SUBGRUPO"]}' if i.get("SUBGRUPO") else "")
        sub = i["DESCRICAO"] or ""
        if i.get("NUMERO_NFSE"):
            sub += f'  ·  NFS-e {i["NUMERO_NFSE"]}'
        credito = i["TIPO"] == "R"
        return ft.Container(
            padding=ft.padding.symmetric(horizontal=14, vertical=7),
            border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
            content=ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                *([ft.Container(ft.Text("Crédito" if credito else "Débito", size=12,
                                        color=T.OK if credito else T.DANGER,
                                        weight=ft.FontWeight.W_600), width=60)] if ambos() else []),
                ft.Container(T.mono(iso_para_br(i["DATA_VENCIMENTO"]), 12,
                                    T.DANGER if i["VENCIDA"] else T.MUTED), width=95),
                ft.Container(T.mono(iso_para_br(i["DATA_PAGAMENTO"]) or "—", 12, T.MUTED), width=95),
                ft.Column(spacing=1, expand=True, controls=[
                    ft.Text(i["PESSOA"] or "—", size=13, weight=ft.FontWeight.W_600, color=T.INK,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(sub, size=12, color=T.MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ]),
                ft.Container(ft.Text(grupo, size=12, color=T.INK, max_lines=1,
                                     overflow=ft.TextOverflow.ELLIPSIS, tooltip=grupo), width=190),
                ft.Container(ft.Text(moeda(i["VALOR"]), font_family=T.MONO, size=13, color=T.INK),
                             width=120, alignment=ft.alignment.center_right),
                ft.Container(ft.Text(moeda(i["VALOR_PAGO"]) if i["VALOR_PAGO"] is not None else "—",
                                     font_family=T.MONO, size=13, color=T.MUTED),
                             width=120, alignment=ft.alignment.center_right),
                ft.Container(T.pill(i["STATUS_TEXTO"], _cor(i)), width=100),
            ]),
        )

    def parametros():
        periodo = _datas(page, f_ini, f_fim)
        if not periodo:
            return None
        return {"tipo": tela["tipo"], "base": f_base.value or "vencimento",
                "inicio": periodo[0], "fim": periodo[1],
                "situacao": "" if f_sit.value == "todas" else (f_sit.value or ""),
                "id_grupo": int(f_grupo.value or 0),
                "id_emitente": int(f_emit.value or 0) if f_emit.visible else 0}

    def mostrar_totais(r):
        tr, tp = r["totais"]["R"], r["totais"]["P"]
        if ambos():
            l1.value, t1.value = "CRÉDITOS", moeda(tr["valor"])
            l2.value, t2.value = "DÉBITOS", moeda(tp["valor"])
            saldo = tr["valor"] - tp["valor"]
            l3.value, t3.value = "SALDO", moeda(saldo)
            t1.color, t2.color, t3.color = T.OK, T.DANGER, (T.OK if saldo >= 0 else T.DANGER)
            b4.visible = False
        else:
            t = tr if tela["tipo"] == "R" else tp
            l1.value, t1.value, t1.color = "TOTAL", moeda(t["valor"]), T.INK
            l2.value, t2.value, t2.color = ("RECEBIDO" if tela["tipo"] == "R" else "PAGO"), moeda(t["pago"]), T.OK
            l3.value, t3.value, t3.color = "EM ABERTO", moeda(t["aberto"]), T.ACCENT
            l4.value, t4.value = "VENCIDO", moeda(t["vencido"])
            b4.visible = True

    def carregar(_=None):
        p = parametros()
        if not p:
            return
        try:
            r = api.get("/relatorios/contas", params=p, timeout=60)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        mostrar_totais(r)
        qtd = len(r["itens"])
        aviso.visible = True
        aviso.color = T.ACCENT if r["cortado"] else T.MUTED
        aviso.value = (f'Mostrando as primeiras {r["limite"]} contas: reduza o período.'
                       if r["cortado"] else f"{qtd} conta(s).")
        lista.controls = [_linha(i) for i in r["itens"]] or [
            ft.Container(padding=30, content=ft.Text("Nenhuma conta com esses filtros.",
                                                     color=T.MUTED, size=13))]
        page.update()

    def texto_filtros() -> str:
        partes = []
        if f_sit.value != "todas":
            partes.append(dict(_SITUACOES)[f_sit.value])
        if f_grupo.value and f_grupo.value != "0":
            partes.append("Grupo " + next((o.text for o in f_grupo.options if o.key == f_grupo.value), ""))
        if f_emit.visible and f_emit.value and f_emit.value != "0":
            partes.append("Emitente " + next((o.text for o in f_emit.options if o.key == f_emit.value), ""))
        return " · ".join(partes)

    def pdf(_):
        p = parametros()
        if p:
            page.launch_url(api.url_navegador("/relatorios-arquivo/contas.pdf",
                                              {**p, "filtros": texto_filtros()}))

    def csv(_):
        p = parametros()
        if p:
            page.launch_url(api.url_navegador("/relatorios-arquivo/contas.csv", p))

    filtros = _filtros_card(
        [f_tipo, f_base, f_per, f_ini, f_fim, f_sit, f_grupo, f_emit,
         primary_button("Gerar", carregar, icon=ft.Icons.PLAY_ARROW),
         ghost_button("PDF", pdf, icon=ft.Icons.PICTURE_AS_PDF_OUTLINED),
         ghost_button("Planilha", csv, icon=ft.Icons.TABLE_VIEW_OUTLINED)],
        [ft.Column(spacing=0, tight=True, controls=[l1, t1]),
         ft.Column(spacing=0, tight=True, controls=[l2, t2]),
         ft.Column(spacing=0, tight=True, controls=[l3, t3]),
         b4],
    )

    aplicar_tipo()
    carregar()
    return ft.Column(expand=True, spacing=12, controls=[filtros, aviso, _painel(cabecalho, lista)])
