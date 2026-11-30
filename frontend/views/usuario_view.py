"""Cadastro de usuários do sistema + diálogo "Trocar minha senha".

Não há exclusão: quem sai é inativado (perde o acesso na hora). Na edição,
a senha só muda se o campo for preenchido.
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import ListPanel, ghost_button, linha, primary_button, text_field, toast


def build_usuarios(page: ft.Page, state, api) -> ft.Control:
    atual = {"id": 0}

    u_nome = text_field("Nome *", expand=2, max_length=100)
    u_login = text_field("Login *", expand=1, max_length=50, hint="ex.: maria")
    u_senha = text_field("Senha *", expand=1, password=True, max_length=128)
    u_confirma = text_field("Confirmar senha", expand=1, password=True, max_length=128)
    u_ativo = ft.Switch(label="Ativo", value=True, active_color=T.PRIMARY,
                        label_style=ft.TextStyle(color=T.INK))
    dica_senha = ft.Text("Mínimo de 6 caracteres.", size=12, color=T.MUTED)

    def novo():
        atual["id"] = 0
        for c in (u_nome, u_login, u_senha, u_confirma):
            c.value = ""
        u_ativo.value = True
        u_ativo.disabled = False
        u_senha.label = "Senha *"
        dica_senha.value = "Mínimo de 6 caracteres."
        titulo.value = "Novo usuário"
        painel.set_selecionado(None)
        page.update()
        u_nome.focus()

    def selecionar(id_usuario):
        try:
            u = api.get(f"/usuarios/{id_usuario}")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual["id"] = u["ID_USUARIO"]
        u_nome.value = u["NOME_USUARIO"]
        u_login.value = u["LOGIN"]
        u_senha.value = u_confirma.value = ""
        u_ativo.value = bool(u["ATIVO"])
        # Ninguém inativa a si mesmo (o back-end também barra).
        u_ativo.disabled = u["ID_USUARIO"] == state.usuario.get("ID_USUARIO")
        u_senha.label = "Nova senha"
        dica_senha.value = "Deixe a senha em branco para manter a atual."
        titulo.value = f'{u["NOME_USUARIO"] or u["LOGIN"]}  ·  #{u["ID_USUARIO"]}'
        page.update()

    def salvar():
        senha = u_senha.value or ""
        if senha != (u_confirma.value or ""):
            toast(page, "A confirmação não confere com a senha.", erro=True)
            return
        if not atual["id"] and not senha:
            toast(page, "Informe a senha do novo usuário.", erro=True)
            return
        corpo = {
            "ID_USUARIO": atual["id"],
            "NOME_USUARIO": (u_nome.value or "").strip(),
            "LOGIN": (u_login.value or "").strip().lower(),
            "ATIVO": 1 if u_ativo.value else 0,
            "SENHA": senha or None,
        }
        try:
            resp = api.post("/usuarios", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual["id"] = resp["ID_USUARIO"]
        toast(page, "Usuário salvo.")
        carregar_lista(painel.busca.value or "")
        painel.set_selecionado(atual["id"])
        selecionar(atual["id"])

    def carregar_lista(texto=""):
        try:
            resp = api.get("/usuarios", params={"texto": texto} if texto else None)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        painel.carregar(
            resp["itens"],
            get_id=lambda x: x["ID_USUARIO"],
            get_titulo=lambda x: x["NOME_USUARIO"] or x["LOGIN"],
            get_sub=lambda x: x["LOGIN"],
            get_direita=lambda x: None if x["ATIVO"] else T.pill("INATIVO", T.MUTED),
        )
        painel.set_paginacao(1, 1)

    painel = ListPanel(
        titulo="Usuários",
        on_select=selecionar,
        on_novo=novo,
        on_buscar=carregar_lista,
        width=340,
    )

    titulo = ft.Text("Novo usuário", size=16, weight=ft.FontWeight.W_700, color=T.INK, no_wrap=True)

    editor = T.card(
        ft.Column(
            expand=True,
            spacing=14,
            controls=[
                ft.Row([titulo], scroll=ft.ScrollMode.AUTO),
                ft.Divider(height=1, color=T.LINE),
                ft.Column(
                    expand=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=14,
                    controls=[
                        T.section_label("Identificação"),
                        linha([u_nome, u_login]),
                        u_ativo,
                        ft.Container(height=4),
                        T.section_label("Senha"),
                        linha([u_senha, u_confirma]),
                        dica_senha,
                    ],
                ),
                ft.Divider(height=1, color=T.LINE),
                ft.Row(
                    spacing=8,
                    controls=[
                        primary_button("Salvar", lambda _: salvar(), icon=ft.Icons.SAVE_OUTLINED),
                        ghost_button("Novo", lambda _: novo(), icon=ft.Icons.ADD),
                    ],
                ),
            ],
        ),
        expand=True,
    )

    carregar_lista()

    return ft.Row(
        expand=True,
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[painel, ft.Column([editor], expand=True)],
    )


def abrir_troca_senha(page: ft.Page, api) -> None:
    """Diálogo para o usuário logado trocar a própria senha."""
    atual = text_field("Senha atual", password=True, max_length=128)
    nova = text_field("Nova senha", password=True, max_length=128, hint="mínimo de 6 caracteres")
    confirma = text_field("Confirmar nova senha", password=True, max_length=128)

    def fechar(_=None):
        page.close(dlg)

    def salvar(_=None):
        if (nova.value or "") != (confirma.value or ""):
            toast(page, "A confirmação não confere com a nova senha.", erro=True)
            return
        try:
            api.post("/usuarios/minha-senha",
                     json={"SENHA_ATUAL": atual.value or "", "NOVA_SENHA": nova.value or ""})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        page.close(dlg)
        toast(page, "Senha alterada.")

    confirma.on_submit = salvar
    dlg = ft.AlertDialog(
        modal=True,
        bgcolor=T.SURFACE,
        title=T.display("Trocar minha senha", size=18),
        content=ft.Container(width=360, content=ft.Column([atual, nova, confirma], spacing=12, tight=True)),
        actions=[
            ft.TextButton("Cancelar", on_click=fechar, style=ft.ButtonStyle(color=T.MUTED)),
            primary_button("Salvar", salvar, icon=ft.Icons.LOCK_RESET),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.open(dlg)
