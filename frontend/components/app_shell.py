"""Casca da aplicação: menu lateral colapsável ("hambúrguer") + barra superior
com a troca de tema (claro/escuro) e o menu do usuário.
Mesmo desenho do Zion Adm, com menu enxuto.
"""

from typing import Callable

import flet as ft

import theme as T

# Menu agrupado. Cada grupo: (título, [(chave, rótulo, ícone, rota), ...]).
_GRUPOS = [
    ("Visão geral", [
        ("painel", "Painel financeiro", ft.Icons.DASHBOARD_OUTLINED, "/painel"),
    ]),
    ("Faturamento", [
        ("recebimentos", "Recebimentos", ft.Icons.ACCOUNT_BALANCE_OUTLINED, "/recebimentos"),
        ("notas", "Notas de serviço", ft.Icons.RECEIPT_LONG_OUTLINED, "/notas"),
        ("exportar-xml", "Exportar XMLs", ft.Icons.FOLDER_ZIP_OUTLINED, "/exportar-xml"),
    ]),
    ("Financeiro", [
        ("contas", "Contas a receber e pagar", ft.Icons.SWAP_VERT, "/contas"),
    ]),
    ("Relatórios", [
        ("dre", "DRE", ft.Icons.QUERY_STATS, "/dre"),
        ("relatorio-contas", "Contas por período", ft.Icons.TABLE_ROWS_OUTLINED, "/relatorio-contas"),
    ]),
    ("Cadastros", [
        ("clientes", "Clientes", ft.Icons.PEOPLE_OUTLINE, "/clientes"),
        ("grupos", "Grupos de contas", ft.Icons.ACCOUNT_TREE_OUTLINED, "/grupos"),
        ("emitente", "Emitentes", ft.Icons.BUSINESS_OUTLINED, "/emitente"),
        ("usuarios", "Usuários", ft.Icons.MANAGE_ACCOUNTS_OUTLINED, "/usuarios"),
    ]),
    ("Configurações", [
        ("integracoes", "Integrações", ft.Icons.HUB_OUTLINED, "/integracoes"),
        ("api", "API aberta", ft.Icons.API, "/api"),
    ]),
]

_ITENS = [item for _, itens in _GRUPOS for item in itens]
ROTAS = {rota for _, _, _, rota in _ITENS}

_LARGA = 236
_ESTREITA = 68


class _Rail(ft.Container):
    def __init__(self, ativo: str, ir_para: Callable[[str], None], alternar: Callable):
        super().__init__(
            bgcolor=T.SURFACE,
            border=ft.border.only(right=ft.BorderSide(1, T.LINE)),
            padding=ft.padding.symmetric(vertical=8, horizontal=6),
        )
        self.ativo = ativo
        self.ir_para = ir_para
        self.alternar = alternar
        self.expandido = True
        self._montar()

    def _item(self, chave, rotulo, icone, rota):
        selecionado = chave == self.ativo
        conteudo = [ft.Icon(icone, color=T.PRIMARY if selecionado else T.MUTED, size=22)]
        if self.expandido:
            conteudo.append(
                ft.Text(
                    rotulo,
                    size=14,
                    weight=ft.FontWeight.W_700 if selecionado else ft.FontWeight.W_500,
                    color=T.INK if selecionado else T.MUTED,
                )
            )
        return ft.Container(
            on_click=lambda _: self.ir_para(rota),
            border_radius=8,
            bgcolor=T.PRIMARY_CONTAINER if selecionado else None,
            border=ft.border.only(left=ft.BorderSide(3, T.PRIMARY if selecionado else "#00000000")),
            padding=ft.padding.symmetric(horizontal=10, vertical=9),
            content=ft.Row(conteudo, spacing=10),
            tooltip=None if self.expandido else rotulo,
        )

    def _montar(self):
        self.width = _LARGA if self.expandido else _ESTREITA

        cabecalho = ft.Row(
            spacing=8,
            controls=[
                ft.IconButton(icon=ft.Icons.MENU, icon_color=T.INK, tooltip="Menu",
                              on_click=lambda _: self.alternar()),
            ]
            + (
                [
                    ft.Image(src="/logo.png", width=24, height=24),
                    T.display("Zion NFS-e", size=17),
                ]
                if self.expandido
                else []
            ),
        )

        itens = ft.Column(expand=True, spacing=2, scroll=ft.ScrollMode.AUTO)
        for titulo, grupo in _GRUPOS:
            if self.expandido:
                itens.controls.append(
                    ft.Container(
                        padding=ft.padding.only(left=12, top=14, bottom=4),
                        content=T.section_label(titulo),
                    )
                )
            else:
                itens.controls.append(
                    ft.Container(height=1, bgcolor=T.LINE,
                                 margin=ft.margin.symmetric(vertical=8, horizontal=10))
                )
            itens.controls += [self._item(*i) for i in grupo]

        self.content = ft.Column(expand=True, controls=[cabecalho, itens])

    def alternar_estado(self):
        self.expandido = not self.expandido
        self._montar()
        self.update()


