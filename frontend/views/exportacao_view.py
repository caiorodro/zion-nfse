"""Exportar XMLs: NFS-e emitidas num período, num arquivo ZIP (para o contador).

Filtros: período (competência ou emissão), emitente, ambiente e se inclui as
canceladas. A prévia mostra o que vai no ZIP; "Baixar ZIP" abre o download
no navegador (/nfse-arquivo/exportacao.zip, token na query).
"""

import flet as ft

import theme as T
from api import ApiError
from components.ui import dropdown, iso_para_br, moeda, primary_button, toast
from views.relatorios_view import _bloco, _datas, _filtro_periodo, _filtros_card, _h, _numero, _painel

_BASES = [("competencia", "Competência"), ("emissao", "Emissão")]
_AMBIENTES = [("1", "Produção"), ("2", "Produção restrita")]


def build_exportacao(page: ft.Page, state, api) -> ft.Control:
    filtros_atuais = {"params": None}

    f_per, f_ini, f_fim = _filtro_periodo(lambda: carregar())
    f_base = dropdown("Data base", _BASES, value="competencia", width=150, on_change=lambda _: carregar())
    try:
        emitentes = api.get("/emitentes")
    except ApiError:
        emitentes = []
    f_emit = dropdown("Emitente", [("0", "Todos")] + [(e["ID_EMITENTE"], e["NOME_FANTASIA"] or e["RAZAO_SOCIAL"])
                                                      for e in emitentes],
                      value="0", width=220, on_change=lambda _: carregar())
    f_amb = dropdown("Ambiente", _AMBIENTES, value="1", width=170, on_change=lambda _: carregar())
    f_canc = ft.Checkbox(label="Incluir canceladas", value=True, active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                         label_style=ft.TextStyle(color=T.INK, size=13), on_change=lambda _: carregar())

    n_aut, n_valor, n_canc = _numero(T.OK), _numero(), _numero(T.MUTED)
    aviso = ft.Text("", size=12, color=T.ACCENT, visible=False)
    btn = primary_button("Baixar ZIP", lambda _: baixar(), icon=ft.Icons.DOWNLOAD)
    btn.disabled = True

    lista = ft.ListView(expand=True, spacing=0, padding=ft.padding.only(bottom=8))
    cabecalho = ft.Container(
        padding=ft.padding.symmetric(horizontal=14, vertical=10), bgcolor=T.SURFACE_ALT,
        content=ft.Row([
            _h("NÚMERO", width=80), _h("COMPETÊNCIA", width=100), _h("EMISSÃO", width=130),
            _h("TOMADOR", expand=True), _h("EMITENTE", width=150), _h("SITUAÇÃO", width=100),
            _h("VALOR", width=110, text_align=ft.TextAlign.RIGHT),
        ], spacing=10),
    )

    def linha(i: dict) -> ft.Control:
        cor = T.OK if i["STATUS"] == 1 else T.MUTED
        return ft.Container(
            padding=ft.padding.symmetric(horizontal=14, vertical=8),
            border=ft.border.only(bottom=ft.BorderSide(1, T.LINE)),
            content=ft.Row([
                ft.Text(i["NUMERO_NFSE"] or "—", size=12, color=T.INK, font_family=T.MONO, width=80),
                ft.Text(iso_para_br(i["DATA_COMPETENCIA"]), size=12, color=T.INK, font_family=T.MONO, width=100),
                ft.Text(i["DATA_EMISSAO"] or "—", size=12, color=T.MUTED, font_family=T.MONO, width=130),
                ft.Text(i["TOMADOR"] or "—", size=12, color=T.INK, expand=True, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS, tooltip=i["TOMADOR"]),
                ft.Text(i["EMITENTE"] or "—", size=12, color=T.MUTED, width=150, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS),
                ft.Row([ft.Text(i["SITUACAO"], size=12, color=cor, weight=ft.FontWeight.W_600)]
                       + ([] if i["TEM_XML"] else [ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, size=14, color=T.ACCENT,
                                                           tooltip="Sem XML guardado — fica fora do ZIP")]),
                       width=100, spacing=4),
                ft.Text(moeda(i["VALOR_SERVICO"]), size=12, color=T.INK, font_family=T.MONO, width=110,
                        text_align=ft.TextAlign.RIGHT),
            ], spacing=10),
        )

    def params():
        datas = _datas(page, f_ini, f_fim)
        if not datas:
            return None
        return {"inicio": datas[0], "fim": datas[1], "base": f_base.value or "competencia",
                "id_emitente": int(f_emit.value or 0), "ambiente": int(f_amb.value or 1),
                "incluir_canceladas": "true" if f_canc.value else "false"}

    def carregar():
        p = params()
        if p is None:
            return
        try:
            r = api.get("/nfse/exportacao/resumo", params=p)
        except ApiError as ex:
            toast(page, ex.detail, erro=True)
            return
        filtros_atuais["params"] = p
        n_aut.value = str(r["autorizadas"])
        n_valor.value = moeda(r["valor_autorizado"])
        n_canc.value = str(r["canceladas"])
        aviso.value = (f'{r["sem_xml"]} nota(s) sem XML guardado ficam fora do ZIP.' if r["sem_xml"] else "")
        aviso.visible = bool(r["sem_xml"])
        btn.disabled = not r["arquivos"]
        btn.text = f'Baixar ZIP ({r["arquivos"]} XML)' if r["arquivos"] else "Baixar ZIP"
        lista.controls = [linha(i) for i in r["itens"]] or [
            ft.Container(padding=20, content=ft.Text("Nenhuma NFS-e autorizada ou cancelada no período.",
                                                     size=13, color=T.MUTED))]
        page.update()

    def baixar():
        p = filtros_atuais["params"] or params()
        if p is None:
            return
        page.launch_url(api.url_navegador("/nfse-arquivo/exportacao.zip", params=p))
        toast(page, "Download iniciado no navegador.")

    filtros = _filtros_card(
        [f_per, f_ini, f_fim, f_base, f_emit, f_amb, f_canc,
         ft.IconButton(ft.Icons.REFRESH, icon_color=T.MUTED, tooltip="Atualizar", on_click=lambda _: carregar())],
        [_bloco("Autorizadas", n_aut), _bloco("Valor autorizado", n_valor), _bloco("Canceladas", n_canc)],
    )
    rodape = T.card(ft.Row(spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
        ft.Icon(ft.Icons.FOLDER_ZIP_OUTLINED, color=T.MUTED),
        ft.Column(spacing=2, expand=True, controls=[
            ft.Text("O ZIP traz as pastas autorizadas/ e canceladas/ com um XML por nota e o resumo.csv "
                    "(abre no Excel). Com mais de um emitente, cada um fica na sua pasta.",
                    size=12, color=T.MUTED),
            aviso,
        ]),
        btn,
    ]), padding=12)

    carregar()
    return ft.Column(expand=True, spacing=12, controls=[filtros, _painel(cabecalho, lista), rodape])
