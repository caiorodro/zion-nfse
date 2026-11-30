"""Sistema de tokens visuais do Zion NFS-e — mesma família visual da
interface lite do Zion PDV: um único acento de ação laranja (SIGNAL),
tipografia Space Grotesk (títulos/números) + Inter (UI), documentos (CNPJ,
chave de acesso) em fonte monoespaçada.

Dois temas, escuro (o original, azul-ardósia) e claro. Cada token abaixo não
é uma cor fixa: é o NOME de um papel do esquema de cores do Flet
("surface", "onsurface"...). O navegador resolve o nome pelo tema da página,
então trocar de tema é só mudar `page.theme_mode` — por sessão, sem
reconstruir as telas e sem afetar outros usuários do mesmo servidor.

As cores reais de cada tema ficam em _ESCURO e _CLARO; o mapeamento
token -> papel está em _PAPEIS.
"""

import flet as ft

# --- tokens (nomes de papéis do ColorScheme) ---------------------------------
BG = "inversesurface"               # fundo da página
SURFACE = "surface"                 # cards, painéis, menu
SURFACE_ALT = "surfacevariant"      # campos, hover, cabeçalho de tabela
INK = "onsurface"                   # texto principal
MUTED = "onsurfacevariant"          # labels, texto secundário
FAINT = "onsurface,0.38"            # desabilitado
LINE = "outlinevariant"             # bordas sutis, divisores
FIELD_BORDER = "outline"            # borda dos campos digitáveis
PRIMARY = "primary"                 # SIGNAL — único acento de ação
ON_PRIMARY = "onprimary"
PRIMARY_CONTAINER = "primarycontainer"  # fundo suave do acento (item ativo)
ACCENT = "secondary"                # atenção / pendente / cancelada
DANGER = "error"
OK = "inverseprimary"               # sucesso / autorizada / paga
INFO = "tertiary"
INFO_SOFT = "tertiarycontainer"

# --- paletas -------------------------------------------------------------------
_ESCURO = {
    "BG": "#2E3349", "SURFACE": "#363C56", "SURFACE_ALT": "#454D70", "INK": "#EDEFF5",
    "MUTED": "#A7ACC4", "LINE": "#4A5170", "FIELD_BORDER": "#7781A8", "PRIMARY": "#FF7A45",
    "ON_PRIMARY": "#1A1208", "PRIMARY_CONTAINER": "#4A3226", "ACCENT": "#D9A54B",
    "ON_ACCENT": "#2A1F08", "DANGER": "#C9564F", "OK": "#4E9A6F", "INFO": "#5B8DEF",
    "INFO_SOFT": "#223252",
}
# Claro: mesmo laranja, escurecido para ter contraste sobre branco (texto e
# ícones em PRIMARY); verde/âmbar também mais fechados pelo mesmo motivo.
_CLARO = {
    "BG": "#EEF0F5", "SURFACE": "#FFFFFF", "SURFACE_ALT": "#F1F2F7", "INK": "#1F2333",
    "MUTED": "#5A6078", "LINE": "#DCDFE8", "FIELD_BORDER": "#A3A9C2", "PRIMARY": "#D4511A",
    "ON_PRIMARY": "#FFFFFF", "PRIMARY_CONTAINER": "#FDE9DF", "ACCENT": "#A86A0C",
    "ON_ACCENT": "#FFFFFF", "DANGER": "#BF3A30", "OK": "#2B7A4B", "INFO": "#2F66CC",
    "INFO_SOFT": "#E2EAFB",
}

ESCURO, CLARO = "escuro", "claro"

# --- tipografia ----------------------------------------------------------------
FONT_DISPLAY = "Space Grotesk"
FONT_BODY = "Inter"
MONO = "mono"

FONT_URLS = {
    FONT_DISPLAY: "https://raw.githubusercontent.com/google/fonts/main/ofl/spacegrotesk/SpaceGrotesk%5Bwght%5D.ttf",
    FONT_BODY: "https://raw.githubusercontent.com/google/fonts/main/ofl/inter/Inter%5Bopsz,wght%5D.ttf",
    MONO: "https://cdn.jsdelivr.net/gh/JetBrains/JetBrainsMono@master/fonts/ttf/JetBrainsMono-Regular.ttf",
}

RADIUS = 12  # RADIUS_MD do PDV lite

