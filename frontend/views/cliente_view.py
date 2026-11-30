"""Cadastro de Clientes (tomadores da NFS-e).

Painel de lista à esquerda + editor à direita, como no Zion Adm. O CNPJ
consulta a Receita (BrasilAPI) e o CEP consulta o ViaCEP, que também traz o
código IBGE do município exigido pela NFS-e.
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import (
    ListPanel,
    confirmar,
    danger_button,
    doc_fmt,
    ghost_button,
    linha,
    primary_button,
    text_field,
    toast,
)


def build_cliente(page: ft.Page, state, api) -> ft.Control:
    atual = {"id": 0}

    c_razao = text_field("Razão social *", expand=3, uppercase=True, max_length=150)
    c_fantasia = text_field("Nome fantasia", expand=2, uppercase=True, max_length=150)

    c_cnpj = text_field("CNPJ / CPF", width=210, mono=True, max_length=18)
    c_email = text_field("E-mail", expand=2, max_length=120)
    c_tel = text_field("Telefone", width=170, mono=True, max_length=20)

    c_cep = text_field("CEP", width=120, mono=True, max_length=9)
    c_endereco = text_field("Endereço", expand=3, uppercase=True, max_length=200)
    c_numero = text_field("Número", width=100, uppercase=True, max_length=12)
    c_compl = text_field("Complemento", expand=1, uppercase=True, max_length=60)
    c_bairro = text_field("Bairro", expand=1, uppercase=True, max_length=100)
    c_municipio = text_field("Município", expand=1, uppercase=True, max_length=80)
    c_ibge = text_field("Cód. IBGE", width=110, mono=True, max_length=7)
    c_uf = text_field("UF", width=70, max_length=2, uppercase=True)

    origem = ft.Text("", size=12, color=T.MUTED)

    campos = (
        c_razao, c_fantasia, c_cnpj, c_email, c_tel, c_cep, c_endereco, c_numero,
        c_compl, c_bairro, c_municipio, c_ibge, c_uf,
    )

    def preencher(campo, valor):
        campo.value = "" if valor is None else str(valor)

    # ------------------------------------------------------------ consultas
    def buscar_cep(_=None):
        cep = "".join(ch for ch in (c_cep.value or "") if ch.isdigit())
        if len(cep) != 8:
            toast(page, "Informe um CEP válido com 8 dígitos.", erro=True)
            return
        try:
            d = api.get(f"/clientes/consulta/cep/{cep}")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        for campo, chave in ((c_endereco, "ENDERECO"), (c_bairro, "BAIRRO"),
                             (c_municipio, "MUNICIPIO"), (c_ibge, "COD_MUNICIPIO"),
                             (c_uf, "UF")):
            preencher(campo, d.get(chave))
        page.update()
        c_numero.focus()

    def buscar_cnpj(_=None):
        doc = "".join(ch for ch in (c_cnpj.value or "") if ch.isdigit())
        if len(doc) != 14:
            toast(page, "A consulta na Receita é só para CNPJ (14 dígitos).", erro=True)
            return
        try:
            d = api.get(f"/clientes/consulta/cnpj/{doc}")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        mapa = {
            c_razao: "RAZAO_SOCIAL", c_fantasia: "NOME_FANTASIA", c_email: "EMAIL",
            c_tel: "TELEFONE", c_cep: "CEP", c_endereco: "ENDERECO",
            c_numero: "NUMERO_ENDERECO", c_compl: "COMPLEMENTO", c_bairro: "BAIRRO",
            c_municipio: "MUNICIPIO", c_ibge: "COD_MUNICIPIO", c_uf: "UF",
        }
        for campo, chave in mapa.items():
            if d.get(chave):
                preencher(campo, d[chave])
        c_cnpj.value = doc_fmt(doc)
        toast(page, "Dados preenchidos com o cadastro da Receita.")
        page.update()

    c_cep.on_submit = buscar_cep
    c_cnpj.on_submit = buscar_cnpj
    btn_cep = ft.IconButton(ft.Icons.SEARCH, icon_color=T.PRIMARY,
                            tooltip="Buscar CEP (preenche o endereço)", on_click=buscar_cep)
    btn_cnpj = ft.IconButton(ft.Icons.TRAVEL_EXPLORE, icon_color=T.PRIMARY,
                             tooltip="Consultar CNPJ na Receita", on_click=buscar_cnpj)

    formulario = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        spacing=14,
        expand=True,
        controls=[
            T.section_label("Identificação"),
            linha([c_razao, c_fantasia]),
            ft.Row([c_cnpj, btn_cnpj, c_tel, c_email], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Container(height=4),
            T.section_label("Endereço de faturamento"),
            ft.Row([c_cep, btn_cep, c_endereco, c_numero], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            linha([c_compl, c_bairro]),
            linha([c_municipio, c_ibge, c_uf]),
            origem,
        ],
    )

    # ----------------------------------------------------------- ações
    def novo():
        atual["id"] = 0
        for c in campos:
            c.value = ""
        origem.value = ""
        titulo.value = "Novo cliente"
        btn_excluir.visible = False
        painel.set_selecionado(None)
        page.update()
        c_cnpj.focus()

    def selecionar(id_cliente):
        try:
            c = api.get(f"/clientes/{id_cliente}")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual["id"] = c["ID_CLIENTE"]
        preencher(c_razao, c["RAZAO_SOCIAL"])
        preencher(c_fantasia, c["NOME_FANTASIA"])
        c_cnpj.value = doc_fmt(c["CNPJ"])
        preencher(c_email, c["EMAIL"])
        preencher(c_tel, c["TELEFONE"])
        preencher(c_cep, c["CEP"])
        preencher(c_endereco, c["ENDERECO"])
        preencher(c_numero, c["NUMERO_ENDERECO"])
        preencher(c_compl, c["COMPLEMENTO"])
        preencher(c_bairro, c["BAIRRO"])
        preencher(c_municipio, c["MUNICIPIO"])
        preencher(c_ibge, c["COD_MUNICIPIO"])
        preencher(c_uf, c["UF"])
        banco = {"CORA": "do Cora", "INFINITEPAY": "da InfinitePay"}.get(c["ORIGEM"])
        origem.value = (
            f"Cadastrado a partir de um recebimento {banco} — confira o endereço."
            if banco else ""
        )
        titulo.value = f'{c["RAZAO_SOCIAL"]}  ·  #{c["ID_CLIENTE"]}'
        btn_excluir.visible = True
        page.update()

    def _v(campo):
        return (campo.value or "").strip() or None

    def salvar():
        if not _v(c_razao):
            toast(page, "Informe a razão social.", erro=True)
            return
        corpo = {
            "ID_CLIENTE": atual["id"],
            "RAZAO_SOCIAL": _v(c_razao),
            "NOME_FANTASIA": _v(c_fantasia),
            "CNPJ": _v(c_cnpj),
            "ENDERECO": _v(c_endereco),
            "NUMERO_ENDERECO": _v(c_numero),
            "COMPLEMENTO": _v(c_compl),
            "BAIRRO": _v(c_bairro),
            "CEP": _v(c_cep),
            "MUNICIPIO": _v(c_municipio),
            "COD_MUNICIPIO": _v(c_ibge),
            "UF": _v(c_uf),
            "EMAIL": _v(c_email),
            "TELEFONE": _v(c_tel),
        }
        try:
            resp = api.post("/clientes", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual["id"] = resp["ID_CLIENTE"]
        toast(page, "Cliente salvo.")
        carregar_lista(painel.busca.value or "")
        selecionar(atual["id"])

    def excluir():
        if not atual["id"]:
            return

        def faz():
            try:
                api.delete(f'/clientes/{atual["id"]}')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Cliente excluído.")
            novo()
            carregar_lista(painel.busca.value or "")

        confirmar(page, "Excluir este cliente?", faz)

    def carregar_lista(texto="", pagina=1):
        params = {"pagina": pagina}
        if texto:
            params["texto"] = texto
        try:
            resp = api.get("/clientes", params=params)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        painel.carregar(
            resp["itens"],
            get_id=lambda x: x["ID_CLIENTE"],
            get_titulo=lambda x: x["RAZAO_SOCIAL"],
            get_sub=lambda x: "  ·  ".join(
                p for p in (doc_fmt(x["CNPJ"]),
                            "/".join(q for q in (x["MUNICIPIO"], x["UF"]) if q)) if p
            ) or "sem documento",
            get_direita=lambda x: (T.pill(x["ORIGEM"], T.INFO)
                                   if x["ORIGEM"] in ("CORA", "INFINITEPAY") else None),
        )
        painel.set_paginacao(resp["pagina"], resp["paginas"])

    painel = ListPanel(
        titulo="Clientes",
        on_select=selecionar,
        on_novo=novo,
        on_buscar=carregar_lista,
        on_pagina=lambda p: carregar_lista(painel.busca.value or "", p),
        width=380,
    )

    titulo = ft.Text("Novo cliente", size=16, weight=ft.FontWeight.W_700, color=T.INK, no_wrap=True)
    btn_excluir = danger_button("Excluir", lambda _: excluir(), icon=ft.Icons.DELETE_OUTLINE)
    btn_excluir.visible = False

    editor = T.card(
        ft.Column(
            expand=True,
            spacing=14,
            controls=[
                ft.Row([titulo], scroll=ft.ScrollMode.AUTO),
                ft.Divider(height=1, color=T.LINE),
                formulario,
                ft.Divider(height=1, color=T.LINE),
                ft.Row(
                    spacing=8,
                    controls=[
                        primary_button("Salvar", lambda _: salvar(), icon=ft.Icons.SAVE_OUTLINED),
                        ghost_button("Novo", lambda _: novo(), icon=ft.Icons.ADD),
                        btn_excluir,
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
