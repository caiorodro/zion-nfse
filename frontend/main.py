"""Zion NFS-e — front web em Flet (tema claro ou escuro, escolhido pelo usuário).

Login, recebimentos bancários (Cora/InfinitePay), notas de serviço (NFS-e
padrão nacional), contas a receber e a pagar, cadastros de clientes,
emitentes e usuários, e integrações.
"""

import flet as ft

import theme as T
from api import Api
from components.app_shell import ROTAS, build_shell
from config import WEB_PORT
from state import AppState
from views.api_view import build_api
from views.cliente_view import build_cliente
from views.contas_view import build_contas
from views.dashboard_view import build_dashboard
from views.emitente_view import build_emitente
from views.exportacao_view import build_exportacao
from views.grupos_view import build_grupos
from views.integracoes_view import build_integracoes
from views.login_view import build_login
from views.notas_view import build_notas
from views.recebimentos_view import build_recebimentos
from views.relatorios_view import build_dre, build_relatorio_contas
from views.usuario_view import build_usuarios

_INICIAL = "/painel"


def main(page: ft.Page):
    page.title = "Zion NFS-e"
    # Calendário (DatePicker) e demais textos do Flutter em português.
    page.locale_configuration = ft.LocaleConfiguration(
        supported_locales=[ft.Locale("pt", "BR")], current_locale=ft.Locale("pt", "BR"))
    T.aplicar(page)

    state = AppState()
    api = Api(state)

    def ir_para(rota: str):
        page.go(rota)

    def route_change(_):
        rota = page.route or _INICIAL
        page.views.clear()

        if not state.autenticado:
            if rota != "/login":
                page.route = "/login"
            page.views.append(build_login(page, state, api, ir_para))
            page.update()
            return

        if rota == "/login" or rota not in ROTAS:
            page.go(_INICIAL)
            return

        chave = rota.lstrip("/")
        if rota == "/painel":
            conteudo = build_dashboard(page, state, api, ir_para)
        elif rota == "/recebimentos":
            conteudo = build_recebimentos(page, state, api, ir_para)
        elif rota == "/notas":
            conteudo = build_notas(page, state, api)
        elif rota == "/contas":
            conteudo = build_contas(page, state, api, ir_para)
        elif rota == "/dre":
            conteudo = build_dre(page, state, api)
        elif rota == "/relatorio-contas":
            conteudo = build_relatorio_contas(page, state, api)
        elif rota == "/grupos":
            conteudo = build_grupos(page, state, api)
        elif rota == "/integracoes":
            conteudo = build_integracoes(page, state, api)
        elif rota == "/clientes":
            conteudo = build_cliente(page, state, api)
        elif rota == "/usuarios":
            conteudo = build_usuarios(page, state, api)
        elif rota == "/exportar-xml":
            conteudo = build_exportacao(page, state, api)
        elif rota == "/api":
            conteudo = build_api(page, state, api)
        else:
            conteudo = build_emitente(page, state, api)

        page.views.append(build_shell(page, state, chave, ir_para, conteudo, api=api))
        page.update()

    page.on_route_change = route_change
    page.go(page.route or _INICIAL)


if __name__ == "__main__":
    ft.app(target=main, view=ft.AppView.WEB_BROWSER, port=WEB_PORT, assets_dir="assets")
