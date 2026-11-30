"""Sub-aplicação da API aberta, montada em /v1 no app principal.

Tem documentação própria (/v1/docs, /v1/redoc, /v1/openapi.json) — as rotas
internas do sistema ficam fora dela. Atrás do nginx a API pública fica em
{API_PUBLIC_URL}/v1, por isso os links da documentação usam URL_BASE.
"""

import secrets
import sys
import time
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from api_v1 import erros, rotas_auth, rotas_clientes, rotas_contas, rotas_emitentes, rotas_grupos, rotas_nfse
from api_v1.seguranca import URL_BASE
from infra.repositories.apiRepository import ApiRepository
from infra.schema import agora

VERSAO = "1.0.0"
_RETENCAO_LOG = timedelta(days=90)

_TAGS = [
    {"name": "Autenticação", "description": "Geração do access token (OAuth2 client credentials)."},
    {"name": "Clientes", "description": "Tomadores da NFS-e."},
    {"name": "Emitentes", "description": "Prestadores (empresas que emitem a nota) e o certificado A1."},
    {"name": "Grupos de contas", "description": "Plano de contas: grupos (obrigatórios na conta) e subgrupos."},
    {"name": "Contas a receber e a pagar", "description": "Lançamentos financeiros, baixa, estorno e cancelamento."},
    {"name": "NFS-e", "description": "Emissão (individual e em lote), consulta, cancelamento, XML e PDF."},
]


def _descricao() -> str:
    texto = (Path(__file__).with_name("documentacao.md")).read_text(encoding="utf-8")
    return texto.replace("{URL_BASE}", URL_BASE)


def criar_app() -> FastAPI:
    app = FastAPI(
        title="Zion NFS-e — API aberta",
        version=VERSAO,
        description=_descricao(),
        openapi_tags=_TAGS,
        servers=[{"url": URL_BASE, "description": "Produção"}],
        # Montada em /v1 atrás do nginx (/api): sem isso o FastAPI põe "/v1"
        # como 1º servidor e o "Try it out" chamaria o endereço errado.
        root_path_in_servers=False,
        docs_url=None, redoc_url=None, openapi_url="/openapi.json",
        swagger_ui_oauth2_redirect_url=None,
    )
    erros.registrar(app)

    @app.middleware("http")
    async def _registro(request: Request, chamada):
        request.state.id_requisicao = secrets.token_hex(8)
        inicio = time.perf_counter()
        status_http = 500
        try:
            resposta = await chamada(request)
            status_http = resposta.status_code
        except Exception as ex:  # noqa: BLE001 — devolve no formato padrão
            resposta = await erros._erro_inesperado(request, ex)
        resposta.headers["X-Request-Id"] = request.state.id_requisicao
        limite = getattr(request.state, "limite", None)
        if limite:
            resposta.headers["X-RateLimit-Limit"] = str(limite[0])
            resposta.headers["X-RateLimit-Remaining"] = str(limite[1])
        caminho = request.url.path
        if not any(caminho.endswith(s) for s in ("/docs", "/redoc", "/openapi.json")):
            cli = getattr(request.state, "cliente_api", None)
            try:
                await run_in_threadpool(ApiRepository().registrar_log, {
                    "ID_API_CLIENTE": cli.ID_API_CLIENTE if cli else None,
                    "DATA_HORA": agora(),
                    "METODO": request.method[:8],
                    "ROTA": caminho[:255],
                    "STATUS_HTTP": status_http,
                    "DURACAO_MS": int((time.perf_counter() - inicio) * 1000),
                    "IP": (request.client.host if request.client else "")[:45] or None,
                    "ID_REQUISICAO": request.state.id_requisicao,
                })
            except Exception as ex:  # noqa: BLE001 — log não derruba a requisição
                print(f"[api-v1] falha ao gravar log: {ex}", file=sys.stderr)
        return resposta

    for modulo in (rotas_auth, rotas_clientes, rotas_emitentes, rotas_grupos, rotas_contas, rotas_nfse):
        app.include_router(modulo.router)

    @app.get("/", include_in_schema=False)
    def _raiz():
        return RedirectResponse(f"{URL_BASE}/docs")

    @app.get("/docs", include_in_schema=False)
    def _swagger() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url=f"{URL_BASE}/openapi.json", title="Zion NFS-e — API aberta (Swagger)",
            swagger_js_url="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui-bundle.js",
            swagger_css_url="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui.css",
            swagger_ui_parameters={"persistAuthorization": True, "docExpansion": "none",
                                   "defaultModelsExpandDepth": 0, "tryItOutEnabled": False},
        )

    @app.get("/redoc", include_in_schema=False)
    def _redoc() -> HTMLResponse:
        return get_redoc_html(openapi_url=f"{URL_BASE}/openapi.json", title="Zion NFS-e — API aberta",
                              redoc_js_url="https://cdn.jsdelivr.net/npm/redoc@2.1.5/bundles/redoc.standalone.js")

    return app


def ao_iniciar() -> None:
    """Chamado na subida do serviço: limpa logs antigos e retoma lotes."""
    from api_v1 import emissao

    try:
        repo = ApiRepository()
        repo.limpar_log(agora() - _RETENCAO_LOG)
        repo.limpar_idempotencia(agora() - timedelta(days=30))
    except Exception as ex:  # noqa: BLE001
        print(f"[api-v1] falha ao limpar log: {ex}", file=sys.stderr)
    emissao.retomar_pendentes()
