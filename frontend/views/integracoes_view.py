"""Integrações bancárias: InfinitePay (cobrança por link + webhook), Cora
(extrato) e a situação do Open Finance.

InfinitePay: a API pública só cria links de pagamento e confere pagamentos;
não há extrato. Então os recebimentos que chegam daqui são os das cobranças
geradas pelo sistema em Contas a receber ("Cobrar via InfinitePay").
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import ghost_button, primary_button, text_field, toast


def build_integracoes(page: ft.Page, state, api) -> ft.Control:
    # ------------------------------------------------------------ InfinitePay
    ip_icone = ft.Icon(ft.Icons.LINK_OFF, color=T.MUTED, size=22)
    ip_status = ft.Text("Verificando…", size=13, color=T.MUTED)
    ip_handle = text_field("InfiniteTag (sem $)", width=260, hint="ex.: minhaempresa")
    ip_chave = text_field("Chave de API do Checkout (opcional)", width=360, password=True,
                          hint="inchk_…  — deixe em branco para manter")
    ip_remover_chave = ft.Checkbox(label="Remover a chave guardada", value=False,
                                   active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                                   label_style=ft.TextStyle(color=T.MUTED, size=12), visible=False)
    ip_webhook = ft.Text("", size=12, color=T.INK, font_family=T.MONO, selectable=True)
    ip_webhook_aviso = ft.Text("", size=12, color=T.MUTED)

    def status_ip():
        try:
            st = api.get("/infinitepay/status")
        except ApiError as ex:
            ip_status.value = ex.detail
            page.update()
            return
        ip_handle.value = st.get("handle") or ""
        ip_remover_chave.visible = bool(st.get("tem_api_key"))
        ip_remover_chave.value = False
        if not st["configurado"]:
            ip_icone.name, ip_icone.color = ft.Icons.LINK_OFF, T.MUTED
            ip_status.value = "Não configurada."
        elif st["webhook_ok"]:
            ip_icone.name, ip_icone.color = ft.Icons.LINK, T.OK
            ip_status.value = (f'Conectada como ${st["handle"]}'
                               + (" · com chave de API" if st["tem_api_key"] else ""))
        else:
            ip_icone.name, ip_icone.color = ft.Icons.LINK, T.ACCENT
            ip_status.value = (f'Configurada como ${st["handle"]}, mas os pagamentos não voltam '
                               "sozinhos (falta API_PUBLIC_URL no servidor).")
        if st.get("webhook_url"):
            ip_webhook.value = st["webhook_url"]
            ip_webhook_aviso.value = ("Endereço que a InfinitePay chama quando uma cobrança é paga "
                                      "(enviado junto com cada link; não precisa cadastrar).")
        else:
            ip_webhook.value = ""
            ip_webhook_aviso.value = ("Defina API_PUBLIC_URL no .env do servidor (ex.: "
                                      "https://seu-dominio/api) para os pagamentos voltarem sozinhos.")
        page.update()

    def salvar_ip(_=None):
        chave = (ip_chave.value or "").strip()
        corpo = {"HANDLE": ip_handle.value or "",
                 "API_KEY": "" if ip_remover_chave.value else (chave or None)}
        try:
            api.post("/infinitepay/config", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        ip_chave.value = ""
        toast(page, "InfinitePay salva.")
        status_ip()

    cartao_ip = T.card(ft.Column(spacing=12, controls=[
        ft.Row(spacing=10, controls=[ip_icone, T.display("InfinitePay", size=17)]),
        ip_status,
        ft.Text("Cobre clientes por link de pagamento (Pix ou cartão) a partir de Contas a "
                "receber. Quando o cliente paga, o pagamento é conferido na InfinitePay, entra em "
                "Recebimentos e a conta é baixada. Pagamentos feitos na maquininha ou por links "
                "criados no app não chegam: a API da InfinitePay não oferece extrato.",
                size=12, color=T.MUTED),
        ft.Row([ip_handle, ip_chave], spacing=12, wrap=True),
        ip_remover_chave,
        ft.Row([primary_button("Salvar", salvar_ip, icon=ft.Icons.SAVE_OUTLINED),
                ghost_button("Verificar", lambda _: status_ip(), icon=ft.Icons.REFRESH)], spacing=8),
        ft.Divider(height=1, color=T.LINE),
        T.section_label("Retorno dos pagamentos (webhook)"),
        ip_webhook,
        ip_webhook_aviso,
    ]))

    # ------------------------------------------------------------------ Cora
    cora_icone = ft.Icon(ft.Icons.LINK, color=T.MUTED, size=22)
    cora_texto = ft.Text("Verificando…", size=13, color=T.MUTED)

    def status_cora():
        try:
            st = api.get("/cora/status")
        except ApiError as ex:
            cora_icone.name, cora_icone.color = ft.Icons.LINK_OFF, T.DANGER
            cora_texto.value = ex.detail
            page.update()
            return
        amb = " · ambiente de testes (stage)" if st["ambiente"] == "stage" else ""
        if not st["configurado"]:
            cora_icone.name, cora_icone.color = ft.Icons.LINK_OFF, T.MUTED
            cora_texto.value = "Não configurado no servidor."
        elif st["autorizado"]:
            cora_icone.name, cora_icone.color = ft.Icons.LINK, T.OK
            cora_texto.value = f'Conectado ({st["modo"]}){amb}.'
        else:
            cora_icone.name, cora_icone.color = ft.Icons.LINK_OFF, T.ACCENT
            cora_texto.value = f"Falta autorizar o acesso ao extrato (botão em Recebimentos){amb}."
        page.update()

    cartao_cora = T.card(ft.Column(spacing=10, controls=[
        ft.Row(spacing=10, controls=[cora_icone, T.display("Cora", size=17)]),
        cora_texto,
        ft.Text("Extrato da conta Cora: as entradas viram recebimentos (e baixam o contas a "
                "receber); as saídas viram contas a pagar. Use \"Baixar do Cora\" em Recebimentos.",
                size=12, color=T.MUTED),
        ft.Text("Cobrança por boleto + Pix: em Contas a receber, \"Gerar cobrança\" → Cora. Na "
                "primeira vez, clique em \"Conectar Cora\" (Recebimentos) de novo e aprove também a "
                "emissão de boletos. O pagamento volta sozinho e a conta é baixada.",
                size=12, color=T.MUTED),
    ]))

    # -------------------------------------------------------------- WhatsApp
    wa_icone = ft.Icon(ft.Icons.CHAT_OUTLINED, color=T.MUTED, size=22)
    wa_status = ft.Text("Verificando…", size=13, color=T.MUTED)
    wa_qr = ft.Image(width=240, height=240, visible=False, fit=ft.ImageFit.CONTAIN)
    wa_qr_box = ft.Container(wa_qr, bgcolor="#FFFFFF", border_radius=10, padding=8, visible=False)
    wa_qr_aviso = ft.Text("No celular: WhatsApp › Dispositivos conectados › Conectar dispositivo, e "
                          "leia o QR Code. Depois clique em \"Verificar\".", size=12, color=T.MUTED,
                          visible=False)
    wa_btn_conectar = primary_button("Conectar WhatsApp", lambda _: conectar_wa(),
                                     icon=ft.Icons.QR_CODE_2)
    wa_btn_desconectar = ft.TextButton("Desconectar", style=ft.ButtonStyle(color=T.MUTED),
                                       on_click=lambda _: desconectar_wa(), visible=False)
    wa_modelo = text_field("Mensagem padrão da cobrança", multiline=True, min_lines=6,
                           max_length=2000, expand=True)
    wa_modelo.max_lines = 12

    def status_wa():
        try:
            st = api.get("/whatsapp/status")
        except ApiError as ex:
            wa_status.value = ex.detail
            page.update()
            return
        wa_modelo.value = st.get("modelo") or ""
        conectado = st.get("conectado")
        if not st["configurado"]:
            wa_icone.color = T.MUTED
            wa_status.value = "Serviço de WhatsApp não instalado/configurado no servidor."
        elif st["estado"] == "erro":
            wa_icone.color = T.DANGER
            wa_status.value = st.get("erro") or "Serviço de WhatsApp fora do ar."
        elif conectado:
            wa_icone.color = T.OK
            wa_status.value = "Conectado" + (f' ao número +{st["numero"]}' if st.get("numero") else "") + "."
        else:
            wa_icone.color = T.ACCENT
            wa_status.value = "Nenhum número conectado."
        if conectado:
            wa_qr.visible = wa_qr_box.visible = wa_qr_aviso.visible = False
        wa_btn_conectar.visible = st["configurado"] and not conectado and st["estado"] != "erro"
        wa_btn_desconectar.visible = bool(conectado)
        page.update()

    def conectar_wa():
        try:
            r = api.post("/whatsapp/conectar", timeout=60)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        if not r.get("qr_base64"):
            toast(page, "O serviço não devolveu o QR Code. Clique em \"Verificar\": pode já estar "
                        "conectado.", erro=True)
            status_wa()
            return
        wa_qr.src_base64 = r["qr_base64"]
        wa_qr.visible = wa_qr_box.visible = wa_qr_aviso.visible = True
        page.update()

    def desconectar_wa():
        from components.ui import confirmar

        def faz():
            try:
                api.post("/whatsapp/desconectar")
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            status_wa()

        confirmar(page, "Desconectar o WhatsApp? As cobranças deixam de poder ser enviadas até "
                        "conectar de novo.", faz, confirmar_label="Desconectar")

    def salvar_modelo(_=None):
        try:
            api.post("/whatsapp/modelo", json={"MODELO": wa_modelo.value or ""})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        toast(page, "Mensagem padrão salva.")
        status_wa()

    cartao_wa = T.card(ft.Column(spacing=12, controls=[
        ft.Row(spacing=10, controls=[wa_icone, T.display("WhatsApp", size=17)]),
        wa_status,
        ft.Text("Envia as cobranças (link InfinitePay ou página de pagamento do Cora) para o "
                "WhatsApp do cliente, a partir do número conectado aqui.", size=12, color=T.MUTED),
        ft.Row([wa_btn_conectar,
                ghost_button("Verificar", lambda _: status_wa(), icon=ft.Icons.REFRESH),
                wa_btn_desconectar], spacing=8, wrap=True),
        wa_qr_box,
        wa_qr_aviso,
        ft.Divider(height=1, color=T.LINE),
        T.section_label("Mensagem padrão"),
        ft.Text("Campos: {cliente} {empresa} {descricao} {valor} {vencimento} {formas} {link}. "
                "Deixe em branco e salve para voltar ao texto original.", size=12, color=T.MUTED),
        ft.Row([wa_modelo]),
        ft.Row([primary_button("Salvar mensagem", salvar_modelo, icon=ft.Icons.SAVE_OUTLINED)]),
    ]))

    # ----------------------------------------------------------- Open Finance
    cartao_of = T.card(ft.Column(spacing=10, controls=[
        ft.Row(spacing=10, controls=[ft.Icon(ft.Icons.ACCOUNT_BALANCE_OUTLINED, color=T.MUTED, size=22),
                                     T.display("Open Finance (outros bancos)", size=17)]),
        ft.Text("Ainda não conectado. Ler o extrato de qualquer banco pelo Open Finance exige um "
                "agregador autorizado pelo Banco Central (ex.: Pluggy, Belvo), com contrato próprio. "
                "O contas a receber/pagar já está pronto para receber essas movimentações, do mesmo "
                "jeito que recebe as do Cora.",
                size=12, color=T.MUTED),
    ]))

    status_ip()
    page.run_thread(status_cora)
    page.run_thread(status_wa)
    return ft.Column(expand=True, spacing=12, scroll=ft.ScrollMode.AUTO,
                     controls=[cartao_ip, cartao_cora, cartao_wa, cartao_of])