# Cor por status da NFS-e (0 rascunho, 1 autorizada, 2 rejeitada, 3 cancelada)
COR_STATUS = {0: MUTED, 1: OK, 2: DANGER, 3: ACCENT}

_CHAVE_TEMA = "zion_nfse.tema"


def _theme(p: dict) -> ft.Theme:
    return ft.Theme(
        font_family=FONT_BODY,
        use_material3=True,
        color_scheme=ft.ColorScheme(
            primary=p["PRIMARY"],
            on_primary=p["ON_PRIMARY"],
            primary_container=p["PRIMARY_CONTAINER"],
            on_primary_container=p["INK"],
            secondary=p["ACCENT"],
            on_secondary=p["ON_ACCENT"],
            tertiary=p["INFO"],
            tertiary_container=p["INFO_SOFT"],
            on_tertiary_container=p["INK"],
            error=p["DANGER"],
            on_error="#FFFFFF",
            surface=p["SURFACE"],
            on_surface=p["INK"],
            surface_variant=p["SURFACE_ALT"],
            on_surface_variant=p["MUTED"],
            # Fundos padrão do Material 3 (menus, diálogos sem cor explícita)
            surface_container_lowest=p["SURFACE"],
            surface_container_low=p["SURFACE"],
            surface_container=p["SURFACE"],
            surface_container_high=p["SURFACE"],
            surface_tint=p["PRIMARY"],
            outline=p["FIELD_BORDER"],
            outline_variant=p["LINE"],
            # inverse_* são reaproveitados como fundo da página e "sucesso";
            # o Flutter usa inverse_surface/on_inverse_surface nos tooltips,
            # que ficam com fundo da página e texto principal (legível).
            inverse_surface=p["BG"],
            on_inverse_surface=p["INK"],
            inverse_primary=p["OK"],
        ),
    )


def tema_salvo(page: ft.Page) -> str:
    try:
        valor = page.client_storage.get(_CHAVE_TEMA)
    except Exception:  # noqa: BLE001
        valor = None
    return CLARO if valor == CLARO else ESCURO


def tema_atual(page: ft.Page) -> str:
    return CLARO if page.theme_mode == ft.ThemeMode.LIGHT else ESCURO


def aplicar(page: ft.Page, modo: str = None):
    page.theme = _theme(_CLARO)
    page.dark_theme = _theme(_ESCURO)
    page.theme_mode = ft.ThemeMode.LIGHT if (modo or tema_salvo(page)) == CLARO else ft.ThemeMode.DARK
    page.bgcolor = BG
    page.padding = 0
    page.fonts = dict(FONT_URLS)


def alternar(page: ft.Page) -> str:
    """Troca claro <-> escuro, guarda no navegador e devolve o novo modo."""
    novo = ESCURO if tema_atual(page) == CLARO else CLARO
    page.theme_mode = ft.ThemeMode.LIGHT if novo == CLARO else ft.ThemeMode.DARK
    try:
        page.client_storage.set(_CHAVE_TEMA, novo)
    except Exception:  # noqa: BLE001
        pass
    page.update()
    return novo


def display(texto: str, size: int = 18, weight=ft.FontWeight.BOLD, color: str = None, **kw) -> ft.Text:
    """Títulos, totais e números de destaque (Space Grotesk)."""
    return ft.Text(texto, font_family=FONT_DISPLAY, size=size, weight=weight, color=color or INK, **kw)


def card(content: ft.Control, padding: int = 14, expand=None) -> ft.Container:
    return ft.Container(
        content=content,
        bgcolor=SURFACE,
        border=ft.border.all(1, LINE),
        border_radius=RADIUS,
        padding=padding,
        expand=expand,
    )


def section_label(texto: str) -> ft.Text:
    return ft.Text(
        texto.upper(),
        style=ft.TextStyle(size=11, weight=ft.FontWeight.W_600, color=MUTED, letter_spacing=0.6),
    )


def mono(texto: str, size: int = 13, color: str = None) -> ft.Text:
    return ft.Text(texto, font_family=MONO, size=size, color=color or INK)


def pill(texto: str, cor: str) -> ft.Container:
    """Etiqueta de status (borda e texto na cor, fundo transparente)."""
    return ft.Container(
        content=ft.Text(texto, size=11, weight=ft.FontWeight.W_700, color=cor),
        border=ft.border.all(1, cor),
        border_radius=999,
        padding=ft.padding.symmetric(horizontal=8, vertical=2),
    )
