"""Notas de serviço: rascunho, emissão na API Nacional da NFS-e, DANFSe,
XML e cancelamento.

Lista à esquerda (período, status, emitente), editor à direita. Rascunhos e
notas rejeitadas são editáveis; notas autorizadas ficam somente leitura.

- Cada nota escolhe o emitente; o padrão vem selecionado nas notas novas.
- "Salvar e emitir" grava e transmite num clique.
- Rascunhos/rejeitadas têm caixa de seleção na lista: "Emitir selecionadas"
  transmite uma por uma, em sequência, mostrando o resultado de cada.
- Notas geradas pelo sistema (de recebimento bancário ou conta a receber)
  só são emitidas depois de confirmar o emitente e a descrição dos serviços.
"""

from datetime import date

import flet as ft

import theme as T
from api import ApiError
from components.ui import (
    ListPanel, br_para_iso, confirmar, danger_button, data_br, doc_fmt, dropdown,
    ghost_button, iso_para_br, linha, moeda, num, primary_button, text_field, toast,
)
from config import HTTP_TIMEOUT_LONGO

_STATUS = [("-1", "Todos"), ("0", "Rascunho"), ("2", "Rejeitada"), ("1", "Autorizada"),
           ("3", "Cancelada")]


def _nome_emit(e: dict) -> str:
    return e.get("NOME_FANTASIA") or e.get("RAZAO_SOCIAL") or ""


