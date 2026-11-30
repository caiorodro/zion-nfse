"""Cadastro de emitentes (prestadores): dados cadastrais, parâmetros da NFS-e
e certificado digital A1 de cada um.

Lista à esquerda, editor à direita. O emitente padrão abre selecionado nas
notas novas e o endereço dele é o padrão para clientes sem endereço.

Certificado: cada emitente pode ter o próprio .pfx (botão "Enviar
certificado", que abre uma página do servidor para escolher o arquivo); sem
ele, vale o certificado configurado no servidor (.env).
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import (
    ListPanel, confirmar, danger_button, doc_fmt, dropdown, ghost_button, linha, num,
    primary_button, text_field, toast,
)

_SIMPLES = [("1", "Não optante"), ("2", "MEI"), ("3", "ME/EPP (Simples Nacional)")]
_AMBIENTE = [("2", "Produção restrita (testes)"), ("1", "Produção")]


def build_emitente(page: ft.Page, state, api) -> ft.Control:
    atual = {"id": 0, "padrao": False, "cert_proprio": False}

    e_cnpj = text_field("CNPJ *", width=200, mono=True)
    e_razao = text_field("Razão social *", expand=3, uppercase=True, max_length=150)
    e_fantasia = text_field("Nome fantasia", expand=2, uppercase=True, max_length=150)
    e_im = text_field("Inscrição municipal", width=170, mono=True, max_length=20)
    e_email = text_field("E-mail", expand=2, max_length=120)
    e_tel = text_field("Telefone", width=170, mono=True, max_length=20)

    e_cep = text_field("CEP", width=120, mono=True, max_length=9)
    e_end = text_field("Endereço", expand=3, uppercase=True, max_length=200)
    e_num = text_field("Número", width=100, uppercase=True, max_length=12)
    e_compl = text_field("Complemento", expand=1, uppercase=True, max_length=60)
    e_bairro = text_field("Bairro", expand=1, uppercase=True, max_length=100)
    e_mun = text_field("Município", expand=1, uppercase=True, max_length=80)
    e_ibge = text_field("Cód. IBGE", width=110, mono=True, max_length=7)
    e_uf = text_field("UF", width=70, uppercase=True, max_length=2)

    e_simples = dropdown("Simples Nacional", _SIMPLES, value="1", width=260)
    e_ambiente = dropdown("Ambiente NFS-e", _AMBIENTE, value="2", width=260)
    e_serie = text_field("Série DPS", width=110, mono=True, max_length=5)
    e_ultimo = text_field("Último nº DPS", width=150, mono=True)

    e_ctrib = text_field("Cód. tributação nacional", width=210, mono=True, max_length=6,
                         hint="ex.: 010101")
    e_ctrib_mun = text_field("Cód. tributação municipal", width=210, mono=True, max_length=3)
    e_nbs = text_field("Código NBS", width=160, mono=True, max_length=9)
    e_aliq = text_field("Alíquota ISS (%)", width=150, mono=True, hint="0 a 5")
    e_perc_sn = text_field("% tributos Simples Nacional", width=210, mono=True,
                           hint="alíquota efetiva do DAS")
    e_desc = text_field("Descrição padrão do serviço", expand=1, multiline=True, min_lines=3,
                        max_length=2000)
    e_ativo = ft.Switch(label="Ativo (aparece na emissão de notas)", value=True,
                        active_color=T.PRIMARY, label_style=ft.TextStyle(color=T.INK))

    texto_campos = (e_razao, e_fantasia, e_im, e_email, e_tel, e_cep, e_end, e_num, e_compl,
                    e_bairro, e_mun, e_ibge, e_uf, e_serie, e_ultimo, e_ctrib, e_ctrib_mun,
                    e_nbs, e_desc)

    titulo = ft.Text("Novo emitente", size=16, weight=ft.FontWeight.W_700, color=T.INK, no_wrap=True)
    selo_padrao = ft.Container()

    # ------------------------------------------------------------ certificado
    cert_icone = ft.Icon(ft.Icons.VERIFIED_USER_OUTLINED, color=T.MUTED, size=28)
    cert_titulo = ft.Text("Certificado digital", size=14, weight=ft.FontWeight.W_700, color=T.INK)
    cert_detalhe = ft.Text("", size=12, color=T.MUTED, font_family=T.MONO, selectable=True)
    cert_origem = ft.Text("", size=12, color=T.MUTED)

    def verificar_cert(recarregar=False):
        if not atual["id"]:
            cert_icone.name, cert_icone.color = ft.Icons.VERIFIED_USER_OUTLINED, T.MUTED
            cert_titulo.value = "Certificado digital"
            cert_detalhe.value = "Salve o emitente para enviar o certificado."
            cert_origem.value = ""
            page.update()
            return
        cert_titulo.value = "Verificando certificado…"
        cert_detalhe.value = ""
        page.update()
        try:
            st = api.get(f'/emitentes/{atual["id"]}/certificado', params={"recarregar": recarregar},
                         timeout=90)
        except ApiError as ex:
            st = {"ok": False, "mensagem": ex.detail}
        cert_icone.name = ft.Icons.VERIFIED_USER if st.get("ok") else ft.Icons.GPP_BAD_OUTLINED
        cert_icone.color = T.OK if st.get("ok") else T.DANGER
        cert_titulo.value = st.get("titular") or "Certificado indisponível"
        partes = [st.get("mensagem") or ""]
        if st.get("validade"):
            partes.append(f'válido até {st["validade"]}')
        cert_detalhe.value = "  ·  ".join(p for p in partes if p)
        atual["cert_proprio"] = st.get("origem") == "proprio"
        cert_origem.value = (
            "Certificado próprio deste emitente (enviado pela tela)."
            if atual["cert_proprio"] else
            "Usando o certificado configurado no servidor (.env)."
        )
        btn_remover_cert.visible = atual["cert_proprio"]
        page.update()

    def enviar_cert():
        if not atual["id"]:
            toast(page, "Salve o emitente antes de enviar o certificado.", erro=True)
            return
        page.launch_url(api.url_navegador(f'/emitente-arquivo/{atual["id"]}/certificado'))
        toast(page, "Envie o .pfx na nova aba e depois clique em \"Verificar\".")

    def remover_cert():
        def faz():
            try:
                api.delete(f'/emitentes/{atual["id"]}/certificado')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Certificado removido. O emitente volta a usar o do servidor.")
            verificar_cert(True)

        confirmar(page, "Remover o certificado próprio deste emitente?", faz,
                  confirmar_label="Remover")

    btn_remover_cert = ft.TextButton("Remover", style=ft.ButtonStyle(color=T.DANGER),
                                     on_click=lambda _: remover_cert(), visible=False)

    cartao_cert = T.card(
        # Atenção: Row com wrap=True não aceita filho com expand (o Flutter
        # desenha uma caixa cinza no lugar). Aqui a Row não quebra linha.
        ft.Row(
            spacing=14,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                cert_icone,
                ft.Column([cert_titulo, cert_detalhe, cert_origem], spacing=2, expand=True),
                ghost_button("Enviar certificado", lambda _: enviar_cert(), icon=ft.Icons.UPLOAD_FILE),
                ghost_button("Verificar", lambda _: verificar_cert(True), icon=ft.Icons.REFRESH),
                btn_remover_cert,
            ],
        ),
    )

    # ------------------------------------------------------------ formulário
    def preencher(campo, valor):
        campo.value = "" if valor is None else str(valor)

    def aplicar_estado():
        btn_padrao.visible = bool(atual["id"]) and not atual["padrao"]
        btn_excluir.visible = bool(atual["id"]) and not atual["padrao"]
        selo_padrao.content = T.pill("PADRÃO", T.PRIMARY) if atual["padrao"] else None

    def novo():
        atual.update({"id": 0, "padrao": False, "cert_proprio": False})
        e_cnpj.value = ""
        for c in texto_campos:
            c.value = ""
        e_serie.value = "1"
        e_ultimo.value = "0"
        e_aliq.value = "0,00"
        e_perc_sn.value = "0,00"
        e_simples.value = "3"
        e_ambiente.value = "2"
        e_ativo.value = True
        titulo.value = "Novo emitente"
        aplicar_estado()
        painel.set_selecionado(None)
        verificar_cert()
        page.update()

    def selecionar(id_emitente):
        try:
            d = api.get(f"/emitentes/{id_emitente}")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual.update({"id": d["ID_EMITENTE"], "padrao": bool(d["PADRAO"]),
                      "cert_proprio": bool(d.get("CERT_PROPRIO"))})
        e_cnpj.value = doc_fmt(d["CNPJ"])
        for campo, chave in (
            (e_razao, "RAZAO_SOCIAL"), (e_fantasia, "NOME_FANTASIA"), (e_im, "INSCRICAO_MUNICIPAL"),
            (e_email, "EMAIL"), (e_tel, "TELEFONE"), (e_cep, "CEP"), (e_end, "ENDERECO"),
            (e_num, "NUMERO_ENDERECO"), (e_compl, "COMPLEMENTO"), (e_bairro, "BAIRRO"),
            (e_mun, "MUNICIPIO"), (e_ibge, "COD_MUNICIPIO"), (e_uf, "UF"),
            (e_serie, "SERIE_DPS"), (e_ultimo, "ULTIMO_NUMERO_DPS"),
            (e_ctrib, "COD_TRIB_NACIONAL"), (e_ctrib_mun, "COD_TRIB_MUNICIPAL"),
            (e_nbs, "COD_NBS"), (e_desc, "DESCRICAO_SERVICO"),
        ):
            preencher(campo, d.get(chave))
        e_aliq.value = f'{d["ALIQUOTA_ISS"]:.2f}'.replace(".", ",")
        e_perc_sn.value = f'{d.get("PERC_TRIB_SN") or 0:.2f}'.replace(".", ",")
        e_simples.value = str(d["OPCAO_SIMPLES"])
        e_ambiente.value = str(d["AMBIENTE_NFSE"])
        e_ativo.value = bool(d["ATIVO"])
        titulo.value = d["NOME_FANTASIA"] or d["RAZAO_SOCIAL"]
        aplicar_estado()
        painel.set_selecionado(d["ID_EMITENTE"])
        page.update()
        page.run_thread(verificar_cert)

    def _v(c):
        return (c.value or "").strip() or None

    def salvar():
        corpo = {
            "ID_EMITENTE": atual["id"],
            "CNPJ": _v(e_cnpj) or "",
            "RAZAO_SOCIAL": _v(e_razao) or "",
            "NOME_FANTASIA": _v(e_fantasia),
            "INSCRICAO_MUNICIPAL": _v(e_im),
            "ENDERECO": _v(e_end),
            "NUMERO_ENDERECO": _v(e_num),
            "COMPLEMENTO": _v(e_compl),
            "BAIRRO": _v(e_bairro),
            "CEP": _v(e_cep),
            "MUNICIPIO": _v(e_mun),
            "COD_MUNICIPIO": _v(e_ibge),
            "UF": _v(e_uf),
            "EMAIL": _v(e_email),
            "TELEFONE": _v(e_tel),
            "OPCAO_SIMPLES": int(e_simples.value or 1),
            "AMBIENTE_NFSE": int(e_ambiente.value or 2),
            "SERIE_DPS": _v(e_serie) or "1",
            "ULTIMO_NUMERO_DPS": int(num(e_ultimo.value)),
            "COD_TRIB_NACIONAL": _v(e_ctrib),
            "COD_TRIB_MUNICIPAL": _v(e_ctrib_mun),
            "COD_NBS": _v(e_nbs),
            "ALIQUOTA_ISS": num(e_aliq.value),
            "PERC_TRIB_SN": num(e_perc_sn.value),
            "DESCRICAO_SERVICO": _v(e_desc),
            "ATIVO": 1 if e_ativo.value else 0,
        }
        try:
            d = api.post("/emitentes", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        toast(page, "Emitente salvo.")
        carregar_lista()
        selecionar(d["ID_EMITENTE"])

    def tornar_padrao():
        try:
            api.post(f'/emitentes/{atual["id"]}/padrao')
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        toast(page, "Emitente padrão alterado.")
        carregar_lista()
        selecionar(atual["id"])

    def excluir():
        def faz():
            try:
                api.delete(f'/emitentes/{atual["id"]}')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Emitente excluído.")
            carregar_lista()
            novo()

        confirmar(page, "Excluir este emitente? Só é possível se ele não tiver notas.", faz)

    # ------------------------------------------------------------------ lista
    def carregar_lista(_=None):
        try:
            itens = api.get("/emitentes")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return []
        texto = (painel.busca.value or "").strip().upper()
        if texto:
            itens = [i for i in itens if texto in (i["RAZAO_SOCIAL"] or "").upper()
                     or texto in (i["NOME_FANTASIA"] or "").upper() or texto in (i["CNPJ"] or "")]

        def direita(x):
            if x["PADRAO"]:
                return T.pill("PADRÃO", T.PRIMARY)
            if not x["ATIVO"]:
                return T.pill("INATIVO", T.MUTED)
            return None

        painel.carregar(
            itens,
            get_id=lambda x: x["ID_EMITENTE"],
            get_titulo=lambda x: x["NOME_FANTASIA"] or x["RAZAO_SOCIAL"],
            get_sub=lambda x: "  ·  ".join(p for p in (
                doc_fmt(x["CNPJ"]),
                "restrita" if x["AMBIENTE_NFSE"] == 2 else "produção",
            ) if p),
            get_direita=direita,
        )
        return itens

    painel = ListPanel(
        titulo="Emitentes",
        on_select=selecionar,
        on_novo=novo,
        on_buscar=lambda _t: carregar_lista(),
        width=340,
        vazio="Nenhum emitente. Toque em + para cadastrar.",
    )

    btn_padrao = ghost_button("Tornar padrão", lambda _: tornar_padrao(), icon=ft.Icons.STAR_OUTLINE)
    btn_excluir = danger_button("Excluir", lambda _: excluir(), icon=ft.Icons.DELETE_OUTLINE)

    formulario = T.card(
        ft.Column(
            expand=True,
            spacing=12,
            controls=[
                ft.Row([titulo, selo_padrao], spacing=10,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Divider(height=1, color=T.LINE),
                ft.Column(
                    expand=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=14,
                    controls=[
                        T.section_label("Dados do prestador"),
                        linha([e_cnpj, e_razao, e_fantasia]),
                        linha([e_im, e_tel, e_email]),
                        e_ativo,
                        ft.Container(height=4),
                        T.section_label("Endereço (o do emitente padrão também vale para clientes sem endereço)"),
                        linha([e_cep, e_end, e_num]),
                        linha([e_compl, e_bairro]),
                        linha([e_mun, e_ibge, e_uf]),
                        ft.Container(height=4),
                        T.section_label("NFS-e"),
                        linha([e_ambiente, e_simples, e_serie, e_ultimo]),
                        linha([e_ctrib, e_ctrib_mun, e_nbs]),
                        linha([e_aliq, e_perc_sn]),
                        linha([e_desc]),
                    ],
                ),
                ft.Divider(height=1, color=T.LINE),
                ft.Row(spacing=8, wrap=True, controls=[
                    primary_button("Salvar", lambda _: salvar(), icon=ft.Icons.SAVE_OUTLINED),
                    ghost_button("Novo", lambda _: novo(), icon=ft.Icons.ADD),
                    btn_padrao,
                    btn_excluir,
                ]),
            ],
        ),
        expand=True,
    )

    itens = carregar_lista()
    padrao = next((i for i in itens if i["PADRAO"]), itens[0] if itens else None)
    if padrao:
        selecionar(padrao["ID_EMITENTE"])
    else:
        novo()

    return ft.Row(
        expand=True,
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[painel, ft.Column([cartao_cert, formulario], expand=True, spacing=12)],
    )
