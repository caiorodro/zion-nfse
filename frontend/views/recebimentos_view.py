"""Recebimentos bancários (Cora e InfinitePay): baixa as entradas do extrato,
mostra quem pagou e o que ainda falta faturar.

Por recebimento:
- "Salvar cliente": cadastra o pagador (CNPJ/CPF; a Receita completa os
  dados de CNPJ) e vincula aos recebimentos do mesmo documento;
- "Gerar nota de serviço": cria o rascunho da NFS-e, que só pode ser emitido
  depois de confirmar o emitente e a descrição dos serviços.
Em lote: marca os recebimentos (com cliente) e "Emitir notas selecionadas"
abre uma janela para confirmar emitente e descrição; as notas são geradas e
transmitidas uma após a outra (valor e competência de cada recebimento).
A sincronização também alimenta o contas a receber (entradas) e o contas a
pagar (saídas do Cora).
"""

from datetime import date

import flet as ft

import theme as T
from api import ApiError
from components.ui import (
    br_para_iso, confirmar, data_br, doc_fmt, dropdown, ghost_button, moeda,
    primary_button, text_field, toast,
)
from config import HTTP_TIMEOUT_LONGO

# Chaves "todos"/"todas" (e não ""): o Dropdown do Flet não seleciona opção de chave vazia.
_SITUACOES = [("pendente", "A faturar"), ("emitida", "Com NFS-e"), ("ignorada", "Ignorados"),
              ("todos", "Todos")]
_ORIGENS = [("todas", "Todas as origens"), ("CORA", "Cora"), ("INFINITEPAY", "InfinitePay"),
            ("PICPAY", "PicPay")]
_NOME_ORIGEM = {"CORA": "Cora", "INFINITEPAY": "InfinitePay", "PICPAY": "PicPay"}

_PILL = {
    "PENDENTE": ("A faturar", T.ACCENT),
    "NFSE_RASCUNHO": ("Rascunho", T.MUTED),
    "NFSE_REJEITADA": ("Rejeitada", T.DANGER),
    "NFSE_EMITIDA": ("NFS-e emitida", T.OK),
    "IGNORADO": ("Ignorado", T.MUTED),
}
# Situações que entram na emissão em lote (rascunho/rejeitada são reaproveitadas)
_LOTE = ("PENDENTE", "NFSE_RASCUNHO", "NFSE_REJEITADA")


def _nome_emit(e) -> str:
    return e.get("NOME_FANTASIA") or e.get("RAZAO_SOCIAL") or "?"


