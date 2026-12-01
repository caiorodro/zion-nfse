"""Contas a receber e a pagar, numa tela só: a combo "Tipo" alterna entre
Crédito (a receber) e Débito (a pagar).

Lançamento manual pelo botão "Nova conta"; o sistema também lança sozinho:
- crédito: quando uma NFS-e é autorizada e quando entra dinheiro no banco
  (Cora / InfinitePay), dando baixa na conta aberta do mesmo cliente e valor;
- débito: com as saídas do extrato do Cora.

Cada conta pertence a um grupo de contas (obrigatório) e, se quiser, a um
subgrupo — cadastro em "Grupos de contas".

Contas de crédito podem gerar a nota de serviço (que exige confirmar emitente
e descrição antes de emitir) e podem ser cobradas pela InfinitePay (link), pelo
PicPay (Pix, página nossa) ou pelo Cora (boleto + Pix).
"""

import calendar
from datetime import date

import flet as ft

import theme as T
from api import ApiError
from components.ui import (
    br_para_iso, confirmar, data_br, date_field, doc_fmt, dropdown, ghost_button, iso_para_br, moeda, num,
    primary_button, text_field, toast,
)

_TIPOS = [("R", "Crédito (a receber)"), ("P", "Débito (a pagar)")]
# Chave "todas" (e não ""): o Dropdown do Flet não seleciona opção de chave vazia.
_SITUACOES = [("todas", "Abertas e pagas"), ("aberta", "Abertas"), ("vencida", "Vencidas"),
              ("paga", "Pagas"), ("cancelada", "Canceladas")]
_ORIGEM = {"MANUAL": "Manual", "NFSE": "NFS-e", "CORA": "Cora", "INFINITEPAY": "InfinitePay",
           "API": "API aberta"}
_SEM_SUBGRUPO = "0"
_NOME_PROV = {"INFINITEPAY": "InfinitePay (Pix ou cartão)", "CORA": "Cora (boleto + Pix)",
              "PICPAY": "PicPay (Pix)"}
_TITULO_COB = {"INFINITEPAY": "Cobrança InfinitePay", "CORA": "Cobrança Cora (boleto + Pix)",
               "PICPAY": "Cobrança PicPay (Pix)"}
_CURTO_PROV = {"INFINITEPAY": "InfinitePay", "CORA": "Cora", "PICPAY": "PicPay"}


