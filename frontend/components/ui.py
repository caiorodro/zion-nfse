"""Peças de UI reaproveitadas pelas telas — portadas do Zion Adm para o tema dark."""

from datetime import date, datetime
from typing import Callable, Iterable, Optional

import flet as ft

import theme as T


# --------------------------------------------------------------- formatação
def moeda(valor) -> str:
    try:
        v = float(valor or 0)
    except (TypeError, ValueError):
        v = 0.0
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def num(valor) -> float:
    try:
        texto = str(valor or "0").strip().replace("R$", "").strip()
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        return float(texto or 0)
    except ValueError:
        return 0.0


def doc_fmt(doc: Optional[str]) -> str:
    d = "".join(c for c in (doc or "") if c.isdigit())
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d


def data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def iso_para_br(texto: Optional[str]) -> str:
    try:
        return date.fromisoformat(texto).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return texto or ""


def br_para_iso(texto: str) -> Optional[str]:
    """'16/11/2026' -> '2026-11-16'; None se inválida."""
    try:
        return datetime.strptime((texto or "").strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------- campos / botões
def text_field(
    label: str,
    value: str = "",
    width: Optional[int] = None,
    password: bool = False,
    on_submit: Optional[Callable] = None,
    hint: Optional[str] = None,
    mono: bool = False,
    read_only: bool = False,
    expand=None,
    max_length: Optional[int] = None,
    multiline: bool = False,
    uppercase: bool = False,
    min_lines: int = 1,
) -> ft.TextField:
    return ft.TextField(
        label=label,
        value=value or "",
        width=width,
        expand=expand,
        password=password,
        can_reveal_password=password,
        on_submit=on_submit,
        hint_text=hint,
        read_only=read_only,
        max_length=max_length,
        multiline=multiline,
        min_lines=min_lines if multiline else 1,
        max_lines=8 if multiline else 1,
        capitalization=ft.TextCapitalization.CHARACTERS if uppercase else None,
        dense=True,
        text_size=14,
        color=T.INK,
        filled=True,
        fill_color=T.SURFACE_ALT,
        border_radius=8,
        border_color=T.FIELD_BORDER,
        focused_border_color=T.PRIMARY,
        cursor_color=T.PRIMARY,
        label_style=ft.TextStyle(color=T.MUTED, size=12),
        hint_style=ft.TextStyle(color=T.MUTED, size=13),
        counter_style=ft.TextStyle(color=T.MUTED, size=10),
        content_padding=ft.padding.symmetric(horizontal=12, vertical=10),
        text_style=ft.TextStyle(font_family=T.MONO) if mono else None,
    )


def date_field(
    page: ft.Page,
    label: str,
    value: str = "",
    width: Optional[int] = 160,
    on_pick: Optional[Callable] = None,
) -> ft.TextField:
    """Campo de data dd/mm/aaaa: dá para digitar ou escolher no calendário
    (ícone à direita). on_pick(campo) roda depois de escolher no calendário."""
    campo = text_field(label, value=value, width=width, mono=True)
    picker = {"dp": None}

    def escolheu(e):
        if e.control.value:
            campo.value = data_br(e.control.value)
            campo.update()
            if on_pick:
                on_pick(campo)

    def abrir(_):
        iso = br_para_iso(campo.value)
        atual = datetime.fromisoformat(iso) if iso else datetime.now()
        if picker["dp"] is None:
            picker["dp"] = ft.DatePicker(
                first_date=datetime(2000, 1, 1), last_date=datetime(2100, 12, 31),
                help_text=label, cancel_text="Cancelar", confirm_text="OK",
                field_label_text="Data (dd/mm/aaaa)", error_format_text="Data inválida",
                on_change=escolheu,
            )
        picker["dp"].value = atual
        picker["dp"].current_date = datetime.now()
        page.open(picker["dp"])

    campo.suffix_icon = ft.IconButton(
        ft.Icons.CALENDAR_MONTH_OUTLINED, icon_color=T.MUTED, icon_size=18,
        tooltip="Escolher no calendário", on_click=abrir,
        style=ft.ButtonStyle(padding=0), width=32, height=32,
    )
    return campo


def dropdown(
    label: str,
    options: Iterable[tuple],
    value: Optional[str] = None,
    width: Optional[int] = None,
    on_change: Optional[Callable] = None,
    expand=None,
) -> ft.Dropdown:
    return ft.Dropdown(
        label=label,
        value=None if value is None else str(value),
        width=width,
        expand=expand,
        on_change=on_change,
        dense=True,
        text_size=14,
        color=T.INK,
        filled=True,
        fill_color=T.SURFACE_ALT,
        bgcolor=T.SURFACE_ALT,
        border_radius=8,
        border_color=T.FIELD_BORDER,
        focused_border_color=T.PRIMARY,
        label_style=ft.TextStyle(color=T.MUTED, size=12),
        # O item escolhido ocupa a largura do campo (com reticências); sem
        # isso, um nome longo estica a combo para fora do campo.
        options_fill_horizontally=True,
        options=[ft.dropdown.Option(key=str(k), text=t) for k, t in options],
    )


def primary_button(text: str, on_click: Callable, icon: Optional[str] = None) -> ft.FilledButton:
    return ft.FilledButton(
        text=text,
        icon=icon,
        on_click=on_click,
        style=ft.ButtonStyle(
            bgcolor={ft.ControlState.DISABLED: T.SURFACE_ALT, ft.ControlState.DEFAULT: T.PRIMARY},
            color={ft.ControlState.DISABLED: T.FAINT, ft.ControlState.DEFAULT: T.ON_PRIMARY},
            icon_color={ft.ControlState.DISABLED: T.FAINT, ft.ControlState.DEFAULT: T.ON_PRIMARY},
            text_style=ft.TextStyle(weight=ft.FontWeight.W_600, size=13),
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.padding.symmetric(horizontal=18, vertical=16),
        ),
    )


def ghost_button(text: str, on_click: Callable, icon: Optional[str] = None) -> ft.OutlinedButton:
    return ft.OutlinedButton(
        text=text,
        icon=icon,
        on_click=on_click,
        style=ft.ButtonStyle(
            color=T.INK,
            icon_color=T.MUTED,
            side=ft.BorderSide(1, T.LINE),
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.padding.symmetric(horizontal=16, vertical=16),
        ),
    )


def danger_button(text: str, on_click: Callable, icon: Optional[str] = None) -> ft.TextButton:
    return ft.TextButton(
        text=text,
        icon=icon,
        on_click=on_click,
        style=ft.ButtonStyle(
            color=T.DANGER, icon_color=T.DANGER, shape=ft.RoundedRectangleBorder(radius=8)
        ),
    )


def toast(page: ft.Page, mensagem: str, erro: bool = False) -> None:
    page.open(
        ft.SnackBar(
            content=ft.Text(mensagem, color="#FFFFFF"),
            bgcolor=T.DANGER if erro else T.OK,
            behavior=ft.SnackBarBehavior.FLOATING,
            duration=1000,
        )
    )


def confirmar(
    page: ft.Page,
    mensagem: str,
    ao_confirmar: Callable,
    confirmar_label: str = "Excluir",
    perigo: bool = True,
) -> None:
    def fechar(_=None):
        page.close(dlg)

    def confirmar_click(_):
        page.close(dlg)
        ao_confirmar()

    dlg = ft.AlertDialog(
        modal=True,
        bgcolor=T.SURFACE,
        title=ft.Text("Confirmar", color=T.INK),
        content=ft.Text(mensagem, color=T.INK),
        actions=[
            ft.TextButton("Cancelar", on_click=fechar, style=ft.ButtonStyle(color=T.MUTED)),
            ft.FilledButton(
                confirmar_label,
                on_click=confirmar_click,
                style=ft.ButtonStyle(
                    bgcolor=T.DANGER if perigo else T.PRIMARY,
                    color="#FFFFFF" if perigo else T.ON_PRIMARY,
                ),
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.open(dlg)


def linha(campos: list) -> ft.Row:
    return ft.Row(campos, spacing=12, vertical_alignment=ft.CrossAxisAlignment.START)


# ------------------------------------------------------------------- painel lista
class ListPanel(ft.Container):
    """Coluna com busca + lista selecionável (mesmo componente do Zion Adm)."""

    def __init__(
        self,
        titulo: str,
        on_select: Callable[[int], None],
        on_novo: Optional[Callable[[], None]] = None,
        on_buscar: Optional[Callable[[str], None]] = None,
        width: int = 340,
        extra_filtros: Optional[list] = None,
        on_pagina: Optional[Callable[[int], None]] = None,
        vazio: str = "Nada por aqui ainda. Toque em + para cadastrar.",
        marcavel: Optional[Callable[[dict], bool]] = None,
        on_marcar: Optional[Callable[[set], None]] = None,
    ):
        """`marcavel(item)` diz quais itens ganham caixa de seleção (ex.:
        rascunhos); `on_marcar(ids)` é chamado a cada mudança da marcação."""
        super().__init__(
            width=width,
            bgcolor=T.SURFACE,
            border=ft.border.all(1, T.LINE),
            border_radius=T.RADIUS,
            padding=0,
        )
        self._on_select = on_select
        self._on_buscar = on_buscar
        self._on_pagina = on_pagina
        self._vazio = vazio
        self._pagina = 1
        self._paginas = 1
        self._sel_id = None
        self._raw: list = []
        self._getters = None
        self._marcavel = marcavel
        self._on_marcar = on_marcar
        self._marcados: set = set()

        self.busca = ft.TextField(
            hint_text="Buscar…",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            text_size=14,
            color=T.INK,
            filled=True,
            fill_color=T.BG,
            border_radius=8,
            border_color=T.LINE,
            focused_border_color=T.PRIMARY,
            hint_style=ft.TextStyle(color=T.MUTED),
            content_padding=ft.padding.symmetric(horizontal=12, vertical=8),
            on_submit=self._buscar_change,
            on_change=self._buscar_change,
        )
        self.lista = ft.ListView(expand=True, spacing=2, padding=6)

        botoes = [
            ft.IconButton(
                icon=ft.Icons.REFRESH,
                icon_color=T.MUTED,
                tooltip="Atualizar lista",
                on_click=self._buscar_change,
            )
        ]
        if on_novo:
            botoes.append(
                ft.IconButton(
                    icon=ft.Icons.ADD, icon_color=T.PRIMARY, tooltip="Novo",
                    on_click=lambda _: on_novo(),
                )
            )

        cabecalho = ft.Container(
            padding=ft.padding.only(left=10, right=10, top=10, bottom=8),
            content=ft.Column(
                spacing=10,
                controls=[
                    ft.Row(
                        controls=[
                            ft.Text(titulo, weight=ft.FontWeight.W_700, color=T.INK, expand=True),
                            *botoes,
                        ],
                    ),
                    self.busca,
                    *(extra_filtros or []),
                ],
            ),
        )

        self._btn_prev = ft.IconButton(
            icon=ft.Icons.CHEVRON_LEFT, icon_size=20, icon_color=T.MUTED,
            tooltip="Página anterior",
            on_click=lambda _: self._ir_pagina(self._pagina - 1),
        )
        self._btn_next = ft.IconButton(
            icon=ft.Icons.CHEVRON_RIGHT, icon_size=20, icon_color=T.MUTED,
            tooltip="Próxima página",
            on_click=lambda _: self._ir_pagina(self._pagina + 1),
        )
        self._lbl_pagina = ft.Text("", size=12, color=T.MUTED)
        self.rodape = ft.Container(
            visible=self._on_pagina is not None,
            padding=ft.padding.symmetric(horizontal=6, vertical=2),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[self._btn_prev, self._lbl_pagina, self._btn_next],
            ),
        )

        self.content = ft.Column(
            spacing=0,
            expand=True,
            controls=[
                cabecalho,
                ft.Divider(height=1, color=T.LINE),
                self.lista,
                ft.Divider(height=1, color=T.LINE),
                self.rodape,
            ],
        )

    def _buscar_change(self, _):
        if self._on_buscar:
            self._on_buscar(self.busca.value or "")

    def _ir_pagina(self, nova: int):
        if not self._on_pagina:
            return
        nova = max(1, min(int(nova), self._paginas))
        if nova == self._pagina:
            return
        self._pagina = nova
        self._on_pagina(nova)

    def set_paginacao(self, pagina: int, paginas: int):
        self._pagina = max(1, int(pagina))
        self._paginas = max(1, int(paginas))
        self._lbl_pagina.value = f"Página {self._pagina} de {self._paginas}"
        self._btn_prev.disabled = self._pagina <= 1
        self._btn_next.disabled = self._pagina >= self._paginas
        if self.page:
            self.rodape.update()

    # ------------------------------------------------------------ marcação
    def marcados(self) -> set:
        return set(self._marcados)

    def marcaveis(self) -> list:
        if not self._marcavel or self._getters is None:
            return []
        get_id = self._getters[0]
        return [get_id(x) for x in self._raw if self._marcavel(x)]

    def marcar_todos(self, marcar: bool = True):
        self._marcados = set(self.marcaveis()) if marcar else set()
        self._render()
        if self._on_marcar:
            self._on_marcar(self.marcados())

    def _alternar_marca(self, item_id, valor: bool):
        if valor:
            self._marcados.add(item_id)
        else:
            self._marcados.discard(item_id)
        if self._on_marcar:
            self._on_marcar(self.marcados())

    def _tile(self, item_id, titulo, subtitulo, direita=None, marcavel=False) -> ft.Container:
        ativo = item_id == self._sel_id
        textos = ft.Column(
            spacing=2,
            expand=True,
            controls=[
                ft.Text(
                    titulo, size=14, weight=ft.FontWeight.W_600, color=T.INK,
                    max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Text(
                    subtitulo, size=12, font_family=T.MONO, color=T.MUTED,
                    max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                ),
            ],
        )
        esquerda = []
        if marcavel:
            esquerda.append(ft.Checkbox(
                value=item_id in self._marcados, active_color=T.PRIMARY, check_color=T.ON_PRIMARY,
                tooltip="Selecionar para emitir em lote",
                on_change=lambda e, i=item_id: self._alternar_marca(i, bool(e.control.value)),
            ))
        return ft.Container(
            on_click=lambda _: self._selecionar(item_id),
            border_radius=8,
            bgcolor=T.PRIMARY_CONTAINER if ativo else None,
            border=ft.border.only(left=ft.BorderSide(3, T.PRIMARY if ativo else "#00000000")),
            padding=ft.padding.only(left=4 if marcavel else 10, right=10, top=7, bottom=7),
            content=ft.Row(esquerda + [textos] + ([direita] if direita else []), spacing=6),
        )

    def _selecionar(self, item_id):
        self._sel_id = item_id
        self._render()
        self._on_select(item_id)

    def _render(self):
        if not self._raw or self._getters is None:
            self.lista.controls = [
                ft.Container(padding=20, content=ft.Text(self._vazio, size=13, color=T.MUTED))
            ]
        else:
            get_id, get_titulo, get_sub, get_direita = self._getters
            self.lista.controls = [
                self._tile(get_id(x), get_titulo(x), get_sub(x),
                           get_direita(x) if get_direita else None,
                           marcavel=bool(self._marcavel and self._marcavel(x)))
                for x in self._raw
            ]
        if self.page:
            self.update()

    def set_selecionado(self, item_id):
        self._sel_id = item_id
        self._render()

    def carregar(self, itens, get_id, get_titulo, get_sub, get_direita=None):
        self._raw = list(itens)
        self._getters = (get_id, get_titulo, get_sub, get_direita)
        # Mantém só as marcações que continuam marcáveis na lista nova.
        antes = set(self._marcados)
        self._marcados &= set(self.marcaveis())
        self._render()
        if self._on_marcar and antes != self._marcados:
            self._on_marcar(self.marcados())
