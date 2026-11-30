"""API aberta: credenciais das integrações externas (OAuth2 client credentials).

Cada integração (ERP, loja, planilha…) recebe um client_id + client_secret
com as permissões marcadas aqui. O secret aparece uma única vez (ao criar ou
gerar um novo). Desativar a credencial corta o acesso na hora.
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import ListPanel, confirmar, danger_button, ghost_button, primary_button, text_field, toast

# (rótulo, escopo de leitura, escopo de escrita, rótulo da escrita)
_RECURSOS = [
    ("Clientes", "clientes:ler", "clientes:escrever", "Criar / alterar / excluir"),
    ("Emitentes", "emitentes:ler", "emitentes:escrever", "Criar / alterar / certificado"),
    ("Grupos de contas", "grupos:ler", "grupos:escrever", "Criar / alterar / excluir"),
    ("Contas a receber e pagar", "contas:ler", "contas:escrever", "Criar / alterar / baixar / excluir"),
    ("NFS-e", "nfse:ler", "nfse:emitir", "Emitir / cancelar"),
]


def _copiar(page, texto, rotulo):
    page.set_clipboard(texto)
    toast(page, f"{rotulo} copiado.")


def _campo_copia(page, rotulo: str, valor: str, destaque: bool = False) -> ft.Control:
    return ft.Column(spacing=4, controls=[
        T.section_label(rotulo),
        ft.Container(
            bgcolor=T.SURFACE_ALT, border_radius=8, border=ft.border.all(1, T.PRIMARY if destaque else T.LINE),
            padding=ft.padding.only(left=12, right=4, top=4, bottom=4),
            content=ft.Row([
                ft.Text(valor, font_family=T.MONO, size=13, color=T.INK, selectable=True, expand=True),
                ft.IconButton(ft.Icons.CONTENT_COPY, icon_size=18, icon_color=T.MUTED, tooltip="Copiar",
                              on_click=lambda _: _copiar(page, valor, rotulo)),
            ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ),
    ])


def build_api(page: ft.Page, state, api) -> ft.Control:
    atual = {"id": 0, "dados": None, "lista": [], "url_base": "", "url_docs": ""}

    c_nome = text_field("Nome da integração *", expand=True, max_length=100, hint="ex.: ERP da loja, Loja virtual")
    c_ativo = ft.Switch(label="Ativa", value=True, active_color=T.PRIMARY, label_style=ft.TextStyle(color=T.INK))
    c_ips = text_field("IPs permitidos (opcional)", expand=True,
                       hint="vazio = qualquer IP · ex.: 200.150.10.5, 177.20.0.0/24")
    chks: dict = {}

    def chk(escopo: str, rotulo: str) -> ft.Checkbox:
        c = ft.Checkbox(label=rotulo, value=False, active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                        label_style=ft.TextStyle(color=T.INK, size=13))
        chks[escopo] = c
        return c

    def ao_marcar_escrita(e, ler):
        if e.control.value:          # quem altera precisa consultar
            chks[ler].value = True
            page.update()

    linhas_perm = []
    for rotulo, ler, escrever, txt_escrita in _RECURSOS:
        c_ler = chk(ler, "Consultar")
        c_esc = chk(escrever, txt_escrita)
        c_esc.on_change = lambda e, l=ler: ao_marcar_escrita(e, l)
        linhas_perm.append(ft.Container(
            padding=ft.padding.symmetric(horizontal=10, vertical=4), border_radius=8, bgcolor=T.SURFACE_ALT,
            content=ft.Row([
                ft.Text(rotulo, size=13, weight=ft.FontWeight.W_600, color=T.INK, width=190),
                ft.Container(c_ler, width=130),
                ft.Container(c_esc, expand=True),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ))

    def marcar(escopos: set):
        for k, c in chks.items():
            c.value = k in escopos
        page.update()

    # ---- bloco de identificação (credencial existente)
    info = ft.Column(spacing=10, visible=False)
    log_lista = ft.Column(spacing=2)
    bloco_log = ft.Column(spacing=8, visible=False, controls=[
        ft.Divider(height=1, color=T.LINE),
        ft.Row([T.section_label("Últimos acessos"),
                ft.IconButton(ft.Icons.REFRESH, icon_size=18, icon_color=T.MUTED, tooltip="Atualizar",
                              on_click=lambda _: carregar_log())],
               alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        log_lista,
    ])

    def preencher_info(d: dict):
        uso = (f'{d["ULTIMO_USO_EM"]} · IP {d["ULTIMO_IP"] or "—"}' if d["ULTIMO_USO_EM"] else "Ainda não usada")
        info.controls = [
            ft.Row([
                ft.Container(_campo_copia(page, "client_id", d["CLIENT_ID"]), expand=True),
                ft.Container(ft.Column(spacing=4, controls=[
                    T.section_label("client_secret"),
                    ft.Container(bgcolor=T.SURFACE_ALT, border_radius=8, border=ft.border.all(1, T.LINE),
                                 padding=ft.padding.symmetric(horizontal=12, vertical=13),
                                 content=ft.Text(d["SECRET_MASCARADO"], font_family=T.MONO, size=13,
                                                 color=T.MUTED, tooltip="O secret só aparece ao criar ou gerar um novo.")),
                ]), width=220),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.END),
            ft.Row(wrap=True, spacing=24, run_spacing=6, controls=[
                ft.Column([T.section_label("Último uso"), ft.Text(uso, size=13, color=T.INK)], spacing=2),
                ft.Column([T.section_label("Requisições (30 dias)"),
                           ft.Text(f'{d["REQUISICOES_30D"]}'
                                   + (f' · {d["ERROS_30D"]} com erro' if d["ERROS_30D"] else ""),
                                   size=13, color=T.INK)], spacing=2),
                ft.Column([T.section_label("Criada em"), ft.Text(d["CRIADO_EM"] or "—", size=13, color=T.INK)],
                          spacing=2),
            ]),
        ]
        info.visible = True

    def carregar_log():
        if not atual["id"]:
            return
        try:
            itens = api.get("/api-clientes/log", params={"id_api_cliente": atual["id"], "limite": 15})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        if not itens:
            log_lista.controls = [ft.Text("Nenhum acesso registrado.", size=12, color=T.MUTED)]
        else:
            log_lista.controls = [ft.Row([
                ft.Text(i["DATA_HORA"], size=12, color=T.MUTED, font_family=T.MONO, width=150),
                ft.Text(i["METODO"], size=12, color=T.INK, font_family=T.MONO, width=56),
                ft.Text(i["ROTA"], size=12, color=T.INK, font_family=T.MONO, expand=True, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS, tooltip=i["ROTA"]),
                ft.Text(str(i["STATUS_HTTP"]), size=12, font_family=T.MONO, width=40,
                        color=T.OK if i["STATUS_HTTP"] < 400 else T.DANGER, weight=ft.FontWeight.W_600),
                ft.Text(f'{i["DURACAO_MS"]} ms', size=11, color=T.MUTED, width=64, text_align=ft.TextAlign.RIGHT),
            ], spacing=8) for i in itens]
        bloco_log.visible = True
        page.update()

    # ---- diálogo do secret (única exibição)
    def mostrar_secret(d: dict, novo: bool):
        def fechar(_=None):
            page.close(dlg)

        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            title=T.display("Credencial criada" if novo else "Novo secret gerado", size=18),
            content=ft.Container(width=560, content=ft.Column(tight=True, spacing=14, controls=[
                ft.Container(
                    bgcolor=T.PRIMARY_CONTAINER, border_radius=8, padding=12,
                    content=ft.Row([
                        ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=T.PRIMARY),
                        ft.Text("Copie o client_secret agora e guarde em local seguro. Ele não será mostrado "
                                "de novo — se perder, gere um novo." + ("" if novo else
                                " O secret anterior já parou de funcionar."),
                                size=13, color=T.INK, expand=True),
                    ], spacing=10)),
                _campo_copia(page, "client_id", d["CLIENT_ID"]),
                _campo_copia(page, "client_secret", d["CLIENT_SECRET"], destaque=True),
                ft.Text(f'Token: POST {atual["url_base"]}/auth/token  ·  Documentação: {atual["url_docs"]}',
                        size=12, color=T.MUTED, selectable=True),
            ])),
            actions=[primary_button("Já copiei", fechar, icon=ft.Icons.CHECK)],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    # ---- ações
    def novo():
        atual["id"], atual["dados"] = 0, None
        c_nome.value, c_ips.value, c_ativo.value = "", "", True
        marcar(set())
        info.visible = bloco_log.visible = False
        btn_secret.visible = btn_excluir.visible = False
        titulo.value = "Nova credencial"
        painel.set_selecionado(None)
        page.update()
        c_nome.focus()

    def selecionar(id_cli):
        d = next((x for x in atual["lista"] if x["ID_API_CLIENTE"] == id_cli), None)
        if d is None:
            return
        atual["id"], atual["dados"] = id_cli, d
        c_nome.value = d["NOME"]
        c_ips.value = d["IPS_PERMITIDOS"] or ""
        c_ativo.value = bool(d["ATIVO"])
        marcar(set(d["ESCOPOS"]))
        preencher_info(d)
        btn_secret.visible = btn_excluir.visible = True
        titulo.value = d["NOME"]
        page.update()
        carregar_log()

    def salvar():
        corpo = {
            "ID_API_CLIENTE": atual["id"],
            "NOME": (c_nome.value or "").strip(),
            "ESCOPOS": [k for k, c in chks.items() if c.value],
            "IPS_PERMITIDOS": (c_ips.value or "").strip() or None,
            "ATIVO": 1 if c_ativo.value else 0,
        }
        try:
            d = api.post("/api-clientes", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        criado = not atual["id"]
        carregar_lista()
        painel.set_selecionado(d["ID_API_CLIENTE"])
        selecionar(d["ID_API_CLIENTE"])
        if criado and d.get("CLIENT_SECRET"):
            mostrar_secret(d, novo=True)
        else:
            toast(page, "Credencial salva.")

    def gerar_secret():
        def executar():
            try:
                d = api.post(f'/api-clientes/{atual["id"]}/secret')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            carregar_lista()
            selecionar(d["ID_API_CLIENTE"])
            mostrar_secret(d, novo=False)

        confirmar(page, "Gerar um novo client_secret? O atual para de funcionar na hora e a integração "
                        "precisará ser atualizada com o novo.", executar, confirmar_label="Gerar novo secret")

    def excluir():
        def executar():
            try:
                api.delete(f'/api-clientes/{atual["id"]}')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Credencial excluída.")
            carregar_lista()
            novo()

        confirmar(page, f'Excluir a credencial "{atual["dados"]["NOME"]}"? A integração perde o acesso na hora. '
                        "Para só pausar, desmarque \"Ativa\".", executar)

    def carregar_lista(texto=None):
        texto = (painel.busca.value or "") if texto is None else texto
        try:
            resp = api.get("/api-clientes")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual["lista"] = resp["itens"]
        atual["url_base"], atual["url_docs"] = resp["url_base"], resp["url_docs"]
        url_txt.value = resp["url_base"]
        t = texto.strip().lower()
        itens = [x for x in resp["itens"] if not t or t in x["NOME"].lower() or t in x["CLIENT_ID"]]
        painel.carregar(
            itens,
            get_id=lambda x: x["ID_API_CLIENTE"],
            get_titulo=lambda x: x["NOME"],
            get_sub=lambda x: x["CLIENT_ID"],
            get_direita=lambda x: T.pill("ATIVA", T.OK) if x["ATIVO"] else T.pill("INATIVA", T.MUTED),
        )
        painel.set_paginacao(1, 1)
        page.update()

    painel = ListPanel(titulo="Integrações", on_select=selecionar, on_novo=novo,
                       on_buscar=lambda t: carregar_lista(t), width=320,
                       vazio="Nenhuma credencial. Toque em + para criar a primeira.")

    # ---- cabeçalho com URL e documentação
    url_txt = ft.Text("", font_family=T.MONO, size=13, color=T.INK, selectable=True)
    topo = T.card(ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
        ft.Icon(ft.Icons.API, color=T.PRIMARY),
        ft.Column(spacing=2, expand=True, controls=[
            ft.Text("API aberta · OAuth2 (client credentials) · token de 1 hora", size=12, color=T.MUTED),
            ft.Row([ft.Text("URL base:", size=13, color=T.MUTED), url_txt], spacing=6, wrap=True),
        ]),
        ghost_button("Documentação", lambda _: page.launch_url(atual["url_docs"]), icon=ft.Icons.MENU_BOOK_OUTLINED),
    ]), padding=12)

    titulo = ft.Text("Nova credencial", size=16, weight=ft.FontWeight.W_700, color=T.INK, no_wrap=True)
    btn_secret = ghost_button("Gerar novo secret", lambda _: gerar_secret(), icon=ft.Icons.KEY)
    btn_excluir = danger_button("Excluir", lambda _: excluir(), icon=ft.Icons.DELETE_OUTLINE)
    btn_secret.visible = btn_excluir.visible = False

    editor = T.card(ft.Column(expand=True, spacing=14, controls=[
        ft.Row([titulo], scroll=ft.ScrollMode.AUTO),
        ft.Divider(height=1, color=T.LINE),
        ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=14, controls=[
            info,
            T.section_label("Identificação"),
            ft.Row([c_nome, c_ativo], spacing=16, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([
                T.section_label("Permissões"),
                ft.Row([
                    ft.TextButton("Só consulta", style=ft.ButtonStyle(color=T.MUTED),
                                  on_click=lambda _: marcar({r[1] for r in _RECURSOS})),
                    ft.TextButton("Tudo", style=ft.ButtonStyle(color=T.MUTED),
                                  on_click=lambda _: marcar({e for r in _RECURSOS for e in r[1:3]})),
                    ft.TextButton("Nada", style=ft.ButtonStyle(color=T.MUTED), on_click=lambda _: marcar(set())),
                ], spacing=0),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Text("Marque só o que a integração precisa.", size=12, color=T.MUTED),
            *linhas_perm,
            T.section_label("Segurança"),
            c_ips,
            ft.Text("Com IPs informados, chamadas de outros endereços são recusadas mesmo com a credencial certa.",
                    size=12, color=T.MUTED),
            bloco_log,
        ]),
        ft.Divider(height=1, color=T.LINE),
        ft.Row(spacing=8, controls=[
            primary_button("Salvar", lambda _: salvar(), icon=ft.Icons.SAVE_OUTLINED),
            ghost_button("Nova", lambda _: novo(), icon=ft.Icons.ADD),
            btn_secret,
            ft.Container(expand=True),
            btn_excluir,
        ]),
    ]), expand=True)

    carregar_lista("")

    return ft.Column(expand=True, spacing=12, controls=[
        topo,
        ft.Row(expand=True, spacing=12, vertical_alignment=ft.CrossAxisAlignment.START,
               controls=[painel, ft.Column([editor], expand=True)]),
    ])