def build_recebimentos(page: ft.Page, state, api, ir_para) -> ft.Control:
    hoje = date.today()
    f_ini = text_field("De", value=data_br(hoje.replace(day=1)), width=130, mono=True)
    f_fim = text_field("Até", value=data_br(hoje), width=130, mono=True)
    f_sit = dropdown("Situação", _SITUACOES, value="pendente", width=170,
                     on_change=lambda _: carregar())
    f_origem = dropdown("Origem", _ORIGENS, value="todas", width=170, on_change=lambda _: carregar())
    f_criar = ft.Checkbox(label="Cadastrar pagadores novos", value=True,
                          label_style=ft.TextStyle(color=T.MUTED, size=13),
                          active_color=T.PRIMARY, check_color=T.ON_PRIMARY)
    f_financeiro = ft.Checkbox(label="Lançar no contas a receber/pagar", value=True,
                               tooltip="Entradas dão baixa nas contas a receber (ou viram conta "
                                       "paga); saídas do Cora viram contas a pagar.",
                               label_style=ft.TextStyle(color=T.MUTED, size=13),
                               active_color=T.PRIMARY, check_color=T.ON_PRIMARY)

    resumo_qtd = ft.Text("—", size=22, weight=ft.FontWeight.W_700, color=T.INK)
    resumo_total = ft.Text("—", size=22, weight=ft.FontWeight.W_700, color=T.PRIMARY,
                           font_family=T.MONO)
    progresso = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False, color=T.PRIMARY)

    lista = ft.ListView(expand=True, spacing=0)

    try:
        emitentes = [e for e in api.get("/emitentes") if e["ATIVO"]]
    except ApiError:
        emitentes = []

    # Seleção para emissão em lote: ID_RECEBIMENTO -> item (ordem da lista)
    itens_lista: list = []
    marcados: dict = {}
    chk_todos = ft.Checkbox(value=False, active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                            tooltip="Marcar todos que podem ser emitidos",
                            on_change=lambda e: marcar_todos(bool(e.control.value)))
    btn_lote = primary_button("Emitir notas selecionadas", lambda _: emitir_lote(),
                              icon=ft.Icons.RECEIPT_LONG_OUTLINED)
    btn_lote.visible = False

    def periodo():
        ini, fim = br_para_iso(f_ini.value), br_para_iso(f_fim.value)
        if not ini or not fim:
            toast(page, "Datas no formato dd/mm/aaaa.", erro=True)
            return None
        return ini, fim

    # ---------------------------------------------------------------- ações
    def gerar_nfse(item):
        if not item["ID_CLIENTE"]:
            # Sem cliente: cadastra primeiro e, salvo, gera a nota.
            salvar_cliente(item, depois=lambda atualizado: gerar_nfse(atualizado))
            return
        try:
            nota = api.post(f'/nfse/recebimento/{item["ID_RECEBIMENTO"]}')
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        page.session.set("abrir_nfse", nota["ID_NFSE"])
        ir_para("/notas")

    def salvar_cliente(item, depois=None):
        doc = text_field("CNPJ ou CPF *", value=doc_fmt(item["DOC_PAGADOR"]), width=240, mono=True,
                         max_length=18)
        razao = text_field("Razão social / nome", value=(item["NOME_PAGADOR"] or "").upper(),
                           width=420, uppercase=True, max_length=150)
        email = text_field("E-mail", width=270, max_length=120)
        fone = text_field("Telefone", width=140, mono=True, max_length=20)
        erro = ft.Text("", size=12, color=T.DANGER, visible=False)
        btn_ok = primary_button("Salvar cliente", lambda _: faz(), icon=ft.Icons.PERSON_ADD_ALT)

        def fechar(_=None):
            page.close(dlg)

        def faz():
            btn_ok.disabled = True
            erro.visible = False
            page.update()
            try:
                r = api.post(f'/recebimentos/{item["ID_RECEBIMENTO"]}/salvar-cliente',
                             json={"CNPJ": doc.value or "", "RAZAO_SOCIAL": razao.value or "",
                                   "EMAIL": email.value or "", "TELEFONE": fone.value or ""},
                             timeout=40)
            except ApiError as ex:
                erro.value = ex.detail
                erro.visible = True
                btn_ok.disabled = False
                page.update()
                return
            page.close(dlg)
            msg = ("Cliente cadastrado" if r.get("CLIENTE_CRIADO") else "Cliente já existia e foi vinculado")
            if r.get("OUTROS_VINCULADOS"):
                msg += f' (+{r["OUTROS_VINCULADOS"]} recebimento(s) do mesmo documento)'
            toast(page, msg + ".")
            carregar()
            if depois:
                depois(r)

        doc.on_submit = lambda _: faz()
        valor = f'{item["DATA_RECEBIMENTO"]} · {moeda(item["VALOR"])}'
        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=T.SURFACE,
            title=T.display("Salvar cliente", size=18),
            content=ft.Container(width=440, content=ft.Column(tight=True, spacing=12, controls=[
                ft.Text(f"Pagador do recebimento de {valor}.", size=13, color=T.MUTED),
                doc,
                razao,
                ft.Row([email, fone], spacing=12),
                ft.Text("Com CNPJ, razão social e endereço vêm da Receita. Sem endereço, o "
                        "cliente recebe o do emitente padrão — confira depois em Clientes.",
                        size=12, color=T.MUTED),
                erro,
            ])),
            actions=[
                ft.TextButton("Cancelar", on_click=fechar, style=ft.ButtonStyle(color=T.MUTED)),
                btn_ok,
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def abrir_nfse(item):
        page.session.set("abrir_nfse", item["ID_NFSE"])
        ir_para("/notas")

    def alternar_ignorar(item):
        ignorar = item["SITUACAO"] != "IGNORADO"

        def faz():
            try:
                api.post(f'/recebimentos/{item["ID_RECEBIMENTO"]}/ignorar',
                         params={"ignorar": ignorar})
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            carregar()

        if ignorar:
            confirmar(page, "Ignorar este recebimento? Ele não entra na lista do que falta faturar.",
                      faz, confirmar_label="Ignorar", perigo=False)
        else:
            faz()

    def sincronizar():
        p = periodo()
        if not p:
            return
        progresso.visible = True
        btn_sync.disabled = True
        page.update()
        try:
            r = api.post("/recebimentos/sincronizar",
                         params={"inicio": p[0], "fim": p[1], "criar_clientes": bool(f_criar.value),
                                 "lancar_financeiro": bool(f_financeiro.value)},
                         timeout=HTTP_TIMEOUT_LONGO)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        finally:
            progresso.visible = False
            btn_sync.disabled = False
            page.update()
        msg = (f'{r["novos"]} entrada(s) nova(s) do Cora, '
               f'{r["clientes_criados"]} cliente(s) cadastrado(s).')
        if f_financeiro.value:
            msg += (f' Financeiro: {r.get("contas_baixadas", 0)} conta(s) baixada(s), '
                    f'{r.get("contas_lancadas", 0)} lançada(s), '
                    f'{r.get("pagamentos_lancados", 0)} saída(s) em contas a pagar.')
        if r.get("aviso"):
            toast(page, f'{msg} Atenção: {r["aviso"]}', erro=True)
        else:
            toast(page, msg)
        carregar()

    # ------------------------------------------------------- emissão em lote
    def _elegivel(item) -> bool:
        return item["SITUACAO"] in _LOTE and bool(item["ID_CLIENTE"])

    def selecao_mudou():
        n = len(marcados)
        elegiveis = [i for i in itens_lista if _elegivel(i)]
        btn_lote.visible = n > 0
        btn_lote.text = f"Emitir notas ({n} · {moeda(sum(i['VALOR'] for i in marcados.values()))})"
        chk_todos.value = bool(elegiveis) and n == len(elegiveis)
        page.update()

    def marcar(item, valor: bool):
        if valor:
            marcados[item["ID_RECEBIMENTO"]] = item
        else:
            marcados.pop(item["ID_RECEBIMENTO"], None)
        selecao_mudou()

    def marcar_todos(valor: bool):
        marcados.clear()
        if valor:
            marcados.update({i["ID_RECEBIMENTO"]: i for i in itens_lista if _elegivel(i)})
        for c in lista.controls:
            chk = getattr(c, "data", None)
            if isinstance(chk, ft.Checkbox) and chk.visible and not chk.disabled:
                chk.value = valor
        selecao_mudou()

    def emitir_lote():
        selecionados = [i for i in itens_lista if i["ID_RECEBIMENTO"] in marcados]
        if not selecionados:
            return
        if not emitentes:
            toast(page, "Cadastre um emitente ativo antes de emitir.", erro=True)
            return
        total = sum(i["VALOR"] for i in selecionados)
        padrao = next((e for e in emitentes if e.get("PADRAO")), emitentes[0])

        d_emit = dropdown("Emitente das notas *",
                          [(e["ID_EMITENTE"], _nome_emit(e)) for e in emitentes],
                          value=str(padrao["ID_EMITENTE"]), width=460)
        emit_info = ft.Text("", size=12, color=T.MUTED)
        d_desc = text_field("Descrição dos serviços *", width=460, multiline=True, min_lines=3,
                            max_length=2000, uppercase=True,
                            value=(padrao.get("DESCRICAO_SERVICO") or "").upper())
        chk_emit = ft.Checkbox(label="Confirmo o emitente", active_color=T.PRIMARY,
                               check_color=T.ON_PRIMARY,
                               label_style=ft.TextStyle(color=T.INK, size=13))
        chk_desc = ft.Checkbox(label="Confirmo a descrição dos serviços", active_color=T.PRIMARY,
                               check_color=T.ON_PRIMARY,
                               label_style=ft.TextStyle(color=T.INK, size=13))
        erro = ft.Text("", size=12, color=T.DANGER, visible=False)
        btn_ok = primary_button(f"Emitir {len(selecionados)} nota(s)", lambda _: confirmar_lote(),
                                icon=ft.Icons.SEND)
        anterior = {"emit": padrao}

        def emit_atual():
            return next((e for e in emitentes if str(e["ID_EMITENTE"]) == d_emit.value), None)

        def ajustar(_=None):
            e = emit_atual()
            if e:
                emit_info.value = "  ·  ".join((
                    doc_fmt(e.get("CNPJ")),
                    "PRODUÇÃO RESTRITA (testes, sem valor fiscal)" if e.get("AMBIENTE_NFSE") == 2
                    else "produção",
                ))
                emit_info.color = T.ACCENT if e.get("AMBIENTE_NFSE") == 2 else T.MUTED
                chk_emit.label = f"Confirmo o emitente: {_nome_emit(e)}"
            btn_ok.disabled = not (chk_emit.value and chk_desc.value and e
                                   and (d_desc.value or "").strip())
            if d_emit.page:
                page.update()

        def emit_mudou(_):
            # Descrição ainda é a padrão do emitente anterior? Troca pela do novo.
            novo, antigo = emit_atual(), anterior["emit"]
            if novo and (not d_desc.value or (antigo and d_desc.value ==
                                              (antigo.get("DESCRICAO_SERVICO") or "").upper())):
                d_desc.value = (novo.get("DESCRICAO_SERVICO") or "").upper()
            anterior["emit"] = novo
            chk_emit.value = False  # confirmar de novo o emitente escolhido
            ajustar()

        def desc_mudou(_):
            chk_desc.value = False
            ajustar()

        def confirmar_lote():
            e = emit_atual()
            descricao = (d_desc.value or "").strip()
            if not (e and descricao and chk_emit.value and chk_desc.value):
                erro.value, erro.visible = "Confirme o emitente e a descrição.", True
                page.update()
                return
            page.close(dlg)
            _executar_lote(selecionados, e, descricao)

        d_emit.on_change = emit_mudou
        d_desc.on_change = desc_mudou
        chk_emit.on_change = ajustar
        chk_desc.on_change = ajustar
        ajustar()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=T.SURFACE,
            title=T.display("Emitir notas em lote", size=18),
            content=ft.Container(width=480, content=ft.Column(
                tight=True, spacing=10, scroll=ft.ScrollMode.AUTO, controls=[
                    ft.Text(f"{len(selecionados)} recebimento(s), total {moeda(total)}.",
                            size=14, weight=ft.FontWeight.W_600, color=T.INK),
                    ft.Text("Cada nota sai no valor do recebimento, com competência na data em "
                            "que ele entrou, para o cliente vinculado. Rascunhos já existentes "
                            "são atualizados com o emitente e a descrição abaixo.",
                            size=12, color=T.MUTED),
                    ft.Divider(height=1, color=T.LINE),
                    d_emit, emit_info, d_desc,
                    chk_emit, chk_desc, erro,
                ])),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                              style=ft.ButtonStyle(color=T.MUTED)),
                btn_ok,
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def _executar_lote(selecionados: list, emit: dict, descricao: str):
        andamento = ft.Text("", size=13, color=T.INK)
        barra = ft.ProgressBar(value=0, color=T.PRIMARY, bgcolor=T.SURFACE_ALT)
        resultados = ft.ListView(spacing=4, height=260, width=540)
        btn_fechar = ft.TextButton("Fechar", disabled=True, style=ft.ButtonStyle(color=T.INK),
                                   on_click=lambda _: page.close(dlg))
        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=T.SURFACE,
            title=T.display(f"Emitindo notas · {_nome_emit(emit)}", size=18),
            content=ft.Column([andamento, barra, ft.Divider(height=1, color=T.LINE), resultados],
                              tight=True, spacing=10),
            actions=[btn_fechar],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

        ok = falhas = 0
        for pos, item in enumerate(selecionados, start=1):
            rotulo = (f'{item.get("RAZAO_SOCIAL") or item.get("NOME_PAGADOR") or "?"} · '
                      f'{moeda(item["VALOR"])}')
            andamento.value = f"{pos} de {len(selecionados)}: {rotulo}"
            barra.value = (pos - 1) / len(selecionados)
            page.update()
            try:
                nota = api.post(f'/nfse/recebimento/{item["ID_RECEBIMENTO"]}/preparar',
                                json={"ID_EMITENTE": emit["ID_EMITENTE"],
                                      "DESCRICAO_SERVICO": descricao})
                if nota["STATUS"] == 1:
                    ok += 1
                    res = (ft.Icons.CHECK_CIRCLE, T.OK,
                           f'{rotulo}: já tinha NFS-e autorizada nº {nota.get("NUMERO_NFSE") or "?"}')
                else:
                    r = api.post(f'/nfse/{nota["ID_NFSE"]}/emitir', timeout=HTTP_TIMEOUT_LONGO)
                    ok += 1
                    res = (ft.Icons.CHECK_CIRCLE, T.OK, f'{rotulo}: autorizada' +
                           (f' nº {r["NUMERO_NFSE"]}' if r.get("NUMERO_NFSE") else ""))
            except ApiError as ex:
                falhas += 1
                res = (ft.Icons.ERROR_OUTLINE, T.DANGER, f"{rotulo}: {ex.detail}")
            icone, cor, texto = res
            resultados.controls.append(ft.Row(
                [ft.Icon(icone, color=cor, size=18),
                 ft.Text(texto, size=12, color=T.INK, expand=True, selectable=True)],
                spacing=8, vertical_alignment=ft.CrossAxisAlignment.START,
            ))
            page.update()

        barra.value = 1
        andamento.value = f"Concluído: {ok} autorizada(s), {falhas} com erro."
        if falhas:
            andamento.value += " As com erro ficaram como rascunho/rejeitada: abra a nota para corrigir."
        btn_fechar.disabled = False
        page.update()
        carregar()

    # ---------------------------------------------------------------- linhas
    def _cabecalho():
        def h(t, **kw):
            return ft.Text(t, size=11, weight=ft.FontWeight.W_700, color=T.MUTED, **kw)

        return ft.Container(
            padding=ft.padding.symmetric(horizontal=14, vertical=8),
            bgcolor=T.SURFACE_ALT,
            content=ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                ft.Container(chk_todos, width=32),
                ft.Container(h("DATA"), width=120),
                ft.Container(h("PAGADOR"), expand=True),
                ft.Container(h("ORIGEM / TIPO"), width=110),
                ft.Container(h("VALOR", text_align=ft.TextAlign.RIGHT), width=120),
                ft.Container(h("SITUAÇÃO"), width=120),
                ft.Container(btn_lote, width=300, alignment=ft.alignment.center_right),
            ]),
        )

    def _linha(item):
        rotulo, cor = _PILL.get(item["SITUACAO"], ("?", T.MUTED))
        sub = doc_fmt(item["DOC_PAGADOR"]) or "sem CPF/CNPJ no extrato"
        if item["RAZAO_SOCIAL"] and item["RAZAO_SOCIAL"] != (item["NOME_PAGADOR"] or "").upper():
            sub += f'  ·  cliente: {item["RAZAO_SOCIAL"]}'

        acoes = []
        if not item["ID_CLIENTE"] and item["SITUACAO"] != "IGNORADO":
            acoes.append(ft.TextButton(
                "Salvar cliente", icon=ft.Icons.PERSON_ADD_ALT,
                style=ft.ButtonStyle(color=T.INK, icon_color=T.MUTED),
                on_click=lambda _, i=item: salvar_cliente(i),
            ))
        if item["SITUACAO"] == "PENDENTE":
            acoes.append(ft.TextButton(
                "Gerar nota de serviço", icon=ft.Icons.RECEIPT_LONG_OUTLINED,
                style=ft.ButtonStyle(color=T.PRIMARY, icon_color=T.PRIMARY),
                on_click=lambda _, i=item: gerar_nfse(i),
            ))
        elif item["ID_NFSE"]:
            acoes.append(ft.TextButton(
                "Abrir nota", icon=ft.Icons.OPEN_IN_NEW,
                style=ft.ButtonStyle(color=T.INK, icon_color=T.MUTED),
                on_click=lambda _, i=item: abrir_nfse(i),
            ))
        if item["SITUACAO"] in ("PENDENTE", "IGNORADO"):
            acoes.append(ft.IconButton(
                ft.Icons.VISIBILITY_OFF_OUTLINED if item["SITUACAO"] == "PENDENTE"
                else ft.Icons.UNDO,
                icon_color=T.MUTED, icon_size=18,
                tooltip="Ignorar" if item["SITUACAO"] == "PENDENTE" else "Voltar para a lista",
                on_click=lambda _, i=item: alternar_ignorar(i),
            ))

        no_lote = item["SITUACAO"] in _LOTE
        chk = ft.Checkbox(
            value=item["ID_RECEBIMENTO"] in marcados, active_color=T.PRIMARY,
            check_color=T.ON_PRIMARY, visible=no_lote, disabled=not item["ID_CLIENTE"],
            tooltip=None if item["ID_CLIENTE"] else "Salve o cliente para incluir na emissão em lote",
            on_change=lambda e, i=item: marcar(i, bool(e.control.value)),
        )

        return ft.Container(
            data=chk,
            padding=ft.padding.symmetric(horizontal=14, vertical=8),
            border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
            content=ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                ft.Container(chk, width=32),
                ft.Container(T.mono(item["DATA_RECEBIMENTO"], 12, T.MUTED), width=120),
                ft.Column(spacing=1, expand=True, controls=[
                    ft.Text(item["NOME_PAGADOR"] or item["DESCRICAO"] or "—", size=14,
                            weight=ft.FontWeight.W_600, color=T.INK, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(sub, size=12, color=T.MUTED, font_family=T.MONO, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS),
                ]),
                ft.Container(ft.Column(spacing=1, controls=[
                    ft.Text(_NOME_ORIGEM.get(item.get("ORIGEM"), item.get("ORIGEM") or "—"),
                            size=12, color=T.INFO if item.get("ORIGEM") in ("INFINITEPAY", "PICPAY")
                            else T.INK),
                    ft.Text(item["TIPO_TRANSACAO"] or "—", size=11, color=T.MUTED),
                ]), width=110),
                ft.Container(
                    ft.Text(moeda(item["VALOR"]), font_family=T.MONO, size=14, color=T.INK,
                            text_align=ft.TextAlign.RIGHT),
                    width=120, alignment=ft.alignment.center_right,
                ),
                ft.Container(T.pill(rotulo, cor), width=120),
                ft.Container(ft.Row(acoes, spacing=0, alignment=ft.MainAxisAlignment.END,
                                    wrap=True), width=300),
            ]),
        )

    def carregar():
        p = periodo()
        if not p:
            return
        try:
            r = api.get("/recebimentos", params={"inicio": p[0], "fim": p[1],
                                                 "situacao": "" if f_sit.value == "todos" else (f_sit.value or ""),
                                                 "origem": "" if f_origem.value == "todas" else (f_origem.value or "")})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        resumo_qtd.value = str(r["quantidade"])
        resumo_total.value = moeda(r["total"])
        itens_lista[:] = r["itens"]
        # Mantém só as marcações que continuam na lista e elegíveis
        validos = {i["ID_RECEBIMENTO"]: i for i in itens_lista if _elegivel(i)}
        for k in list(marcados):
            if k in validos:
                marcados[k] = validos[k]
            else:
                del marcados[k]
        lista.controls = [_linha(i) for i in r["itens"]] or [
            ft.Container(
                padding=30,
                content=ft.Text(
                    "Nenhum recebimento neste período. Use \"Baixar do Cora\" para trazer as "
                    "entradas; pagamentos de cobranças InfinitePay e PicPay entram sozinhos.",
                    color=T.MUTED, size=13,
                ),
            )
        ]
        selecao_mudou()

    # ---------------------------------------------------------- conexão Cora
    cora_icone = ft.Icon(ft.Icons.LINK, color=T.MUTED, size=20)
    cora_texto = ft.Text("Verificando conexão com o Cora…", size=13, color=T.MUTED)
    btn_conectar = primary_button("Conectar Cora", lambda _: conectar_cora(), icon=ft.Icons.LOGIN)
    btn_conectar.visible = False
    btn_desconectar = ft.TextButton("Desconectar", style=ft.ButtonStyle(color=T.MUTED),
                                    on_click=lambda _: desconectar_cora(), visible=False)

    def status_cora():
        try:
            st = api.get("/cora/status")
        except ApiError as ex:
            cora_icone.name, cora_icone.color = ft.Icons.LINK_OFF, T.DANGER
            cora_texto.value = ex.detail
            page.update()
            return
        amb = " · AMBIENTE DE TESTES (stage)" if st["ambiente"] == "stage" else ""
        if not st["configurado"]:
            cora_icone.name, cora_icone.color = ft.Icons.LINK_OFF, T.MUTED
            cora_texto.value = "Integração Cora não configurada no servidor."
        elif st["autorizado"]:
            cora_icone.name, cora_icone.color = ft.Icons.LINK, T.OK
            cora_texto.value = "Cora conectado" + (
                f' · renovado em {st["renovado_em"]}' if st.get("renovado_em") else "") + amb
        else:
            cora_icone.name, cora_icone.color = ft.Icons.LINK_OFF, T.ACCENT
            cora_texto.value = "Cora não conectado: autorize o acesso ao extrato." + amb
        btn_conectar.visible = st["configurado"] and st["precisa_consentimento"] and not st["autorizado"]
        btn_desconectar.visible = st["precisa_consentimento"] and st["autorizado"]
        btn_sync.disabled = not st["autorizado"]
        page.update()

    def conectar_cora():
        try:
            url = api.get("/cora/autorizar")["url"]
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        page.launch_url(url)
        toast(page, "Conclua o login no Cora na nova aba e depois clique em \"Verificar\".")

    def desconectar_cora():
        def faz():
            try:
                api.post("/cora/desconectar")
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            status_cora()

        confirmar(page, "Desconectar o Cora? Será preciso autorizar de novo para baixar o extrato.",
                  faz, confirmar_label="Desconectar")

    barra_cora = T.card(
        ft.Row(spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
            cora_icone, ft.Container(cora_texto, expand=True),
            btn_conectar,
            ft.TextButton("Verificar", icon=ft.Icons.REFRESH, style=ft.ButtonStyle(color=T.INK),
                          on_click=lambda _: status_cora()),
            btn_desconectar,
        ]),
        padding=10,
    )

    f_ini.on_submit = lambda _: carregar()
    f_fim.on_submit = lambda _: carregar()
    btn_sync = primary_button("Baixar do Cora", lambda _: sincronizar(), icon=ft.Icons.DOWNLOAD)

    def bloco(rotulo, valor):
        return ft.Column(spacing=0, controls=[T.section_label(rotulo), valor])

    # Filtros quebram linha à esquerda; os totais ficam fixos à direita.
    # (Row com wrap=True não aceita filho com expand: o Flutter desenha uma
    # caixa cinza por cima da tela.)
    filtros = T.card(
        ft.Row(
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(
                    wrap=True,
                    expand=True,
                    spacing=12,
                    run_spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        f_ini, f_fim, f_sit, f_origem,
                        ghost_button("Filtrar", lambda _: carregar(), icon=ft.Icons.FILTER_ALT_OUTLINED),
                        ft.Container(width=1, height=36, bgcolor=T.LINE),
                        btn_sync, f_criar, f_financeiro, progresso,
                    ],
                ),
                bloco("Recebimentos", resumo_qtd),
                ft.Container(width=12),
                bloco("Total", resumo_total),
            ],
        )
    )

    tabela = ft.Container(
        expand=True,
        bgcolor=T.SURFACE,
        border=ft.border.all(1, T.LINE),
        border_radius=T.RADIUS,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=ft.Column(spacing=0, expand=True, controls=[_cabecalho(), lista]),
    )

    carregar()
    status_cora()
    return ft.Column(expand=True, spacing=12, controls=[barra_cora, filtros, tabela])
