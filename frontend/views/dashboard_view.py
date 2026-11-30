"""Painel financeiro — tela inicial depois do login.

Mês escolhido (padrão: o corrente), em regime de caixa como a DRE:
- indicadores: receitas, despesas, resultado e saldo projetado do mês, com a
  comparação com o mês anterior, e total de NFS-e emitidas (por competência);
- receitas x despesas por grupo de contas;
- evolução dos últimos 6 meses;
- faturamento por cliente (NFS-e autorizadas, top 10);
- atenção: recebimentos a faturar, contas vencidas/próximas e clientes que
  pagaram no mês anterior e ainda não neste.
"""

from datetime import date

import flet as ft

import theme as T
from api import ApiError
from components.ui import moeda, toast

_ALTURA_EVO = 150   # altura máxima das colunas da evolução


def _barra(frac: float, cor: str, altura: int = 8) -> ft.Control:
    """Barra horizontal proporcional (0..1) que ocupa a largura disponível."""
    n = int(round(max(0.0, min(1.0, frac)) * 1000))
    trilho = ft.Container(height=altura, border_radius=altura / 2, bgcolor=T.SURFACE_ALT)
    if n == 0:
        return trilho
    partes = [ft.Container(height=altura, border_radius=altura / 2, bgcolor=cor, expand=n)]
    if n < 1000:
        partes.append(ft.Container(expand=1000 - n))
    return ft.Stack([trilho, ft.Row(partes, spacing=0)], height=altura)


def _titulo(texto: str, sub: str = "") -> ft.Control:
    linhas = [T.display(texto, size=15)]
    if sub:
        linhas.append(ft.Text(sub, size=12, color=T.MUTED))
    return ft.Column(linhas, spacing=2)


