"""Cadastro do plano de contas: grupos de contas e seus subgrupos.

Grupo: nome + tipo (Crédito, Débito ou os dois) — obrigatório em cada conta.
Subgrupo: segundo nível, opcional, pertence a um grupo.
Usado em alguma conta, não é excluído: inative.
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import (
    ListPanel, confirmar, danger_button, dropdown, ghost_button, primary_button, text_field, toast,
)

_TIPOS = [("R", "Crédito"), ("P", "Débito"), ("A", "Crédito e débito")]
_COR_TIPO = {"R": T.OK, "P": T.DANGER, "A": T.INFO}


def build_grupos(page: ft.Page, state, api) -> ft.Control:
    atual = {"id": 0}
    grupos: dict = {}

    g_nome = text_field("Nome do grupo *", expand=2, uppercase=True, max_length=60)
    g_tipo = dropdown("Vale para *", _TIPOS, value="A", width=220)
    g_ativo = ft.Switch(label="Ativo (aparece nos lançamentos)", value=True,
                        active_color=T.PRIMARY, label_style=ft.TextStyle(color=T.INK))
    titulo = ft.Text("Novo grupo de contas", size=16, weight=ft.FontWeight.W_700, color=T.INK,
                     no_wrap=True)

    s_novo = text_field("Novo subgrupo", expand=True, uppercase=True, max_length=60)
    lista_subs = ft.Column(spacing=6)
    secao_subs = ft.Column(spacing=10, visible=False)
    aviso_subs = ft.Text("Salve o grupo para cadastrar subgrupos.", size=12, color=T.MUTED)

    # ------------------------------------------------------------ subgrupos
    def _linha_sub(s):
        nome = text_field("", value=s["NOME"], expand=True, uppercase=True, max_length=60)
        ativo = ft.Switch(value=bool(s["ATIVO"]), active_color=T.PRIMARY,
                          tooltip="Ativo (aparece nos lançamentos)")

        def salvar_sub(_):
            _enviar_sub({"ID_SUBGRUPO": s["ID_SUBGRUPO"], "ID_GRUPO": atual["id"],
                         "NOME": nome.value or "", "ATIVO": 1 if ativo.value else 0},
                        "Subgrupo salvo.")

        def excluir_sub(_):
            def faz():
                try:
                    g = api.delete(f'/grupos-conta/subgrupos/{s["ID_SUBGRUPO"]}')
                except ApiError as ex:
                    toast(page, ex.detail, erro=True)
                    return
                toast(page, "Subgrupo excluído.")
                _aplicar_grupo(g)

            confirmar(page, f'Excluir o subgrupo {s["NOME"]}?', faz)

        nome.on_submit = salvar_sub
        ativo.on_change = salvar_sub
        return ft.Container(
            padding=ft.padding.only(left=10, right=4, top=4, bottom=4),
            border=ft.border.all(1, T.LINE),
            border_radius=8,
            content=ft.Row(spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                ft.Icon(ft.Icons.SUBDIRECTORY_ARROW_RIGHT, size=18, color=T.MUTED),
                nome,
                ativo,
                ft.IconButton(ft.Icons.SAVE_OUTLINED, icon_color=T.PRIMARY, tooltip="Salvar nome",
                              on_click=salvar_sub),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=T.DANGER, tooltip="Excluir",
                              on_click=excluir_sub),
            ]),
        )

    def _enviar_sub(corpo, msg):
        try:
            g = api.post("/grupos-conta/subgrupos", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return False
        toast(page, msg)
        _aplicar_grupo(g)
        return True

    def adicionar_sub(_=None):
        if not (s_novo.value or "").strip():
            toast(page, "Digite o nome do subgrupo.", erro=True)
            return
        if _enviar_sub({"ID_SUBGRUPO": 0, "ID_GRUPO": atual["id"], "NOME": s_novo.value, "ATIVO": 1},
                       "Subgrupo adicionado."):
            s_novo.value = ""
            s_novo.focus()
            page.update()

    s_novo.on_submit = adicionar_sub

    # ------------------------------------------------------------- grupo
    def _aplicar_grupo(g):
        grupos[g["ID_GRUPO"]] = g
        atual["id"] = g["ID_GRUPO"]
        g_nome.value = g["NOME"]
        g_tipo.value = g["TIPO"]
        g_ativo.value = bool(g["ATIVO"])
        titulo.value = g["NOME"]
        lista_subs.controls = [_linha_sub(s) for s in g["SUBGRUPOS"]] or [
            ft.Text("Nenhum subgrupo. Eles são opcionais.", size=12, color=T.MUTED)]
        secao_subs.visible = True
        aviso_subs.visible = False
        btn_excluir.visible = True
        carregar_lista(manter_sel=g["ID_GRUPO"])
        page.update()

    def novo():
        atual["id"] = 0
        g_nome.value = ""
        g_tipo.value = "A"
        g_ativo.value = True
        titulo.value = "Novo grupo de contas"
        secao_subs.visible = False
        aviso_subs.visible = True
        btn_excluir.visible = False
        painel.set_selecionado(None)
        page.update()
        if g_nome.page:
            g_nome.focus()

    def selecionar(id_grupo):
        g = grupos.get(id_grupo)
        if g:
            _aplicar_grupo(g)

    def salvar():
        try:
            g = api.post("/grupos-conta", json={"ID_GRUPO": atual["id"], "NOME": g_nome.value or "",
                                                 "TIPO": g_tipo.value or "A",
                                                 "ATIVO": 1 if g_ativo.value else 0})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        toast(page, "Grupo salvo.")
        _aplicar_grupo(g)

    def excluir():
        def faz():
            try:
                api.delete(f'/grupos-conta/{atual["id"]}')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Grupo excluído.")
            grupos.pop(atual["id"], None)
            novo()
            carregar_lista()

        confirmar(page, "Excluir este grupo e os subgrupos dele? Só é possível se nenhuma conta "
                        "usar o grupo.", faz)

    # ------------------------------------------------------------- lista
    def carregar_lista(_=None, manter_sel=None):
        try:
            itens = api.get("/grupos-conta")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        grupos.clear()
        grupos.update({g["ID_GRUPO"]: g for g in itens})
        texto = (painel.busca.value or "").strip().upper()
        if texto:
            itens = [g for g in itens if texto in g["NOME"]
                     or any(texto in s["NOME"] for s in g["SUBGRUPOS"])]

        def direita(g):
            if not g["ATIVO"]:
                return T.pill("INATIVO", T.MUTED)
            return T.pill({"R": "CRÉDITO", "P": "DÉBITO", "A": "AMBOS"}[g["TIPO"]], _COR_TIPO[g["TIPO"]])

        painel.carregar(
            itens,
            get_id=lambda g: g["ID_GRUPO"],
            get_titulo=lambda g: g["NOME"],
            get_sub=lambda g: (f'{len(g["SUBGRUPOS"])} subgrupo(s)' if g["SUBGRUPOS"]
                               else "sem subgrupos"),
            get_direita=direita,
        )
        if manter_sel:
            painel.set_selecionado(manter_sel)

    painel = ListPanel(
        titulo="Grupos de contas",
        on_select=selecionar,
        on_novo=novo,
        on_buscar=lambda _t: carregar_lista(manter_sel=atual["id"] or None),
        width=340,
        vazio="Nenhum grupo. Toque em + para cadastrar o primeiro.",
    )

    btn_excluir = danger_button("Excluir", lambda _: excluir(), icon=ft.Icons.DELETE_OUTLINE)
    btn_excluir.visible = False
    secao_subs.controls = [
        ft.Row([s_novo, ghost_button("Adicionar", adicionar_sub, icon=ft.Icons.ADD)], spacing=8,
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
        lista_subs,
    ]

    editor = T.card(
        ft.Column(
            expand=True,
            spacing=14,
            controls=[
                ft.Row([titulo]),
                ft.Divider(height=1, color=T.LINE),
                ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=14, controls=[
                    T.section_label("Grupo"),
                    ft.Row([g_nome, g_tipo], spacing=12),
                    g_ativo,
                    ft.Row(spacing=8, controls=[
                        primary_button("Salvar grupo", lambda _: salvar(), icon=ft.Icons.SAVE_OUTLINED),
                        ghost_button("Novo", lambda _: novo(), icon=ft.Icons.ADD),
                        btn_excluir,
                    ]),
                    ft.Divider(height=1, color=T.LINE),
                    T.section_label("Subgrupos (opcional)"),
                    aviso_subs,
                    secao_subs,
                ]),
            ],
        ),
        expand=True,
    )

    carregar_lista()
    primeiro = next(iter(grupos.values()), None)
    if primeiro:
        _aplicar_grupo(primeiro)
    else:
        novo()

    return ft.Row(
        expand=True,
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[painel, ft.Column([editor], expand=True)],
    )