def _ultimo_dia(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def _grupo_texto(item) -> str:
    if not item.get("GRUPO"):
        return "—"
    return item["GRUPO"] + (f' › {item["SUBGRUPO"]}' if item.get("SUBGRUPO") else "")


def build_contas(page: ft.Page, state, api, ir_para) -> ft.Control:
    hoje = date.today()
    # Período padrão: do dia 1º deste mês ao fim do mês que vem.
    dia_do_mes_que_vem = date.fromordinal(hoje.replace(day=28).toordinal() + 5)
    fim_padrao = _ultimo_dia(dia_do_mes_que_vem)
    tela = {"tipo": page.session.get("contas_tipo") or "R"}

    def credito() -> bool:
        return tela["tipo"] == "R"

    try:
        emitentes = [e for e in api.get("/emitentes") if e["ATIVO"]]
    except ApiError:
        emitentes = []
    grupos: list = []
    ip = {"ok": None}

    def infinitepay_ok() -> bool:
        """InfinitePay configurada (consultado uma vez por abertura da tela)."""
        if ip["ok"] is None:
            try:
                ip["ok"] = bool(api.get("/infinitepay/status").get("configurado"))
            except ApiError:
                ip["ok"] = False
        return ip["ok"]

    def carregar_grupos():
        try:
            grupos[:] = api.get("/grupos-conta")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)

    def grupos_do_tipo(tipo, so_ativos=True, manter=None):
        return [g for g in grupos if g["TIPO"] in (tipo, "A")
                and (g["ATIVO"] or not so_ativos or g["ID_GRUPO"] == manter)]

    # ------------------------------------------------------------- filtros
    f_tipo = dropdown("Tipo", _TIPOS, value=tela["tipo"], width=200)
    f_ini = date_field(page, "Vencimento de", value=data_br(hoje.replace(day=1)),
                       on_pick=lambda _: carregar())
    f_fim = date_field(page, "até", value=data_br(fim_padrao), on_pick=lambda _: carregar())
    f_sit = dropdown("Situação", _SITUACOES, value="todas", width=180, on_change=lambda _: carregar())
    f_grupo = dropdown("Grupo", [], value="0", width=220, on_change=lambda _: carregar())
    f_texto = text_field("Buscar (descrição, pessoa, grupo)", width=260)
    f_emit = dropdown("Emitente", [("0", "Todos os emitentes")] +
                      [(e["ID_EMITENTE"], e["NOME_FANTASIA"] or e["RAZAO_SOCIAL"]) for e in emitentes],
                      value="0", width=220, on_change=lambda _: carregar())
    for f in (f_ini, f_fim):
        f.on_submit = lambda _: carregar()

    # Campo de uma linha que trata o Enter como "enviar" sem perder o foco (no
    # modo normal o Enter tira o foco, e focus() selecionaria o texto todo).
    f_texto.multiline, f_texto.shift_enter = True, True
    f_texto.min_lines, f_texto.max_lines = 1, 1
    f_texto.on_submit = lambda _: carregar()

    # Seleção para baixa em lote (só contas abertas aparecem com caixa).
    selecionadas: set = set()
    abertas: dict = {}          # ID_CONTA -> item, das contas abertas na lista atual
    chk_todas = ft.Checkbox(value=False, tooltip="Selecionar todas as contas abertas da lista")
    btn_lote = primary_button("Baixar selecionadas", lambda _: baixar_lote(),
                              icon=ft.Icons.DONE_ALL)
    btn_lote.visible = False

    r_aberto = ft.Text("—", size=20, weight=ft.FontWeight.W_700, color=T.INK, font_family=T.MONO)
    r_vencido = ft.Text("—", size=20, weight=ft.FontWeight.W_700, color=T.DANGER, font_family=T.MONO)
    r_pago = ft.Text("—", size=20, weight=ft.FontWeight.W_700, color=T.OK, font_family=T.MONO)
    rotulo_pago = T.section_label("Recebido")
    cabecalho = ft.Container()
    lista = ft.ListView(expand=True, spacing=0)

    def opcoes_filtro_grupo():
        atual = f_grupo.value or "0"
        f_grupo.options = [ft.dropdown.Option(key="0", text="Todos os grupos")] + [
            ft.dropdown.Option(key=str(g["ID_GRUPO"]),
                               text=g["NOME"] + ("" if g["ATIVO"] else " (inativo)"))
            for g in grupos_do_tipo(tela["tipo"], so_ativos=False)
        ]
        validos = {o.key for o in f_grupo.options}
        f_grupo.value = atual if atual in validos else "0"

    def aplicar_tipo():
        """Ajusta rótulos e colunas ao tipo escolhido na combo."""
        f_emit.visible = credito() and len(emitentes) > 1
        rotulo_pago.value = ("Recebido" if credito() else "Pago").upper()
        novo = _cabecalho()
        cabecalho.content, cabecalho.padding, cabecalho.bgcolor = novo.content, novo.padding, novo.bgcolor
        opcoes_filtro_grupo()

    def tipo_mudou(_):
        tela["tipo"] = f_tipo.value or "R"
        page.session.set("contas_tipo", tela["tipo"])
        aplicar_tipo()
        carregar()

    f_tipo.on_change = tipo_mudou

    # ------------------------------------------------------------ ações
    def _post(caminho, **kw):
        try:
            return api.post(caminho, **kw)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return None

    def baixar(item):
        data_pg = date_field(page, "Data do pagamento", value=data_br(hoje), width=180)
        valor_pg = text_field("Valor pago", value=f'{item["VALOR"]:.2f}'.replace(".", ","),
                              width=180, mono=True)

        def faz(_=None):
            iso = br_para_iso(data_pg.value)
            if not iso:
                toast(page, "Data no formato dd/mm/aaaa.", erro=True)
                return
            page.close(dlg)
            if _post(f'/contas/{item["ID_CONTA"]}/baixar',
                     json={"DATA_PAGAMENTO": iso, "VALOR_PAGO": num(valor_pg.value)}):
                toast(page, "Baixa registrada.")
                carregar()

        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            title=T.display("Registrar " + ("recebimento" if item["TIPO"] == "R" else "pagamento"),
                            size=18),
            content=ft.Column(tight=True, spacing=12, controls=[
                ft.Text(f'{item["DESCRICAO"]} · {moeda(item["VALOR"])}', size=13, color=T.MUTED),
                ft.Row([data_pg, valor_pg], spacing=12),
            ]),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                                   style=ft.ButtonStyle(color=T.MUTED)),
                     primary_button("Registrar baixa", faz, icon=ft.Icons.DONE)],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def atualizar_selecao():
        n = len(selecionadas)
        btn_lote.visible = n > 0
        btn_lote.text = f"Baixar selecionadas ({n})"
        chk_todas.value = bool(abertas) and n == len(abertas)
        chk_todas.disabled = not abertas

    def marcar(id_conta, valor):
        (selecionadas.add if valor else selecionadas.discard)(id_conta)
        atualizar_selecao()
        page.update()

    def marcar_todas(_):
        if chk_todas.value:
            selecionadas.update(abertas)
        else:
            selecionadas.clear()
        for linha in lista.controls:
            chk = getattr(linha, "data", None)
            if isinstance(chk, ft.Checkbox):
                chk.value = bool(chk_todas.value)
        atualizar_selecao()
        page.update()

    chk_todas.on_change = marcar_todas

    def baixar_lote():
        itens = [abertas[i] for i in selecionadas if i in abertas]
        if not itens:
            return
        total = sum(float(i["VALOR"] or 0) for i in itens)
        data_pg = date_field(page, "Data do pagamento", value=data_br(hoje), width=180)
        verbo = "recebimento" if credito() else "pagamento"

        def faz(_=None):
            iso = br_para_iso(data_pg.value)
            if not iso:
                toast(page, "Data no formato dd/mm/aaaa.", erro=True)
                return
            page.close(dlg)
            r = _post("/contas/baixar-lote",
                      json={"IDS": [i["ID_CONTA"] for i in itens], "DATA_PAGAMENTO": iso})
            if r is None:
                return
            selecionadas.clear()
            if r["erros"]:
                toast(page, f'{r["baixadas"]} baixada(s); {len(r["erros"])} não: '
                      + "; ".join(e.get("DESCRICAO") or f'#{e["ID_CONTA"]}' for e in r["erros"][:3])
                      + f' ({r["erros"][0]["MOTIVO"]})', erro=True)
            else:
                toast(page, f'{r["baixadas"]} conta(s) baixada(s) · {moeda(r["total"])}.')
            carregar()

        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            title=T.display(f"Registrar {verbo} em lote", size=18),
            content=ft.Column(tight=True, spacing=12, controls=[
                ft.Text(f"{len(itens)} conta(s) selecionada(s) · total {moeda(total)}",
                        size=14, weight=ft.FontWeight.W_600, color=T.INK),
                ft.Text("Cada conta é baixada pelo próprio valor, na data abaixo. Para baixar "
                        "por outro valor, use o botão da linha.", size=12, color=T.MUTED),
                data_pg,
            ]),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                                   style=ft.ButtonStyle(color=T.MUTED)),
                     primary_button("Registrar baixa", faz, icon=ft.Icons.DONE_ALL)],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def estornar(item):
        confirmar(page, "Estornar a baixa? A conta volta a ficar aberta.",
                  lambda: _post(f'/contas/{item["ID_CONTA"]}/estornar') and carregar(),
                  confirmar_label="Estornar", perigo=False)

    def cancelar(item):
        confirmar(page, "Cancelar esta conta? Ela sai dos totais.",
                  lambda: _post(f'/contas/{item["ID_CONTA"]}/cancelar') and carregar(),
                  confirmar_label="Cancelar conta")

    def excluir(item):
        def faz():
            try:
                api.delete(f'/contas/{item["ID_CONTA"]}')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Conta excluída.")
            carregar()

        confirmar(page, "Excluir esta conta lançada à mão?", faz)

    def gerar_nota(item):
        nota = _post(f'/nfse/conta/{item["ID_CONTA"]}')
        if nota:
            page.session.set("abrir_nfse", nota["ID_NFSE"])
            ir_para("/notas")

    def abrir_nota(item):
        page.session.set("abrir_nfse", item["ID_NFSE"])
        ir_para("/notas")

    def provedores() -> dict:
        """Quem pode cobrar (consultado uma vez por abertura da tela)."""
        if "prov" not in ip:
            prov = {}
            if infinitepay_ok():
                prov["INFINITEPAY"] = "InfinitePay (Pix ou cartão)"
            try:
                if api.get("/picpay/status").get("configurado"):
                    prov["PICPAY"] = _NOME_PROV["PICPAY"]
            except ApiError:
                pass
            try:
                if api.get("/cora/status").get("autorizado"):
                    prov["CORA"] = "Cora (boleto + Pix)"
            except ApiError:
                pass
            ip["prov"] = prov
        return ip["prov"]

    def whatsapp_ok() -> bool:
        if "wa" not in ip:
            try:
                ip["wa"] = bool(api.get("/whatsapp/status").get("conectado"))
            except ApiError:
                ip["wa"] = False
        return ip["wa"]

    def cobrar(item, ao_salvar=False):
        """Diálogo da cobrança (InfinitePay, PicPay ou Cora). "Emitir a NFS-e ao
        receber" vem desmarcado e só vale com o emitente e a descrição
        confirmados; aí a nota sai sozinha quando o cliente paga (valor pago,
        competência = data do pagamento)."""
        prov = provedores()
        tem_link = bool(item.get("LINK_PAGAMENTO"))
        origem_atual = item.get("COBRANCA_ORIGEM") if tem_link else None
        if not prov and not origem_atual:
            toast(page, "Nenhum meio de cobrança configurado (Integrações).", erro=True)
            return
        tem_cliente = bool(item.get("ID_CLIENTE"))
        ja_tem_nota = bool(item.get("ID_NFSE")) and item.get("STATUS_NFSE") == 1
        padrao = next((e for e in emitentes if e.get("PADRAO")), emitentes[0] if emitentes else None)
        id_emit = item.get("ID_EMITENTE") or (padrao["ID_EMITENTE"] if padrao else None)
        emit_atual = next((e for e in emitentes if e["ID_EMITENTE"] == id_emit), padrao)
        # Já configurada antes nesta cobrança: volta como estava (já confirmada).
        ja_marcado = tem_link and (item.get("EMITIR_AO_RECEBER") or 0) in (1, 2, 4)

        opcoes_prov = ([(origem_atual, _NOME_PROV.get(origem_atual, origem_atual))]
                       if origem_atual else list(prov.items()))
        r_prov = ft.RadioGroup(
            value=opcoes_prov[0][0],
            content=ft.Row([ft.Radio(value=k, label=v, active_color=T.PRIMARY,
                                     label_style=ft.TextStyle(color=T.INK, size=13))
                            for k, v in opcoes_prov], wrap=True, spacing=16),
        )
        r_prov.disabled = bool(origem_atual)
        aviso_prov = ft.Text("", size=12, color=T.MUTED)

        chk = ft.Checkbox(label="Emitir a NFS-e assim que o título for pago",
                          value=ja_marcado and tem_cliente and not ja_tem_nota,
                          disabled=not tem_cliente or ja_tem_nota, active_color=T.PRIMARY,
                          label_style=ft.TextStyle(color=T.INK, size=14, weight=ft.FontWeight.W_600))
        d_emit = dropdown("Emitente da nota *",
                          [(e["ID_EMITENTE"], e["NOME_FANTASIA"] or e["RAZAO_SOCIAL"]) for e in emitentes],
                          value=str(id_emit or ""), width=440)
        d_desc = text_field("Descrição dos serviços *", width=440, multiline=True, min_lines=3,
                            max_length=2000, uppercase=True,
                            value=(item.get("DESCRICAO_NFSE")
                                   or (emit_atual or {}).get("DESCRICAO_SERVICO")
                                   or (item.get("DESCRICAO") or "").upper()))
        c_emit = ft.Checkbox(value=ja_marcado, active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                             label_style=ft.TextStyle(color=T.INK, size=13))
        c_desc = ft.Checkbox(label="Confirmo a descrição dos serviços", value=ja_marcado,
                             active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                             label_style=ft.TextStyle(color=T.INK, size=13))
        explica = ft.Text("A nota sai no valor pago, com competência na data do pagamento.",
                          size=12, color=T.MUTED)
        if not tem_cliente:
            explica = ft.Text("Sem cliente cadastrado na conta: a nota não pode sair sozinha. "
                              "Edite a conta e escolha o cliente para usar esta opção.",
                              size=12, color=T.ACCENT)
        elif ja_tem_nota:
            explica = ft.Text("Esta conta já tem NFS-e autorizada.", size=12, color=T.MUTED)
        bloco_nf = ft.Column([d_emit, d_desc, c_emit, c_desc], spacing=8)

        fone = item.get("TELEFONE_CLIENTE") or ""
        chk_wa = ft.Checkbox(
            label=f"Enviar a cobrança por WhatsApp para {fone}" if fone else
            "Enviar por WhatsApp (cliente sem telefone: informe no envio)",
            value=bool(fone), active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
            label_style=ft.TextStyle(color=T.INK, size=13), visible=whatsapp_ok() and not tem_link)
        erro = ft.Text("", size=12, color=T.DANGER, visible=False)
        btn_ok = primary_button("Salvar opções" if tem_link else "Gerar cobrança",
                                lambda _: gerar(), icon=ft.Icons.QR_CODE_2)

        def nome_emit():
            e = next((x for x in emitentes if str(x["ID_EMITENTE"]) == d_emit.value), None)
            return (e["NOME_FANTASIA"] or e["RAZAO_SOCIAL"]) if e else "—"

        def ajustar(_=None):
            bloco_nf.visible = bool(chk.value)
            c_emit.label = f"Confirmo o emitente: {nome_emit()}"
            btn_ok.disabled = bool(chk.value) and not (c_emit.value and c_desc.value)
            aviso_prov.value = {
                "CORA": "Boleto registrado com QR Code Pix; o cliente recebe uma página de "
                        "pagamento. Mínimo R$ 5,00.",
                "PICPAY": "Pix pelo PicPay; o cliente recebe uma página de pagamento com QR Code "
                          "e copia e cola (o código é renovado sozinho se expirar).",
            }.get(r_prov.value, "Link de pagamento da InfinitePay (Pix ou cartão).")
            if d_emit.page:
                page.update()

        def emit_mudou(_):
            # Descrição ainda é a padrão do emitente anterior? Troca pela do novo.
            novo = next((e for e in emitentes if str(e["ID_EMITENTE"]) == d_emit.value), None)
            antigo = next((e for e in emitentes if e["ID_EMITENTE"] == ajustes["emit"]), None)
            if novo and (not d_desc.value or (antigo and d_desc.value ==
                                              (antigo.get("DESCRICAO_SERVICO") or "").upper())):
                d_desc.value = (novo.get("DESCRICAO_SERVICO") or d_desc.value or "").upper()
            ajustes["emit"] = novo["ID_EMITENTE"] if novo else None
            c_emit.value = False   # emitente trocado: confirmar de novo
            ajustar()

        def desc_mudou(_):
            c_desc.value = False
            ajustar()

        ajustes = {"emit": id_emit}
        chk.on_change = ajustar
        c_emit.on_change = ajustar
        c_desc.on_change = ajustar
        r_prov.on_change = ajustar
        d_emit.on_change = emit_mudou
        d_desc.on_change = desc_mudou
        ajustar()

        def gerar():
            if chk.value and not (c_emit.value and c_desc.value):
                erro.value, erro.visible = "Confirme o emitente e a descrição.", True
                page.update()
                return
            corpo = {"EMITIR_NFSE": bool(chk.value),
                     "ID_EMITENTE": int(d_emit.value) if d_emit.value else None,
                     "DESCRICAO_SERVICO": (d_desc.value or "").strip(),
                     "EMITENTE_CONFIRMADO": bool(c_emit.value),
                     "DESCRICAO_CONFIRMADA": bool(c_desc.value)}
            rota = {"CORA": "/cora/cobranca", "PICPAY": "/picpay/cobranca"}.get(
                r_prov.value, "/infinitepay/cobranca")
            btn_ok.disabled = True
            page.update()
            try:
                r = api.post(f'{rota}/{item["ID_CONTA"]}', json=corpo, timeout=60)
            except ApiError as ex:
                erro.value, erro.visible = ex.detail, True
                btn_ok.disabled = False
                page.update()
                return
            page.close(dlg)
            carregar()
            atualizado = {**item, "LINK_PAGAMENTO": r["url"], "COBRANCA_ORIGEM": r_prov.value,
                          "LINHA_DIGITAVEL": r.get("linha_digitavel"), "BOLETO_URL": r.get("boleto_url"),
                          "EMITIR_AO_RECEBER": 1 if chk.value else 0}
            if chk_wa.visible and chk_wa.value:
                if fone:
                    try:
                        env = api.post(f'/whatsapp/cobranca/{item["ID_CONTA"]}', json={}, timeout=40)
                        toast(page, f'Cobrança enviada por WhatsApp para +{env["numero"]}.')
                    except ApiError as ex:
                        toast(page, f"Cobrança gerada, mas o WhatsApp falhou: {ex.detail}", erro=True)
                else:
                    enviar_whatsapp(atualizado)
                    return
            mostrar_link(atualizado, r["url"], r.get("webhook_ok", True), emite=bool(chk.value))

        linhas = [
            ft.Text(f'{item.get("PESSOA") or ""} · {moeda(item["VALOR"])}', size=13, color=T.INK),
            ft.Text(item.get("DESCRICAO") or "", size=12, color=T.MUTED),
            ft.Divider(height=1, color=T.LINE),
            T.section_label("Cobrar por"), r_prov, aviso_prov,
            ft.Divider(height=1, color=T.LINE),
            chk, explica, bloco_nf, chk_wa, erro,
        ]
        if not emitentes:
            d_emit.visible = False
        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            title=T.display("Opções da cobrança" if tem_link else
                            ("Gerar cobrança?" if ao_salvar else "Gerar cobrança"), size=18),
            content=ft.Container(width=460, content=ft.Column(tight=True, spacing=10,
                                                              scroll=ft.ScrollMode.AUTO, controls=linhas)),
            actions=[
                ft.TextButton("Agora não" if ao_salvar else "Cancelar",
                              on_click=lambda _: page.close(dlg), style=ft.ButtonStyle(color=T.MUTED)),
                btn_ok,
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def mostrar_link(item, url, webhook_ok=True, emite=None):
        origem = item.get("COBRANCA_ORIGEM") or "INFINITEPAY"
        cora = origem == "CORA"
        consulta = origem in ("CORA", "PICPAY")   # tem "Consultar pagamento"

        def copiar(_):
            page.set_clipboard(url)
            toast(page, "Link copiado.")

        if emite is None:
            emite = (item.get("EMITIR_AO_RECEBER") or 0) in (1, 2)
        avisos = [ft.Text("Envie o link ao cliente. Quando ele pagar, o pagamento volta sozinho, a "
                          "conta é baixada" +
                          (" e a NFS-e é emitida no valor pago." if emite else "."),
                          size=12, color=T.MUTED)]
        if not webhook_ok:
            avisos = [ft.Text("O aviso automático de pagamento não está ativo no servidor: dê a "
                              "baixa à mão" + (f' ou use "Consultar pagamento no {_CURTO_PROV[origem]}".'
                                               if consulta else " quando receber."),
                              size=12, color=T.DANGER)]
        extras = []
        if cora and item.get("LINHA_DIGITAVEL"):
            extras = [T.section_label("Linha digitável do boleto"),
                      ft.Text(item["LINHA_DIGITAVEL"], font_family=T.MONO, size=12, color=T.INK,
                              selectable=True)]
        acoes = [ft.TextButton("Abrir", icon=ft.Icons.OPEN_IN_NEW, style=ft.ButtonStyle(color=T.INK),
                               on_click=lambda _: page.launch_url(url))]
        if whatsapp_ok():
            acoes.append(ft.TextButton("WhatsApp", icon=ft.Icons.CHAT_OUTLINED,
                                       style=ft.ButtonStyle(color=T.INK),
                                       on_click=lambda _: (page.close(dlg), enviar_whatsapp(item))))
        acoes += [primary_button("Copiar link", copiar, icon=ft.Icons.CONTENT_COPY),
                  ft.TextButton("Fechar", on_click=lambda _: page.close(dlg),
                                style=ft.ButtonStyle(color=T.MUTED))]
        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            title=T.display(_TITULO_COB.get(origem, "Cobrança"), size=18),
            content=ft.Container(width=460, content=ft.Column(tight=True, spacing=10, controls=[
                ft.Text(f'{item.get("PESSOA") or ""} · {moeda(item["VALOR"])}', size=13, color=T.INK),
                ft.Container(
                    bgcolor=T.SURFACE_ALT, border_radius=8, padding=10,
                    content=ft.Text(url, font_family=T.MONO, size=12, color=T.INK, selectable=True),
                ),
                *extras,
                *avisos,
            ])),
            actions=acoes,
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def enviar_whatsapp(item):
        """Revisa telefone e mensagem e envia a cobrança pelo WhatsApp."""
        try:
            p = api.get(f'/whatsapp/cobranca/{item["ID_CONTA"]}')
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        f_fone = text_field("WhatsApp do cliente (DDD + número) *", value=p.get("telefone") or "",
                            width=280, mono=True, max_length=20)
        f_msg = text_field("Mensagem", value=p["mensagem"], multiline=True, min_lines=8,
                           max_length=4000, width=460)
        aviso = ft.Text(f'Já enviada em {p["enviado_em"]}.' if p.get("enviado_em") else "",
                        size=12, color=T.ACCENT, visible=bool(p.get("enviado_em")))
        erro = ft.Text("", size=12, color=T.DANGER, visible=False)
        btn = primary_button("Enviar", lambda _: faz(), icon=ft.Icons.SEND)

        def faz():
            if not (f_fone.value or "").strip():
                erro.value, erro.visible = "Informe o telefone.", True
                page.update()
                return
            btn.disabled = True
            page.update()
            try:
                r = api.post(f'/whatsapp/cobranca/{item["ID_CONTA"]}',
                             json={"TELEFONE": f_fone.value or "", "MENSAGEM": f_msg.value or ""},
                             timeout=40)
            except ApiError as ex:
                erro.value, erro.visible = ex.detail, True
                btn.disabled = False
                page.update()
                return
            page.close(dlg)
            toast(page, f'Cobrança enviada por WhatsApp para +{r["numero"]}.')
            carregar()

        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            title=T.display("Enviar cobrança por WhatsApp", size=18),
            content=ft.Container(width=480, content=ft.Column(tight=True, spacing=10,
                                                              scroll=ft.ScrollMode.AUTO,
                                                              controls=[f_fone, f_msg, aviso, erro])),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                                   style=ft.ButtonStyle(color=T.MUTED)), btn],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    def consultar_pagamento(item):
        """Confere a cobrança no Cora ou no PicPay (quando o aviso não chegou)."""
        picpay = item.get("COBRANCA_ORIGEM") == "PICPAY"
        rota = "/picpay/cobranca" if picpay else "/cora/cobranca"
        try:
            r = api.post(f'{rota}/{item["ID_CONTA"]}/consultar', timeout=40)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        nome = "PicPay" if picpay else "Cora"
        if r.get("pago"):
            toast(page, f"Pago no {nome}: conta baixada" +
                  (" e NFS-e sendo emitida." if r.get("nfse") else "."))
            carregar()
        elif picpay:
            toast(page, "Pix ainda não pago no PicPay.")
        else:
            situacao = {"OPEN": "em aberto", "LATE": "vencido", "CANCELLED": "cancelado",
                        "IN_PAYMENT": "em processamento"}.get(r.get("status"), r.get("status") or "?")
            toast(page, f"Boleto ainda não pago no Cora ({situacao}).")

    # ------------------------------------------------------------ editor
    def editar(item=None):
        item = item or {}
        editavel = not item or item.get("STATUS") == 0
        clientes: dict = {}

        d_tipo = dropdown("Tipo *", _TIPOS, value=item.get("TIPO") or tela["tipo"], width=200)
        d_tipo.disabled = bool(item)  # o tipo de uma conta salva não muda
        busca_cli = text_field("Buscar cliente", width=200)
        cliente = dropdown("Cliente *", [], width=300)
        pessoa = text_field("", value=item.get("NOME_PESSOA") or "", width=300, uppercase=True,
                            max_length=150)
        doc = text_field("CNPJ / CPF", value=doc_fmt(item.get("DOC_PESSOA")), width=200, mono=True,
                         max_length=18)
        descricao = text_field("Descrição *", value=item.get("DESCRICAO") or "", width=512,
                               max_length=255)
        grupo = dropdown("Grupo de contas *", [], width=250)
        subgrupo = dropdown("Subgrupo (opcional)", [], width=250)
        venc = date_field(page, "Vencimento *",
                          value=iso_para_br(item.get("DATA_VENCIMENTO")) or data_br(hoje))
        valor = text_field("Valor *", value=(f'{item["VALOR"]:.2f}'.replace(".", ",")
                                             if item.get("VALOR") else ""), width=150, mono=True)
        emit = dropdown("Emitente", [("0", "—")] + [(e["ID_EMITENTE"], e["NOME_FANTASIA"] or e["RAZAO_SOCIAL"])
                                                   for e in emitentes],
                        value=str(item.get("ID_EMITENTE") or 0), width=250)
        obs = text_field("Observação", value=item.get("OBSERVACAO") or "", width=512, multiline=True,
                         min_lines=2, max_length=1000)
        erro = ft.Text("", size=12, color=T.DANGER, visible=False)
        sem_grupos = ft.Text("", size=12, color=T.ACCENT, visible=False)
        linha_cliente = ft.Row([busca_cli, cliente], spacing=12)

        def carregar_clientes(texto="", manter=None):
            try:
                r = api.get("/clientes", params={"texto": texto, "pagina": 1})
            except ApiError:
                return
            itens = r["itens"]
            if manter and str(manter["ID_CLIENTE"]) not in {str(i["ID_CLIENTE"]) for i in itens}:
                itens = [manter] + itens
            clientes.clear()
            clientes.update({str(i["ID_CLIENTE"]): i for i in itens})
            cliente.options = [ft.dropdown.Option(
                key=str(i["ID_CLIENTE"]), text=f'{i["RAZAO_SOCIAL"]} ({doc_fmt(i["CNPJ"]) or "s/ doc"})')
                for i in itens]
            if cliente.value and cliente.value not in clientes:
                cliente.value = None
            if texto and len(itens) == 1:
                cliente.value = next(iter(clientes))
            if cliente.page:
                cliente.update()

        def opcoes_subgrupo(manter=None):
            g = next((x for x in grupos if str(x["ID_GRUPO"]) == (grupo.value or "")), None)
            subs = [s for s in (g["SUBGRUPOS"] if g else [])
                    if s["ATIVO"] or s["ID_SUBGRUPO"] == manter]
            subgrupo.options = [ft.dropdown.Option(key=_SEM_SUBGRUPO, text="— sem subgrupo —")] + [
                ft.dropdown.Option(key=str(s["ID_SUBGRUPO"]),
                                   text=s["NOME"] + ("" if s["ATIVO"] else " (inativo)"))
                for s in subs
            ]
            if (subgrupo.value or _SEM_SUBGRUPO) not in {o.key for o in subgrupo.options}:
                subgrupo.value = _SEM_SUBGRUPO
            subgrupo.disabled = not editavel or not subs

        def opcoes_grupo(manter=None):
            lista_g = grupos_do_tipo(d_tipo.value, manter=manter)
            grupo.options = [ft.dropdown.Option(
                key=str(g["ID_GRUPO"]), text=g["NOME"] + ("" if g["ATIVO"] else " (inativo)"))
                for g in lista_g]
            if (grupo.value or "") not in {o.key for o in grupo.options}:
                grupo.value = None
            sem_grupos.visible = not lista_g
            sem_grupos.value = ("Nenhum grupo de contas para " +
                                ("crédito" if d_tipo.value == "R" else "débito") +
                                ". Cadastre em Cadastros › Grupos de contas.")
            opcoes_subgrupo()

        def ajustar_tipo():
            cred = d_tipo.value == "R"
            linha_cliente.visible = cred
            pessoa.label = "Nome (se não for cliente)" if cred else "Fornecedor *"
            emit.visible = cred and len(emitentes) > 1
            dlg.title = T.display(("Editar conta" if item else "Nova conta") +
                                  (" de crédito" if cred else " de débito"), size=18)

        def tipo_dialogo_mudou(_):
            ajustar_tipo()
            opcoes_grupo()
            page.update()

        def grupo_mudou(_):
            subgrupo.value = _SEM_SUBGRUPO
            opcoes_subgrupo()
            page.update()

        d_tipo.on_change = tipo_dialogo_mudou
        grupo.on_change = grupo_mudou
        busca_cli.on_change = lambda _: carregar_clientes(busca_cli.value or "")

        manter_cli = ({"ID_CLIENTE": item["ID_CLIENTE"], "RAZAO_SOCIAL": item.get("PESSOA") or "",
                       "CNPJ": item.get("DOC_PESSOA")} if item.get("ID_CLIENTE") else None)
        carregar_clientes("", manter_cli)
        cliente.value = str(item["ID_CLIENTE"]) if item.get("ID_CLIENTE") else None
        grupo.value = str(item["ID_GRUPO"]) if item.get("ID_GRUPO") else None
        subgrupo.value = str(item["ID_SUBGRUPO"]) if item.get("ID_SUBGRUPO") else _SEM_SUBGRUPO
        opcoes_grupo(manter=item.get("ID_GRUPO"))
        opcoes_subgrupo(manter=item.get("ID_SUBGRUPO"))

        for c in (busca_cli, cliente, pessoa, doc, descricao, grupo, venc, valor, emit, obs):
            c.disabled = not editavel

        def limpar():
            """Zera o formulário (mantém o tipo) para lançar a próxima conta."""
            for c in (busca_cli, pessoa, doc, descricao, valor, obs):
                c.value = ""
            venc.value = data_br(hoje)
            emit.value = "0"
            cliente.value = grupo.value = None
            subgrupo.value = _SEM_SUBGRUPO
            erro.visible = False
            carregar_clientes("")
            opcoes_grupo()
            page.update()
            (busca_cli if d_tipo.value == "R" else pessoa).focus()

        def salvar(_=None):
            iso = br_para_iso(venc.value)
            if not iso:
                erro.value, erro.visible = "Vencimento no formato dd/mm/aaaa.", True
                page.update()
                return
            cred = d_tipo.value == "R"
            corpo = {
                "ID_CONTA": item.get("ID_CONTA") or 0,
                "TIPO": d_tipo.value,
                "ID_EMITENTE": (int(emit.value or 0) or None) if cred else None,
                "ID_CLIENTE": int(cliente.value) if cred and cliente.value else None,
                "NOME_PESSOA": (pessoa.value or "").strip() or None,
                "DOC_PESSOA": (doc.value or "").strip() or None,
                "DESCRICAO": (descricao.value or "").strip(),
                "ID_GRUPO": int(grupo.value) if grupo.value else None,
                "ID_SUBGRUPO": (int(subgrupo.value) or None) if subgrupo.value else None,
                "DATA_VENCIMENTO": iso,
                "VALOR": num(valor.value),
                "OBSERVACAO": (obs.value or "").strip() or None,
            }
            try:
                salva = api.post("/contas", json=corpo)
            except ApiError as ex:
                erro.value, erro.visible = ex.detail, True
                page.update()
                return
            if item:
                page.close(dlg)     # edição: fecha
            else:
                limpar()            # lançamento novo: continua aberto para o próximo
            toast(page, "Conta salva.")
            if d_tipo.value != tela["tipo"]:
                # Lançou do outro tipo: a tela passa a mostrar esse tipo.
                f_tipo.value = d_tipo.value
                tipo_mudou(None)
            else:
                carregar()
            # Crédito novo, em aberto e com cliente: oferece a cobrança.
            if (not item and cred and salva and salva.get("ID_CLIENTE")
                    and salva.get("STATUS") == 0 and provedores()):
                cobrar(salva, ao_salvar=True)

        linhas = [d_tipo, linha_cliente, ft.Row([pessoa, doc], spacing=12), descricao,
                  ft.Row([grupo, subgrupo], spacing=12), sem_grupos,
                  ft.Row([venc, valor], spacing=12), emit, obs]
        if item.get("ORIGEM") == "API":
            linhas.append(ft.Text("Lançada por uma integração (API aberta).", size=12, color=T.MUTED))
        elif item.get("ORIGEM") and item["ORIGEM"] != "MANUAL":
            linhas.append(ft.Text(f'Lançada automaticamente ({_ORIGEM.get(item["ORIGEM"], item["ORIGEM"])}).',
                                  size=12, color=T.MUTED))
        if not editavel:
            linhas.append(ft.Text("Conta paga ou cancelada: só leitura. Estorne a baixa para editar.",
                                  size=12, color=T.MUTED))
        linhas.append(erro)

        # Conta nova fica aberta após salvar, então o botão é "Fechar".
        acoes = [ft.TextButton("Cancelar" if item and editavel else "Fechar",
                               on_click=lambda _: page.close(dlg), style=ft.ButtonStyle(color=T.MUTED))]
        if editavel:
            acoes.append(primary_button("Salvar", salvar, icon=ft.Icons.SAVE_OUTLINED))
        dlg = ft.AlertDialog(
            modal=True, bgcolor=T.SURFACE,
            content=ft.Container(width=530, content=ft.Column(tight=True, spacing=12,
                                                              scroll=ft.ScrollMode.AUTO,
                                                              controls=linhas)),
            actions=acoes,
            actions_alignment=ft.MainAxisAlignment.END,
        )
        ajustar_tipo()
        page.open(dlg)

    # ------------------------------------------------------------ tabela
    def _cabecalho():
        def h(t, **kw):
            return ft.Text(t, size=11, weight=ft.FontWeight.W_700, color=T.MUTED, **kw)

        return ft.Container(
            padding=ft.padding.symmetric(horizontal=14, vertical=8),
            bgcolor=T.SURFACE_ALT,
            content=ft.Row(spacing=12, controls=[
                ft.Container(chk_todas, width=32),
                ft.Container(h("VENCIMENTO"), width=100),
                ft.Container(h("CLIENTE" if credito() else "FORNECEDOR"), expand=True),
                ft.Container(h("GRUPO / ORIGEM"), width=170),
                ft.Container(h("VALOR", text_align=ft.TextAlign.RIGHT), width=120),
                ft.Container(h("SITUAÇÃO"), width=110),
                ft.Container(width=290),
            ]),
        )

    def _cor_status(item):
        if item["VENCIDA"]:
            return T.DANGER
        return {0: T.ACCENT, 1: T.OK, 2: T.MUTED}.get(item["STATUS"], T.MUTED)

    def _linha(item):
        receber = item["TIPO"] == "R"
        acoes = []

        def botao(texto, icone, acao, cor=None):
            acoes.append(ft.TextButton(texto, icon=icone, on_click=lambda _, i=item: acao(i),
                                       style=ft.ButtonStyle(color=cor or T.INK,
                                                            icon_color=cor or T.MUTED)))

        if item["STATUS"] == 0:
            botao("Receber" if receber else "Pagar", ft.Icons.DONE, baixar, T.PRIMARY)
        if receber and item["STATUS"] != 2:
            if item["ID_NFSE"] and item["STATUS_NFSE"] != 3:
                botao("Abrir nota", ft.Icons.OPEN_IN_NEW, abrir_nota)
            elif item["ID_CLIENTE"]:
                botao("Gerar nota de serviço", ft.Icons.RECEIPT_LONG_OUTLINED, gerar_nota)

        menu = []
        if receber and item["STATUS"] == 0:
            if item.get("LINK_PAGAMENTO"):
                origem_cob = item.get("COBRANCA_ORIGEM") or "INFINITEPAY"
                nome_cob = _CURTO_PROV.get(origem_cob, origem_cob)
                menu.append(ft.PopupMenuItem(
                    text="Ver link InfinitePay" if origem_cob == "INFINITEPAY"
                    else f"Ver cobrança ({nome_cob})",
                    icon=ft.Icons.LINK,
                    on_click=lambda _, i=item: mostrar_link(i, i["LINK_PAGAMENTO"])))
                menu.append(ft.PopupMenuItem(text="Enviar cobrança por WhatsApp",
                                             icon=ft.Icons.CHAT_OUTLINED,
                                             on_click=lambda _, i=item: enviar_whatsapp(i)))
                if origem_cob in ("CORA", "PICPAY"):
                    menu.append(ft.PopupMenuItem(text=f"Consultar pagamento no {nome_cob}",
                                                 icon=ft.Icons.SYNC,
                                                 on_click=lambda _, i=item: consultar_pagamento(i)))
                menu.append(ft.PopupMenuItem(text="Opções da cobrança (NFS-e)", icon=ft.Icons.TUNE,
                                             on_click=lambda _, i=item: cobrar(i)))
            else:
                menu.append(ft.PopupMenuItem(text="Gerar cobrança (InfinitePay, PicPay ou Cora)",
                                             icon=ft.Icons.QR_CODE_2,
                                             on_click=lambda _, i=item: cobrar(i)))
        if item["STATUS"] == 1 and item["ORIGEM"] not in ("CORA", "INFINITEPAY"):
            menu.append(ft.PopupMenuItem(text="Estornar baixa", icon=ft.Icons.UNDO,
                                         on_click=lambda _, i=item: estornar(i)))
        if item["STATUS"] != 2:
            menu.append(ft.PopupMenuItem(text="Cancelar conta", icon=ft.Icons.BLOCK,
                                         on_click=lambda _, i=item: cancelar(i)))
        if item["ORIGEM"] in ("MANUAL", "API") and item["STATUS"] != 1 and not item["ID_NFSE"]:
            menu.append(ft.PopupMenuItem(text="Excluir", icon=ft.Icons.DELETE_OUTLINE,
                                         on_click=lambda _, i=item: excluir(i)))
        if menu:
            acoes.append(ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, icon_color=T.MUTED,
                                            bgcolor=T.SURFACE_ALT, items=menu, tooltip="Mais ações"))

        sub = item["DESCRICAO"]
        if item.get("NUMERO_NFSE"):
            sub = f'{sub}  ·  NFS-e {item["NUMERO_NFSE"]}'
        if item.get("LINK_PAGAMENTO") and item["STATUS"] == 0:
            sub += "  ·  cobrança " + _CURTO_PROV.get(item.get("COBRANCA_ORIGEM") or "INFINITEPAY",
                                                      item.get("COBRANCA_ORIGEM"))
            if item.get("WHATSAPP_ENVIADO_EM"):
                sub += f' (WhatsApp {item["WHATSAPP_ENVIADO_EM"][:5]})'
        auto = item.get("EMITIR_AO_RECEBER") or 0
        aviso_nf = None
        if (auto == 1 and item["STATUS"] == 0) or (auto == 2 and item["STATUS"] != 2):
            aviso_nf = ft.Text("NFS-e sai ao receber" if auto == 1 else "Emitindo NFS-e…",
                               size=11, color=T.ACCENT)
        elif auto == 4:
            aviso_nf = ft.Text("NFS-e automática falhou — abra a nota e emita: " +
                               (item.get("NFSE_AUTO_MSG") or ""), size=11, color=T.DANGER,
                               max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                               tooltip=item.get("NFSE_AUTO_MSG") or None)
        pagto = ""
        if item["STATUS"] == 1 and item.get("DATA_PAGAMENTO"):
            pagto = f'pago {iso_para_br(item["DATA_PAGAMENTO"])}'

        chk = None
        if item["STATUS"] == 0:
            chk = ft.Checkbox(value=item["ID_CONTA"] in selecionadas,
                              on_change=lambda e, i=item["ID_CONTA"]: marcar(i, e.control.value))

        return ft.Container(
            data=chk,
            padding=ft.padding.symmetric(horizontal=14, vertical=8),
            border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
            on_click=lambda _, i=item: editar(i),
            content=ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                ft.Container(chk, width=32),
                ft.Container(T.mono(iso_para_br(item["DATA_VENCIMENTO"]), 12,
                                    T.DANGER if item["VENCIDA"] else T.MUTED), width=100),
                ft.Column(spacing=1, expand=True, controls=[
                    ft.Text(item["PESSOA"] or "—", size=14, weight=ft.FontWeight.W_600, color=T.INK,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(sub, size=12, color=T.MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    *([aviso_nf] if aviso_nf else []),
                ]),
                ft.Container(ft.Column(spacing=1, controls=[
                    ft.Text(_grupo_texto(item), size=12, color=T.INK, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, tooltip=_grupo_texto(item)),
                    ft.Text(_ORIGEM.get(item["ORIGEM"], item["ORIGEM"]), size=11, color=T.MUTED),
                ]), width=170),
                ft.Container(ft.Column(spacing=1, horizontal_alignment=ft.CrossAxisAlignment.END, controls=[
                    ft.Text(moeda(item["VALOR"]), font_family=T.MONO, size=14, color=T.INK),
                    ft.Text(pagto, size=11, color=T.MUTED),
                ]), width=120, alignment=ft.alignment.center_right),
                ft.Container(T.pill(item["STATUS_TEXTO"], _cor_status(item)), width=110),
                # Container de largura fixa: a Row com wrap não tem filho com expand.
                ft.Container(ft.Row(acoes, spacing=0, alignment=ft.MainAxisAlignment.END, wrap=True),
                             width=290),
            ]),
        )

    def carregar(_=None):
        ini, fim = br_para_iso(f_ini.value), br_para_iso(f_fim.value)
        if not ini or not fim:
            toast(page, "Datas no formato dd/mm/aaaa.", erro=True)
            return
        try:
            r = api.get("/contas", params={"tipo": tela["tipo"], "inicio": ini, "fim": fim,
                                           "situacao": "" if f_sit.value == "todas" else (f_sit.value or ""),
                                           "texto": f_texto.value or "",
                                           "id_grupo": int(f_grupo.value or 0),
                                           "id_emitente": int(f_emit.value or 0) if credito() else 0})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        abertas.clear()
        abertas.update({i["ID_CONTA"]: i for i in r["itens"] if i["STATUS"] == 0})
        selecionadas.intersection_update(abertas)   # some o que saiu da lista ou foi baixado
        atualizar_selecao()
        r_aberto.value = moeda(r["total_aberto"])
        r_vencido.value = moeda(r["total_vencido"])
        r_pago.value = moeda(r["total_pago"])
        lista.controls = [_linha(i) for i in r["itens"]] or [
            ft.Container(padding=30, content=ft.Text(
                ("Nenhuma conta de crédito no período. Elas aparecem ao autorizar NFS-e, ao "
                 "baixar o extrato do banco ou em \"Nova conta\"." if credito() else
                 "Nenhuma conta de débito no período. Lance em \"Nova conta\" ou baixe o extrato "
                 "do Cora em Recebimentos (as saídas entram aqui)."),
                color=T.MUTED, size=13))
        ]
        page.update()

    def bloco(rotulo, valor):
        rot = rotulo if isinstance(rotulo, ft.Control) else T.section_label(rotulo)
        return ft.Column(spacing=0, tight=True, controls=[rot, valor])

    # Filtros quebram linha à esquerda; totais fixos à direita. (Row com
    # wrap=True não aceita filho com expand: vira caixa cinza no navegador.)
    filtros = T.card(ft.Row(
        spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(
                wrap=True, expand=True, spacing=12, run_spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    f_tipo, f_ini, f_fim, f_sit, f_grupo, f_emit, f_texto,
                    ghost_button("Filtrar", lambda _: carregar(), icon=ft.Icons.FILTER_ALT_OUTLINED),
                    primary_button("Nova conta", lambda _: editar(), icon=ft.Icons.ADD),
                    btn_lote,
                ],
            ),
            bloco("Em aberto", r_aberto),
            ft.Container(width=8),
            bloco("Vencido", r_vencido),
            ft.Container(width=8),
            bloco(rotulo_pago, r_pago),
        ],
    ))

    tabela = ft.Container(
        expand=True,
        bgcolor=T.SURFACE,
        border=ft.border.all(1, T.LINE),
        border_radius=T.RADIUS,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=ft.Column(spacing=0, expand=True, controls=[cabecalho, lista]),
    )

    carregar_grupos()
    aplicar_tipo()
    carregar()
    return ft.Column(expand=True, spacing=12, controls=[filtros, tabela])