def _variacao(perc, ref: str, bom_subir: bool = True) -> ft.Control:
    if perc is None:
        return ft.Text(f"sem dados em {ref}", size=12, color=T.MUTED)
    subiu = perc >= 0
    cor = T.OK if subiu == bom_subir else T.DANGER
    if perc == 0:
        cor = T.MUTED
    seta = ft.Icons.ARROW_UPWARD if subiu else ft.Icons.ARROW_DOWNWARD
    return ft.Row([
        ft.Icon(seta, size=14, color=cor),
        ft.Text(f"{abs(perc):.1f}%".replace(".", ","), size=12, color=cor, weight=ft.FontWeight.W_600),
        ft.Text(f"vs {ref}", size=12, color=T.MUTED),
    ], spacing=3, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def build_dashboard(page: ft.Page, state, api, ir_para) -> ft.Control:
    hoje = date.today()
    atual = {"ano": hoje.year, "mes": hoje.month}

    rotulo_mes = T.display("", size=18)
    corpo = ft.Column(spacing=12)

    # ------------------------------------------------------------ blocos
    def kpi(titulo, valor, cor, rodape: ft.Control, icone):
        return T.card(ft.Column(spacing=6, controls=[
            ft.Row([ft.Icon(icone, size=18, color=T.MUTED), T.section_label(titulo)], spacing=6),
            T.display(moeda(valor), size=24, color=cor),
            rodape,
        ]), padding=16)

    def indicadores(d):
        k, ant = d["indicadores"], d["rotulo_anterior"]
        res_cor = T.OK if k["resultado"] >= 0 else T.DANGER
        margem = (f'margem {k["margem"]:.1f}%'.replace(".", ",") if k["margem"] is not None
                  else "sem receitas no mês")
        proj_cor = T.OK if k["projetado"] >= 0 else T.DANGER

        # Notas fiscais: quantidade, cancelamentos e divisão por emitente
        txt_qtd = f'{k["notas_qtd"]} nota(s)'
        if k["notas_canceladas"]:
            txt_qtd += f' · {k["notas_canceladas"]} cancelada(s)'
        linhas_nf = [_variacao(k["notas_var"], ant, True),
                     ft.Text(txt_qtd, size=12, color=T.MUTED, max_lines=1,
                             overflow=ft.TextOverflow.ELLIPSIS)]
        dica_nf = ["NFS-e autorizadas com competência no mês (canceladas não somam)."]
        for e in k["notas_emitentes"]:
            dica_nf.append(f'{e["EMITENTE"]}: {moeda(e["total"])} ({e["quantidade"]} nota(s))')
        dica_nf.append(f'{ant}: {moeda(k["notas_total_ant"])} ({k["notas_qtd_ant"]} nota(s))')

        # 5 lado a lado só em tela larga (≥1200px); abaixo disso, 2 por linha
        col = {"xs": 10, "sm": 5, "xl": 2}
        return ft.ResponsiveRow(columns=10, spacing=12, run_spacing=12, controls=[
            ft.Container(kpi("Receitas recebidas", k["receitas"], T.INK,
                             ft.Column([_variacao(k["receitas_var"], ant, True),
                                        ft.Text(f'{k["receitas_qtd"]} conta(s) quitada(s)', size=12,
                                                color=T.MUTED)], spacing=2),
                             ft.Icons.SOUTH_WEST), col=col),
            ft.Container(kpi("Despesas pagas", k["despesas"], T.INK,
                             ft.Column([_variacao(k["despesas_var"], ant, False),
                                        ft.Text(f'{k["despesas_qtd"]} conta(s) paga(s)', size=12,
                                                color=T.MUTED)], spacing=2),
                             ft.Icons.NORTH_EAST), col=col),
            ft.Container(kpi("Resultado do mês", k["resultado"], res_cor,
                             ft.Column([ft.Text(margem, size=12, color=T.MUTED),
                                        ft.Text(f'{ant}: {moeda(k["resultado_ant"])}', size=12,
                                                color=T.MUTED)], spacing=2),
                             ft.Icons.BALANCE), col=col),
            ft.Container(kpi("Projetado no mês",k["projetado"], proj_cor,
                             ft.Column([ft.Text(f'+ {moeda(k["a_receber"])} a receber', size=12,
                                                color=T.MUTED),
                                        ft.Text(f'- {moeda(k["a_pagar"])} a pagar', size=12,
                                                color=T.MUTED)], spacing=2),
                             ft.Icons.TRENDING_UP), col=col),
            ft.Container(kpi("Notas fiscais emitidas", k["notas_total"], T.PRIMARY,
                             ft.Column(linhas_nf, spacing=2),
                             ft.Icons.RECEIPT_LONG_OUTLINED),
                         col={"xs": 10, "sm": 10, "xl": 2},
                         tooltip="\n".join(dica_nf)),
        ])

    def por_grupo(d):
        g, k = d["grupos"], d["indicadores"]
        escala = max(k["receitas"], k["despesas"]) or 1

        def secao(nome, total, itens, cor):
            linhas = [ft.Row([
                ft.Text(nome, size=13, weight=ft.FontWeight.W_700, color=cor, expand=True),
                ft.Text(moeda(total), size=13, weight=ft.FontWeight.W_700, color=cor,
                        font_family=T.MONO),
            ])]
            if not itens:
                linhas.append(ft.Text("Nada quitado no mês.", size=12, color=T.MUTED))
            for i in itens:
                perc = f'{i["perc"]:.1f}%'.replace(".", ",") if i["perc"] is not None else ""
                linhas.append(ft.Column(spacing=4, controls=[
                    ft.Row([
                        ft.Text(i["GRUPO"], size=12, color=T.INK, expand=True, max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                tooltip=f'{i["quantidade"]} conta(s)'),
                        ft.Text(perc, size=11, color=T.MUTED, width=48, text_align=ft.TextAlign.RIGHT),
                        ft.Text(moeda(i["total"]), size=12, color=T.INK, font_family=T.MONO,
                                width=110, text_align=ft.TextAlign.RIGHT),
                    ], spacing=8),
                    _barra(i["total"] / escala, cor),
                ]))
            return ft.Column(linhas, spacing=10)

        return T.card(ft.Column(spacing=14, controls=[
            _titulo("Receitas × Despesas por grupo",
                    f'Contas quitadas em {d["rotulo"]} (regime de caixa). Barras na mesma escala.'),
            secao("Receitas", k["receitas"], g["R"], T.OK),
            ft.Divider(height=1, color=T.LINE),
            secao("Despesas", k["despesas"], g["P"], T.DANGER),
        ]), padding=16)

    def evolucao(d):
        meses = d["evolucao"]
        escala = max([max(m["receitas"], m["despesas"]) for m in meses] + [1])

        def coluna(valor, cor, tip):
            h = int(round(valor / escala * _ALTURA_EVO))
            return ft.Container(width=16, height=max(h, 2 if valor else 0), bgcolor=cor,
                                border_radius=ft.border_radius.only(top_left=4, top_right=4),
                                tooltip=tip)

        grupos = []
        for m in meses:
            cor_res = T.MUTED if not m["resultado"] else (T.OK if m["resultado"] > 0 else T.DANGER)
            destaque = m["mes"] == d["mes"]
            grupos.append(ft.Column(
                expand=True, spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(height=_ALTURA_EVO, alignment=ft.alignment.bottom_center,
                                 content=ft.Row(
                                     [coluna(m["receitas"], T.OK, f'Receitas {moeda(m["receitas"])}'),
                                      coluna(m["despesas"], T.DANGER, f'Despesas {moeda(m["despesas"])}')],
                                     spacing=3, alignment=ft.MainAxisAlignment.CENTER,
                                     vertical_alignment=ft.CrossAxisAlignment.END)),
                    ft.Text(m["rotulo"], size=11, color=T.INK if destaque else T.MUTED,
                            weight=ft.FontWeight.W_700 if destaque else None),
                    ft.Text(moeda(m["resultado"]).replace("R$ ", ""), size=10, color=cor_res,
                            font_family=T.MONO, tooltip="Resultado do mês"),
                ]))

        def legenda(cor, texto):
            return ft.Row([ft.Container(width=10, height=10, bgcolor=cor, border_radius=2),
                           ft.Text(texto, size=11, color=T.MUTED)], spacing=4)

        return T.card(ft.Column(spacing=14, controls=[
            ft.Row([_titulo("Evolução", "Últimos 6 meses · resultado abaixo de cada mês"),
                    ft.Row([legenda(T.OK, "Receitas"), legenda(T.DANGER, "Despesas")], spacing=10)],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row(grupos, spacing=4, vertical_alignment=ft.CrossAxisAlignment.END),
        ]), padding=16)

    def clientes(d):
        c = d["clientes"]
        topo = c["itens"][0]["total"] if c["itens"] else 1
        linhas = []
        for pos, i in enumerate(c["itens"], start=1):
            perc = f'{i["perc"]:.1f}%'.replace(".", ",") if i["perc"] is not None else ""
            linhas.append(ft.Column(spacing=4, controls=[
                ft.Row([
                    ft.Text(f"{pos}", size=11, color=T.MUTED, width=18),
                    ft.Text(i["CLIENTE"], size=12, color=T.INK, expand=True, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            tooltip=f'{i["CLIENTE"]} · {i["quantidade"]} nota(s)'),
                    ft.Text(perc, size=11, color=T.MUTED, width=48, text_align=ft.TextAlign.RIGHT),
                    ft.Text(moeda(i["total"]), size=12, color=T.INK, font_family=T.MONO,
                            width=110, text_align=ft.TextAlign.RIGHT),
                ], spacing=8),
                ft.Container(_barra(i["total"] / topo, T.PRIMARY, 6), padding=ft.padding.only(left=26)),
            ]))
        if c["outros"]:
            o = c["outros"]
            linhas.append(ft.Row([
                ft.Text(f'+ {o["clientes"]} outro(s) cliente(s)', size=12, color=T.MUTED, expand=True),
                ft.Text(f'{o["perc"]:.1f}%'.replace(".", ",") if o["perc"] is not None else "",
                        size=11, color=T.MUTED, width=48, text_align=ft.TextAlign.RIGHT),
                ft.Text(moeda(o["total"]), size=12, color=T.MUTED, font_family=T.MONO,
                        width=110, text_align=ft.TextAlign.RIGHT),
            ], spacing=8))
        if not linhas:
            linhas.append(ft.Text("Nenhuma NFS-e autorizada no mês.", size=12, color=T.MUTED))

        def mini(rotulo, valor):
            return ft.Column([T.section_label(rotulo), T.display(valor, size=16)], spacing=0)

        conc = c["concentracao_top3"]
        resumo = ft.Row(wrap=True, spacing=24, run_spacing=8, controls=[
            mini("Faturado", moeda(c["total"])),
            mini("Notas", str(c["notas"])),
            mini("Clientes", str(c["clientes"])),
            mini("Ticket médio", moeda(c["ticket_medio"])),
            mini("Top 3", f"{conc:.1f}%".replace(".", ",") if conc is not None else "—"),
        ])
        return T.card(ft.Column(spacing=12, controls=[
            _titulo("Faturamento por cliente", f'NFS-e autorizadas com competência em {d["rotulo"]}'),
            resumo,
            ft.Divider(height=1, color=T.LINE),
            *linhas,
        ]), padding=16)

    def atencao(d):
        a = d["atencao"]
        itens = []

        def item(icone, cor, texto, qv, rota, dica):
            if not qv["quantidade"]:
                return
            itens.append(ft.Container(
                padding=ft.padding.symmetric(horizontal=10, vertical=8), border_radius=8,
                bgcolor=T.SURFACE_ALT, ink=True, tooltip=dica,
                on_click=lambda _: ir_para(rota),
                content=ft.Row([
                    ft.Icon(icone, color=cor, size=20),
                    ft.Text(f'{texto} ({qv["quantidade"]})', size=13, color=T.INK, expand=True),
                    ft.Text(moeda(qv["valor"]), size=13, color=cor, font_family=T.MONO,
                            weight=ft.FontWeight.W_600),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=T.MUTED, size=18),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ))

        item(ft.Icons.RECEIPT_LONG_OUTLINED, T.PRIMARY, "Recebimentos sem nota emitida",
             a["a_faturar"], "/recebimentos", f'Entradas de {d["rotulo"]} ainda sem NFS-e autorizada')
        item(ft.Icons.ERROR_OUTLINE, T.DANGER, "A receber vencido", a["receber_vencido"], "/contas",
             "Contas a receber em aberto com vencimento passado")
        item(ft.Icons.EVENT_BUSY, T.DANGER, "A pagar vencido", a["pagar_vencido"], "/contas",
             "Contas a pagar em aberto com vencimento passado")
        item(ft.Icons.EVENT_OUTLINED, T.ACCENT, "A pagar nos próximos 7 dias", a["pagar_7dias"],
             "/contas", "Vencimento de hoje até daqui a 7 dias")
        item(ft.Icons.EVENT_AVAILABLE, T.INFO, "A receber nos próximos 7 dias", a["receber_7dias"],
             "/contas", "Vencimento de hoje até daqui a 7 dias")

        sem = a["sem_pagamento"]
        bloco_sem = []
        if sem["quantidade"]:
            bloco_sem = [
                ft.Divider(height=1, color=T.LINE),
                ft.Row([
                    ft.Icon(ft.Icons.PERSON_OFF_OUTLINED, color=T.ACCENT, size=20),
                    ft.Text(f'Pagaram em {d["rotulo_anterior"]} e ainda não em {d["rotulo"]} '
                            f'({sem["quantidade"]})', size=13, color=T.INK, expand=True),
                    ft.Text(moeda(sem["valor"]), size=13, color=T.ACCENT, font_family=T.MONO,
                            weight=ft.FontWeight.W_600, tooltip=f'Valor pago em {d["rotulo_anterior"]}'),
                ], spacing=8),
                *[ft.Row([
                    ft.Text(c["CLIENTE"], size=12, color=T.MUTED, expand=True, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(moeda(c["valor_anterior"]), size=12, color=T.MUTED, font_family=T.MONO),
                ], spacing=8) for c in sem["itens"]],
            ]
            if sem["quantidade"] > len(sem["itens"]):
                bloco_sem.append(ft.Text(f'+ {sem["quantidade"] - len(sem["itens"])} outro(s)',
                                         size=12, color=T.MUTED))

        if not itens and not bloco_sem:
            itens.append(ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, color=T.OK, size=20),
                                 ft.Text("Nada pendente: sem vencidos, nada a faturar.", size=13,
                                         color=T.MUTED)], spacing=8))
        return T.card(ft.Column(spacing=8, controls=[
            _titulo("Atenção", "Clique para abrir a tela correspondente"),
            *itens, *bloco_sem,
        ]), padding=16)

    # ------------------------------------------------------------ carga
    def carregar():
        mes = f'{atual["ano"]:04d}-{atual["mes"]:02d}'
        try:
            d = api.get("/dashboard", params={"mes": mes})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        rotulo_mes.value = d["rotulo"]
        btn_prox.disabled = d["mes_corrente"]
        corpo.controls = [
            indicadores(d),
            ft.ResponsiveRow(spacing=12, run_spacing=12, controls=[
                ft.Container(por_grupo(d), col={"xs": 12, "lg": 7}),
                ft.Container(atencao(d), col={"xs": 12, "lg": 5}),
            ]),
            ft.ResponsiveRow(spacing=12, run_spacing=12, controls=[
                ft.Container(evolucao(d), col={"xs": 12, "lg": 5}),
                ft.Container(clientes(d), col={"xs": 12, "lg": 7}),
            ]),
        ]
        page.update()

    def mudar(desloc: int):
        i = atual["ano"] * 12 + atual["mes"] - 1 + desloc
        atual["ano"], atual["mes"] = divmod(i, 12)
        atual["mes"] += 1
        carregar()

    def voltar_hoje():
        atual.update({"ano": hoje.year, "mes": hoje.month})
        carregar()

    btn_prox = ft.IconButton(ft.Icons.CHEVRON_RIGHT, icon_color=T.INK, tooltip="Próximo mês",
                             on_click=lambda _: mudar(1))
    topo = T.card(ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
        ft.Icon(ft.Icons.CALENDAR_MONTH_OUTLINED, color=T.PRIMARY),
        ft.Container(ft.Text("Mês de referência · valores pelo regime de caixa (data do pagamento)",
                             size=13, color=T.MUTED), expand=True),
        ft.IconButton(ft.Icons.CHEVRON_LEFT, icon_color=T.INK, tooltip="Mês anterior",
                      on_click=lambda _: mudar(-1)),
        ft.Container(rotulo_mes, width=110, alignment=ft.alignment.center),
        btn_prox,
        ft.TextButton("Mês atual", style=ft.ButtonStyle(color=T.MUTED), on_click=lambda _: voltar_hoje()),
        ft.IconButton(ft.Icons.REFRESH, icon_color=T.MUTED, tooltip="Atualizar",
                      on_click=lambda _: carregar()),
    ]), padding=10)

    carregar()
    return ft.Column(expand=True, spacing=12, scroll=ft.ScrollMode.AUTO, controls=[topo, corpo])