def build_shell(page: ft.Page, state, ativo: str, ir_para: Callable[[str], None],
                conteudo: ft.Control, api=None) -> ft.View:
    holder = {}
    rail = _Rail(ativo, ir_para, lambda: holder["rail"].alternar_estado())
    holder["rail"] = rail

    titulo = next((r for c, r, *_ in _ITENS if c == ativo), "Zion NFS-e")

    def sair(_):
        state.sair()
        ir_para("/login")

    def trocar_senha(_):
        from views.usuario_view import abrir_troca_senha

        abrir_troca_senha(page, api)

    def _icone_tema():
        # Mostra o tema para o qual o clique leva.
        claro = T.tema_atual(page) == T.CLARO
        btn_tema.icon = ft.Icons.DARK_MODE_OUTLINED if claro else ft.Icons.LIGHT_MODE_OUTLINED
        btn_tema.tooltip = "Usar tema escuro" if claro else "Usar tema claro"

    def trocar_tema(_):
        T.alternar(page)
        _icone_tema()
        btn_tema.update()

    btn_tema = ft.IconButton(icon_color=T.MUTED, on_click=trocar_tema)
    _icone_tema()

    barra = ft.Container(
        padding=ft.padding.symmetric(horizontal=16, vertical=9),
        bgcolor=T.SURFACE,
        border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                T.display(titulo, size=18),
                ft.Row(spacing=4, controls=[btn_tema, ft.PopupMenuButton(
                    bgcolor=T.SURFACE_ALT,
                    content=ft.Row(
                        spacing=8,
                        controls=[
                            ft.CircleAvatar(
                                content=ft.Text((state.nome[:1] or "?").upper(), color=T.ON_PRIMARY),
                                bgcolor=T.PRIMARY,
                                radius=14,
                            ),
                            ft.Text(state.nome or "Usuário", size=13, color=T.INK),
                            ft.Icon(ft.Icons.ARROW_DROP_DOWN, color=T.MUTED),
                        ],
                    ),
                    items=[
                        ft.PopupMenuItem(text="Trocar minha senha", icon=ft.Icons.LOCK_RESET,
                                         on_click=trocar_senha),
                        ft.PopupMenuItem(),
                        ft.PopupMenuItem(text="Sair", icon=ft.Icons.LOGOUT, on_click=sair),
                    ],
                )]),
            ],
        ),
    )

    corpo = ft.Container(expand=True, bgcolor=T.BG, padding=14, content=conteudo)

    return ft.View(
        route=f"/{ativo}",
        padding=0,
        bgcolor=T.BG,
        controls=[
            ft.Row(
                expand=True,
                spacing=0,
                controls=[rail, ft.Column(expand=True, spacing=0, controls=[barra, corpo])],
            )
        ],
    )
