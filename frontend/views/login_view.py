"""Tela de login — autentica contra tb_usuario via /auth/login."""

import flet as ft

import theme as T
from api import ApiError
from components.ui import primary_button, text_field

_USUARIO_KEY = "zion_nfse.ultimo_usuario"


def build_login(page: ft.Page, state, api, ir_para) -> ft.View:
    try:
        ultimo_usuario = page.client_storage.get(_USUARIO_KEY) or ""
    except Exception:
        ultimo_usuario = ""

    usuario = text_field("Usuário", value=ultimo_usuario, width=320)
    senha = text_field("Senha", width=320, password=True)
    if ultimo_usuario:
        senha.autofocus = True
    else:
        usuario.autofocus = True
    erro = ft.Text("", color=T.DANGER, size=12, visible=False)
    botao = primary_button("Entrar", lambda _: entrar())

    def entrar():
        if botao.disabled:
            return
        erro.visible = False
        if not (usuario.value or "").strip() or not senha.value:
            erro.value = "Informe usuário e senha."
            erro.visible = True
            page.update()
            return

        botao.disabled = True
        page.update()
        try:
            api.login(usuario.value.strip(), senha.value)
        except ApiError as ex:
            erro.value = ex.detail
            erro.visible = True
            botao.disabled = False
            page.update()
            return

        try:
            page.client_storage.set(_USUARIO_KEY, usuario.value.strip())
        except Exception:
            pass
        ir_para("/painel")

    senha.on_submit = lambda _: entrar()

    cartao = T.card(
        ft.Column(
            spacing=18,
            controls=[
                ft.Row(
                    spacing=10,
                    controls=[
                        ft.Image(src="/logo.png", width=40, height=40),
                        T.display("Zion NFS-e", size=26),
                    ],
                ),
                ft.Text(
                    "Concilie os recebimentos do Cora e emita NFS-e pelo padrão nacional.",
                    size=13,
                    color=T.MUTED,
                ),
                usuario,
                senha,
                erro,
                ft.Container(height=2),
                botao,
            ],
        ),
        padding=32,
    )
    cartao.width = 400

    return ft.View(
        route="/login",
        bgcolor=T.BG,
        vertical_alignment=ft.MainAxisAlignment.CENTER,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[cartao],
    )