def build_notas(page: ft.Page, state, api) -> ft.Control:
    atual = {"id": 0, "status": 0, "id_recebimento": None, "confirmar": False}
    hoje = date.today()

    # ------------------------------------------------------------- emitentes
    try:
        emitentes = api.get("/emitentes")
    except ApiError as ex:
        toast(page, ex.detail, erro=True)
        emitentes = []
    emit_por_id = {str(e["ID_EMITENTE"]): e for e in emitentes}
    emit_padrao = next((e for e in emitentes if e["PADRAO"]), emitentes[0] if emitentes else None)
    varios_emitentes = sum(1 for e in emitentes if e["ATIVO"]) > 1
    emit_detalhe: dict = {}  # cache dos dados completos (padrões fiscais)

    def detalhe_emitente(id_emit):
        chave = str(id_emit or "")
        if chave and chave not in emit_detalhe:
            try:
                emit_detalhe[chave] = api.get(f"/emitentes/{chave}")
            except ApiError:
                emit_detalhe[chave] = {}
        return emit_detalhe.get(chave, {})

    # ---------------------------------------------------------- filtros lista
    f_ini = text_field("De", value=data_br(hoje.replace(day=1)), width=150, mono=True)
    f_fim = text_field("Até", value=data_br(hoje), width=150, mono=True)
    f_status = dropdown("Status", _STATUS, value="-1", expand=True,
                        on_change=lambda _: carregar_lista())
    f_emit = dropdown("Emitente", [("0", "Todos os emitentes")] +
                      [(e["ID_EMITENTE"], _nome_emit(e)) for e in emitentes],
                      value="0", expand=True, on_change=lambda _: carregar_lista())
    f_emit.visible = len(emitentes) > 1
    f_ini.on_submit = lambda _: carregar_lista()
    f_fim.on_submit = lambda _: carregar_lista()

    # ---------------------------------------------------------------- editor
    n_emit = dropdown("Emitente *", [], expand=2)
    n_busca_cli = text_field("Buscar cliente (razão social ou CNPJ)", expand=2)
    ROTULO_CLIENTE = "Cliente (tomador) *"
    n_cliente = dropdown(ROTULO_CLIENTE, [], expand=3)
    cli_info = ft.Text("", size=12, color=T.MUTED, font_family=T.MONO)
    emit_info = ft.Text("", size=12, color=T.MUTED, font_family=T.MONO)

    n_comp = text_field("Competência *", width=150, mono=True, hint="dd/mm/aaaa")
    n_valor = text_field("Valor do serviço *", width=170, mono=True)
    n_aliq = text_field("Alíquota ISS (%)", width=150, mono=True)
    n_iss = ft.Text("ISS: R$ 0,00", size=13, color=T.MUTED, font_family=T.MONO)
    n_ctrib = text_field("Cód. tributação nacional", width=210, mono=True, max_length=6)
    n_ctrib_mun = text_field("Cód. tributação municipal", width=210, mono=True, max_length=3)
    n_nbs = text_field("Código NBS", width=160, mono=True, max_length=9)
    n_desc = text_field("Descrição do serviço *", expand=1, multiline=True, min_lines=4,
                        max_length=2000)

    # Confirmações das notas geradas pelo sistema
    chk_emit = ft.Checkbox(label="Confirmo o emitente", active_color=T.PRIMARY,
                           check_color=T.ON_PRIMARY, label_style=ft.TextStyle(color=T.INK, size=13))
    chk_desc = ft.Checkbox(label="Confirmo a descrição dos serviços", active_color=T.PRIMARY,
                           check_color=T.ON_PRIMARY, label_style=ft.TextStyle(color=T.INK, size=13))
    cartao_confirma = ft.Container(
        visible=False,
        bgcolor=T.PRIMARY_CONTAINER,
        border=ft.border.all(1, T.PRIMARY),
        border_radius=10,
        padding=12,
        content=ft.Column(spacing=6, controls=[
            ft.Row(spacing=8, controls=[
                ft.Icon(ft.Icons.FACT_CHECK_OUTLINED, color=T.PRIMARY, size=20),
                ft.Text("Nota gerada pelo sistema: confira antes de emitir", size=13,
                        weight=ft.FontWeight.W_700, color=T.INK),
            ]),
            ft.Text("Ela só pode ser emitida depois que você confirmar quem emite e o que "
                    "vai escrito na descrição.", size=12, color=T.MUTED),
            ft.Row([chk_emit, chk_desc], spacing=18, wrap=True),
        ]),
    )

    editaveis = (n_emit, n_busca_cli, n_cliente, n_comp, n_valor, n_aliq, n_ctrib, n_ctrib_mun,
                 n_nbs, n_desc, chk_emit, chk_desc)

    st_pill = ft.Container()
    st_chave = ft.Text("", size=12, color=T.MUTED, font_family=T.MONO, selectable=True)
    st_msg = ft.Text("", size=12, color=T.DANGER, selectable=True)
    progresso = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False, color=T.PRIMARY)

    def recalcular_iss(_=None):
        n_iss.value = f"ISS: {moeda(num(n_valor.value) * num(n_aliq.value) / 100)}"
        if n_iss.page:
            n_iss.update()

    n_valor.on_change = recalcular_iss
    n_aliq.on_change = recalcular_iss

    # ------------------------------------------------------------- emitente
    def opcoes_emitente(manter_id=None):
        """Ativos + o da nota aberta (mesmo inativo, para exibir)."""
        lista = [e for e in emitentes if e["ATIVO"] or str(e["ID_EMITENTE"]) == str(manter_id)]
        n_emit.options = [
            ft.dropdown.Option(key=str(e["ID_EMITENTE"]),
                               text=f'{_nome_emit(e)}  ({doc_fmt(e["CNPJ"])})'
                                    + ("" if e["ATIVO"] else "  · inativo"))
            for e in lista
        ]

    def mostrar_emitente():
        e = emit_por_id.get(n_emit.value or "")
        if not e:
            emit_info.value = ""
        else:
            emit_info.value = "  ·  ".join(p for p in (
                doc_fmt(e["CNPJ"]),
                "PRODUÇÃO RESTRITA (testes)" if e["AMBIENTE_NFSE"] == 2 else "produção",
                "certificado próprio" if e.get("CERT_PROPRIO") else "certificado do servidor",
            ) if p)
        emit_info.visible = bool(emit_info.value)  # vazio não ocupa altura
        chk_emit.label = f"Confirmo o emitente: {_nome_emit(e)}" if e else "Confirmo o emitente"
        if emit_info.page:
            emit_info.update()
            chk_emit.update()

    def aplicar_padroes_emitente(id_emit, anterior=None):
        """Códigos/alíquota do emitente; a descrição só troca se estava vazia
        ou era a descrição padrão do emitente anterior."""
        d = detalhe_emitente(id_emit)
        if not d:
            return
        n_ctrib.value = d.get("COD_TRIB_NACIONAL") or ""
        n_ctrib_mun.value = d.get("COD_TRIB_MUNICIPAL") or ""
        n_nbs.value = d.get("COD_NBS") or ""
        n_aliq.value = f'{d.get("ALIQUOTA_ISS") or 0:.2f}'.replace(".", ",")
        desc_anterior = (detalhe_emitente(anterior).get("DESCRICAO_SERVICO") or "") if anterior else ""
        if not (n_desc.value or "").strip() or (n_desc.value or "").strip() == desc_anterior.strip():
            n_desc.value = d.get("DESCRICAO_SERVICO") or ""
        recalcular_iss()

    def emitente_mudou(_):
        anterior = atual.get("emit_anterior")
        aplicar_padroes_emitente(n_emit.value, anterior)
        atual["emit_anterior"] = n_emit.value
        chk_emit.value = False  # confirmar de novo o emitente escolhido
        mostrar_emitente()
        page.update()

    n_emit.on_change = emitente_mudou

    # ------------------------------------------------------------- clientes
    clientes_cache: dict = {}

    def mostrar_cliente():
        c = clientes_cache.get(n_cliente.value)
        if not c:
            cli_info.value = ""
        else:
            cli_info.value = "  ·  ".join(
                p for p in (doc_fmt(c["CNPJ"]) or "sem documento",
                            "/".join(q for q in (c["MUNICIPIO"], c["UF"]) if q)) if p
            )
        cli_info.visible = bool(cli_info.value)  # vazio não ocupa altura
        if cli_info.page:
            cli_info.update()

    def buscar_clientes(texto="", manter=None):
        try:
            r = api.get("/clientes", params={"texto": texto, "pagina": 1})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        itens = r["itens"]
        if manter and str(manter["ID_CLIENTE"]) not in {str(i["ID_CLIENTE"]) for i in itens}:
            itens = [manter] + itens
        clientes_cache.clear()
        clientes_cache.update({str(i["ID_CLIENTE"]): i for i in itens})
        n_cliente.options = [
            ft.dropdown.Option(key=str(i["ID_CLIENTE"]),
                               text=f'{i["RAZAO_SOCIAL"]}  ({doc_fmt(i["CNPJ"]) or "s/ doc"})')
            for i in itens
        ]

        # Sinaliza na combo o resultado do filtro digitado.
        filtrando = bool((texto or "").strip())
        qtd = len(itens)
        if n_cliente.value and n_cliente.value not in clientes_cache:
            n_cliente.value = None  # seleção anterior não está mais entre os filtrados
        if not filtrando:
            n_cliente.label = ROTULO_CLIENTE
            n_cliente.border_color = T.FIELD_BORDER
            n_cliente.hint_text = None
        elif qtd == 0:
            n_cliente.label = f"{ROTULO_CLIENTE}  ·  nenhum encontrado"
            n_cliente.border_color = T.DANGER
            n_cliente.hint_text = "Nenhum cliente para o filtro"
        else:
            n_cliente.label = (f"{ROTULO_CLIENTE}  ·  "
                               f"{qtd} encontrado{'s' if qtd > 1 else ''}")
            n_cliente.border_color = T.PRIMARY
            n_cliente.hint_text = "Selecione um dos clientes filtrados"
            # Já seleciona o primeiro do resultado (um ou vários); a combo
            # continua aberta para trocar por outro dos filtrados.
            n_cliente.value = str(itens[0]["ID_CLIENTE"])
        if n_cliente.page:
            n_cliente.update()
        mostrar_cliente()

    n_busca_cli.on_submit = lambda _: buscar_clientes(n_busca_cli.value or "")
    n_busca_cli.on_change = lambda _: buscar_clientes(n_busca_cli.value or "")
    n_cliente.on_change = lambda _: mostrar_cliente()

    # ---------------------------------------------------------------- estado
    def aplicar_estado():
        st = atual["status"]
        # Chave/número e mensagem da Sefin só ocupam altura quando existem.
        st_chave.visible = bool(st_chave.value)
        st_msg.visible = bool(st_msg.value)
        editavel = st in (0, 2)
        for c in editaveis:
            c.disabled = not editavel
        cartao_confirma.visible = editavel and atual["confirmar"]
        btn_salvar.visible = editavel
        btn_salvar_emitir.visible = editavel
        btn_excluir.visible = editavel and atual["id"] > 0
        btn_pdf.visible = st in (1, 3)
        btn_xml.visible = atual["id"] > 0
        btn_cancelar.visible = st == 1

    def novo(padroes=True):
        atual.update({"id": 0, "status": 0, "id_recebimento": None, "confirmar": False})
        for c in (n_busca_cli, n_valor, n_desc, n_ctrib, n_ctrib_mun, n_nbs, n_aliq):
            c.value = ""
        n_cliente.value = None
        cli_info.value = ""
        chk_emit.value = chk_desc.value = False
        if n_cliente.label != ROTULO_CLIENTE:
            buscar_clientes()  # descarta o filtro da nota anterior
        opcoes_emitente()
        n_emit.value = str(emit_padrao["ID_EMITENTE"]) if emit_padrao else None
        atual["emit_anterior"] = n_emit.value
        n_comp.value = data_br(date.today())
        st_pill.content = T.pill("NOVA", T.MUTED)
        st_chave.value = ""
        st_msg.value = ""
        titulo.value = "Nova nota de serviço"
        if padroes and n_emit.value:
            aplicar_padroes_emitente(n_emit.value)
        mostrar_emitente()
        recalcular_iss()
        aplicar_estado()
        painel.set_selecionado(None)
        page.update()

    def selecionar(id_nfse):
        try:
            n = api.get(f"/nfse/{id_nfse}")
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        atual.update({"id": n["ID_NFSE"], "status": n["STATUS"],
                      "id_recebimento": n["ID_RECEBIMENTO"],
                      "confirmar": bool(n.get("CONFIRMAR_DADOS"))})
        try:
            cli = api.get(f'/clientes/{n["ID_CLIENTE"]}')
        except ApiError:
            cli = {"ID_CLIENTE": n["ID_CLIENTE"], "RAZAO_SOCIAL": n["RAZAO_SOCIAL"],
                   "CNPJ": n["CNPJ"], "MUNICIPIO": None, "UF": None}
        n_busca_cli.value = ""
        buscar_clientes("", manter=cli)
        n_cliente.value = str(n["ID_CLIENTE"])
        mostrar_cliente()
        opcoes_emitente(manter_id=n.get("ID_EMITENTE"))
        n_emit.value = str(n["ID_EMITENTE"]) if n.get("ID_EMITENTE") else None
        atual["emit_anterior"] = n_emit.value
        chk_emit.value = bool(n.get("EMITENTE_CONFIRMADO"))
        chk_desc.value = bool(n.get("DESCRICAO_CONFIRMADA"))
        mostrar_emitente()
        n_comp.value = iso_para_br(n["DATA_COMPETENCIA"])
        n_valor.value = f'{n["VALOR_SERVICO"]:.2f}'.replace(".", ",")
        n_aliq.value = f'{n["ALIQUOTA_ISS"]:.2f}'.replace(".", ",")
        n_ctrib.value = n["COD_TRIB_NACIONAL"] or ""
        n_ctrib_mun.value = n["COD_TRIB_MUNICIPAL"] or ""
        n_nbs.value = n["COD_NBS"] or ""
        n_desc.value = n["DESCRICAO_SERVICO"] or ""
        st_pill.content = T.pill(n["STATUS_TEXTO"].upper(), T.COR_STATUS.get(n["STATUS"], T.MUTED))
        partes = []
        if n["NUMERO_NFSE"]:
            partes.append(f'NFS-e nº {n["NUMERO_NFSE"]}')
        if n["NUMERO_DPS"]:
            partes.append(f'DPS {n["SERIE_DPS"]}/{n["NUMERO_DPS"]}')
        if n["DATA_EMISSAO"]:
            partes.append(n["DATA_EMISSAO"])
        if n["CHAVE_ACESSO"]:
            partes.append(f'chave {n["CHAVE_ACESSO"]}')
        if n["AMBIENTE"] == 2:
            partes.append("PRODUÇÃO RESTRITA")
        st_chave.value = "  ·  ".join(partes)
        st_msg.value = n["MENSAGEM_RETORNO"] or ""
        st_msg.color = T.DANGER if n["STATUS"] == 2 else T.MUTED
        titulo.value = f'{n["RAZAO_SOCIAL"]}  ·  {moeda(n["VALOR_SERVICO"])}'
        recalcular_iss()
        aplicar_estado()
        painel.set_selecionado(n["ID_NFSE"])
        page.update()

    def _corpo():
        comp = br_para_iso(n_comp.value)
        if not comp:
            toast(page, "Competência no formato dd/mm/aaaa.", erro=True)
            return None
        if not n_emit.value:
            toast(page, "Selecione o emitente.", erro=True)
            return None
        if not n_cliente.value:
            toast(page, "Selecione o cliente (tomador).", erro=True)
            return None
        return {
            "ID_NFSE": atual["id"],
            "ID_EMITENTE": int(n_emit.value),
            "ID_CLIENTE": int(n_cliente.value),
            "ID_RECEBIMENTO": atual.get("id_recebimento"),
            "DATA_COMPETENCIA": comp,
            "VALOR_SERVICO": num(n_valor.value),
            "ALIQUOTA_ISS": num(n_aliq.value),
            "COD_TRIB_NACIONAL": (n_ctrib.value or "").strip() or None,
            "COD_TRIB_MUNICIPAL": (n_ctrib_mun.value or "").strip() or None,
            "COD_NBS": (n_nbs.value or "").strip() or None,
            "DESCRICAO_SERVICO": (n_desc.value or "").strip(),
            "EMITENTE_CONFIRMADO": bool(chk_emit.value),
            "DESCRICAO_CONFIRMADA": bool(chk_desc.value),
        }

    def salvar(silencioso=False) -> bool:
        corpo = _corpo()
        if corpo is None:
            return False
        try:
            n = api.post("/nfse", json=corpo)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return False
        atual["id"] = n["ID_NFSE"]
        if not silencioso:
            toast(page, "Rascunho salvo.")
        carregar_lista()
        selecionar(atual["id"])
        return True

    def salvar_e_emitir():
        # Confere antes do diálogo para não salvar e só então avisar.
        if atual["confirmar"] and not (chk_emit.value and chk_desc.value):
            toast(page, "Marque as confirmações do emitente e da descrição antes de emitir.",
                  erro=True)
            return
        e = emit_por_id.get(n_emit.value or "")
        destino = f' por {_nome_emit(e)}' if e else ""

        def faz():
            if not salvar(silencioso=True):
                return
            progresso.visible = True
            btn_salvar_emitir.disabled = True
            page.update()
            try:
                n = api.post(f'/nfse/{atual["id"]}/emitir', timeout=HTTP_TIMEOUT_LONGO)
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                n = None
            finally:
                progresso.visible = False
                btn_salvar_emitir.disabled = False
            carregar_lista()
            selecionar(atual["id"])
            if n and n["STATUS"] == 1:
                toast(page, f'NFS-e autorizada{" nº " + n["NUMERO_NFSE"] if n["NUMERO_NFSE"] else ""}.')

        confirmar(page, f"Salvar e transmitir esta nota para a NFS-e Nacional{destino}?", faz,
                  confirmar_label="Salvar e emitir", perigo=False)

    def excluir():
        def faz():
            try:
                api.delete(f'/nfse/{atual["id"]}')
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
                return
            toast(page, "Rascunho excluído.")
            novo()
            carregar_lista()

        confirmar(page, "Excluir este rascunho?", faz)

    def cancelar():
        cod = dropdown("Motivo", [("1", "Erro na emissão"), ("2", "Serviço não prestado"),
                                  ("9", "Outros")], value="1", width=420)
        motivo = text_field("Descreva o motivo (mín. 15 caracteres)", width=420, multiline=True,
                            min_lines=3, max_length=255)

        def fechar(_=None):
            page.close(dlg)

        def faz(_):
            page.close(dlg)
            progresso.visible = True
            page.update()
            try:
                api.post(f'/nfse/{atual["id"]}/cancelar',
                         json={"MOTIVO": motivo.value or "", "COD_MOTIVO": int(cod.value or 1)},
                         timeout=HTTP_TIMEOUT_LONGO)
                toast(page, "NFS-e cancelada.")
            except ApiError as ex:
                toast(page, ex.detail, erro=True)
            finally:
                progresso.visible = False
            carregar_lista()
            selecionar(atual["id"])

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=T.SURFACE,
            title=ft.Text("Cancelar NFS-e", color=T.INK),
            content=ft.Column([cod, motivo], tight=True, spacing=12),
            actions=[
                ft.TextButton("Voltar", on_click=fechar, style=ft.ButtonStyle(color=T.MUTED)),
                ft.FilledButton("Cancelar NFS-e", on_click=faz,
                                style=ft.ButtonStyle(bgcolor=T.DANGER, color="#FFFFFF")),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

    # ------------------------------------------------------- emissão em lote
    itens_lista: dict = {}

    def marcacao_mudou(ids: set):
        qtd = len(ids)
        btn_lote.text = f"Emitir selecionadas ({qtd})" if qtd else "Emitir selecionadas"
        btn_lote.disabled = qtd == 0
        chk_todos.value = qtd > 0 and qtd == len(painel.marcaveis())
        if btn_lote.page:
            btn_lote.update()
            chk_todos.update()

    def emitir_lote():
        ids = [i for i in (painel.marcaveis()) if i in painel.marcados()]  # ordem da lista
        if not ids:
            return
        selecionadas = [itens_lista[i] for i in ids if i in itens_lista]
        total = sum(n["VALOR_SERVICO"] for n in selecionadas)
        pendentes = [n for n in selecionadas if n.get("PENDENCIAS")]
        aviso = ""
        if len(pendentes) == 1:
            aviso = ("\n\n1 delas foi gerada pelo sistema e ainda não teve o emitente e a "
                     "descrição confirmados: será pulada.")
        elif pendentes:
            aviso = (f"\n\n{len(pendentes)} delas foram geradas pelo sistema e ainda não tiveram "
                     "o emitente e a descrição confirmados: serão puladas.")
        confirmar(
            page,
            f"Transmitir {len(ids)} nota(s), total {moeda(total)}, uma após a outra?{aviso}",
            lambda: _executar_lote(ids), confirmar_label="Emitir em sequência", perigo=False,
        )

    def _executar_lote(ids: list):
        andamento = ft.Text("", size=13, color=T.INK)
        barra = ft.ProgressBar(value=0, color=T.PRIMARY, bgcolor=T.SURFACE_ALT)
        resultados = ft.ListView(spacing=4, height=260, width=520)
        btn_fechar = ft.TextButton("Fechar", disabled=True, style=ft.ButtonStyle(color=T.INK),
                                   on_click=lambda _: page.close(dlg))
        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=T.SURFACE,
            title=T.display("Emitindo notas", size=18),
            content=ft.Column([andamento, barra, ft.Divider(height=1, color=T.LINE), resultados],
                              tight=True, spacing=10),
            actions=[btn_fechar],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.open(dlg)

        ok = falhas = 0
        for pos, id_nfse in enumerate(ids, start=1):
            n = itens_lista.get(id_nfse, {})
            rotulo = f'{n.get("RAZAO_SOCIAL", "#" + str(id_nfse))} · {moeda(n.get("VALOR_SERVICO"))}'
            andamento.value = f"{pos} de {len(ids)}: {rotulo}"
            barra.value = (pos - 1) / len(ids)
            page.update()
            if n.get("PENDENCIAS"):
                falhas += 1
                linha_res = (ft.Icons.SKIP_NEXT, T.ACCENT,
                             f'{rotulo}: pulada, confirme {" e ".join(n["PENDENCIAS"])}')
            else:
                try:
                    r = api.post(f"/nfse/{id_nfse}/emitir", timeout=HTTP_TIMEOUT_LONGO)
                    ok += 1
                    linha_res = (ft.Icons.CHECK_CIRCLE, T.OK,
                                 f'{rotulo}: autorizada' +
                                 (f' nº {r["NUMERO_NFSE"]}' if r.get("NUMERO_NFSE") else ""))
                except ApiError as ex:
                    falhas += 1
                    linha_res = (ft.Icons.ERROR_OUTLINE, T.DANGER, f"{rotulo}: {ex.detail}")
            icone, cor, texto = linha_res
            resultados.controls.append(ft.Row(
                [ft.Icon(icone, color=cor, size=18),
                 ft.Text(texto, size=12, color=T.INK, expand=True, selectable=True)],
                spacing=8, vertical_alignment=ft.CrossAxisAlignment.START,
            ))
            page.update()

        barra.value = 1
        andamento.value = f"Concluído: {ok} autorizada(s), {falhas} com pendência ou erro."
        btn_fechar.disabled = False
        page.update()
        painel.marcar_todos(False)
        carregar_lista()
        if atual["id"]:
            selecionar(atual["id"])

    # ------------------------------------------------------------------ lista
    def carregar_lista(_=None):
        ini, fim = br_para_iso(f_ini.value), br_para_iso(f_fim.value)
        if not ini or not fim:
            toast(page, "Datas no formato dd/mm/aaaa.", erro=True)
            return
        try:
            r = api.get("/nfse", params={"inicio": ini, "fim": fim,
                                         "texto": painel.busca.value or "",
                                         "status_nf": int(f_status.value or -1),
                                         "id_emitente": int(f_emit.value or 0)})
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        itens_lista.clear()
        itens_lista.update({i["ID_NFSE"]: i for i in r["itens"]})

        def direita(x):
            p = T.pill(x["STATUS_TEXTO"], T.COR_STATUS.get(x["STATUS"], T.MUTED))
            if x["STATUS"] in (0, 2) and x.get("PENDENCIAS"):
                return ft.Row([ft.Icon(ft.Icons.FACT_CHECK_OUTLINED, size=16, color=T.ACCENT,
                                       tooltip="Falta confirmar emitente e descrição"), p],
                              spacing=4, tight=True)
            return p

        painel.carregar(
            r["itens"],
            get_id=lambda x: x["ID_NFSE"],
            get_titulo=lambda x: x["RAZAO_SOCIAL"],
            get_sub=lambda x: "  ·  ".join(p for p in (
                iso_para_br(x["DATA_COMPETENCIA"]),
                moeda(x["VALOR_SERVICO"]),
                f'nº {x["NUMERO_NFSE"]}' if x["NUMERO_NFSE"] else "",
                x.get("EMITENTE") if varios_emitentes else "",
            ) if p),
            get_direita=direita,
        )
        total.value = f'Autorizado no período: {moeda(r["total_autorizado"])}'
        chk_todos.disabled = not painel.marcaveis()
        if total.page:
            total.update()
            chk_todos.update()

    total = ft.Text("", size=12, color=T.MUTED, font_family=T.MONO)
    chk_todos = ft.Checkbox(label="Todos os rascunhos", active_color=T.PRIMARY,
                            check_color=T.ON_PRIMARY,
                            label_style=ft.TextStyle(color=T.MUTED, size=12),
                            on_change=lambda e: painel.marcar_todos(bool(e.control.value)))
    btn_lote = ft.FilledTonalButton(
        "Emitir selecionadas", icon=ft.Icons.PLAYLIST_PLAY, disabled=True,
        on_click=lambda _: emitir_lote(),
        style=ft.ButtonStyle(bgcolor=T.PRIMARY_CONTAINER, color=T.INK, icon_color=T.PRIMARY,
                             shape=ft.RoundedRectangleBorder(radius=8)),
    )
    painel = ListPanel(
        titulo="Notas de serviço",
        on_select=selecionar,
        on_novo=novo,
        on_buscar=lambda _t: carregar_lista(),
        width=410,
        extra_filtros=[
            ft.Row([f_ini, f_fim], spacing=8), f_status, f_emit, total,
            ft.Row([chk_todos, btn_lote], spacing=6, wrap=True,
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ],
        vazio="Nenhuma nota no período. Gere a partir de um recebimento ou toque em +.",
        marcavel=lambda x: x["STATUS"] in (0, 2),
        on_marcar=marcacao_mudou,
    )

    titulo = ft.Text("Nova nota de serviço", size=16, weight=ft.FontWeight.W_700, color=T.INK,
                     no_wrap=True)
    btn_salvar = ghost_button("Salvar rascunho", lambda _: salvar(), icon=ft.Icons.SAVE_OUTLINED)
    btn_salvar_emitir = primary_button("Salvar e emitir", lambda _: salvar_e_emitir(),
                                       icon=ft.Icons.SEND)
    btn_pdf = ghost_button("DANFSe (PDF)", lambda _: page.launch_url(
        api.url_navegador(f'/nfse-arquivo/{atual["id"]}/danfse')), icon=ft.Icons.PICTURE_AS_PDF_OUTLINED)
    btn_xml = ghost_button("XML", lambda _: page.launch_url(
        api.url_navegador(f'/nfse-arquivo/{atual["id"]}/xml')), icon=ft.Icons.CODE)
    btn_cancelar = danger_button("Cancelar NFS-e", lambda _: cancelar(), icon=ft.Icons.BLOCK)
    btn_excluir = danger_button("Excluir", lambda _: excluir(), icon=ft.Icons.DELETE_OUTLINE)

    # Espaço entre seções = espaçamento da coluna + este respiro (antes eram
    # textos vazios e espaçadores somando o dobro da altura).
    def respiro():
        return ft.Container(height=6)

    formulario = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        spacing=8,
        controls=[
            cartao_confirma,
            T.section_label("Emitente"),
            linha([n_emit]),
            emit_info,
            respiro(),
            T.section_label("Tomador"),
            linha([n_busca_cli, n_cliente]),
            cli_info,
            respiro(),
            T.section_label("Serviço"),
            ft.Row([n_comp, n_valor, n_aliq, n_iss], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            linha([n_ctrib, n_ctrib_mun, n_nbs]),
            linha([n_desc]),
        ],
    )

    editor = T.card(
        ft.Column(
            expand=True,
            spacing=8,
            controls=[
                ft.Row([titulo, st_pill], spacing=10,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                st_chave,
                st_msg,
                ft.Divider(height=1, color=T.LINE),
                formulario,
                ft.Divider(height=1, color=T.LINE),
                ft.Row(wrap=True, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                       controls=[btn_salvar_emitir, btn_salvar, btn_pdf, btn_xml, btn_cancelar,
                                 btn_excluir, progresso]),
            ],
        ),
        expand=True,
    )

    buscar_clientes()
    novo()
    carregar_lista()

    # Vindo de "Gerar nota de serviço" (recebimentos/contas): abre a nota criada.
    abrir = page.session.get("abrir_nfse")
    if abrir:
        page.session.remove("abrir_nfse")
        selecionar(int(abrir))

    return ft.Row(
        expand=True,
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[painel, ft.Column([editor], expand=True)],
    )
