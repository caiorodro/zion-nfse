from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api_v1.app import ao_iniciar as api_v1_ao_iniciar
from api_v1.app import criar_app as criar_api_v1
from cfg.config import Config
from infra.schema import garantir_colunas
from routes.routeApiCliente import router as router_api_cliente
from routes.routeAuth import router as router_auth
from routes.routeCliente import router as router_cliente
from routes.routeConta import router as router_conta
from routes.routeCora import router as router_cora
from routes.routeCora import router_pagar
from routes.routeDashboard import router as router_dashboard
from routes.routeEmitente import router as router_emitente
from routes.routeEmitente import router_pub as router_emitente_pub
from routes.routeGrupoConta import router as router_grupo_conta
from routes.routeInfinitePay import router as router_infinitepay
from routes.routeNfse import router as router_nfse
from routes.routeNfse import router_pub as router_nfse_pub
from routes.routePicPay import router as router_picpay
from routes.routeRecebimento import router as router_recebimento
from routes.routeRelatorio import router as router_relatorio
from routes.routeRelatorio import router_pub as router_relatorio_pub
from routes.routeUsuario import router as router_usuario
from routes.routeWhatsapp import router as router_whatsapp


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Cria tabelas/colunas e os dados iniciais antes de servir requisições.
    garantir_colunas()
    api_v1_ao_iniciar()
    yield


app = FastAPI(
    title="Zion NFS-e Service",
    description="Back-end de emissão de NFS-e (padrão nacional), contas a receber/pagar e "
                "conciliação bancária (Cora, InfinitePay e PicPay).",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=Config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router_auth)
app.include_router(router_cliente)
app.include_router(router_emitente)
app.include_router(router_emitente_pub)
app.include_router(router_recebimento)
app.include_router(router_nfse)
app.include_router(router_nfse_pub)
app.include_router(router_conta)
app.include_router(router_grupo_conta)
app.include_router(router_relatorio)
app.include_router(router_relatorio_pub)
app.include_router(router_dashboard)
app.include_router(router_usuario)
app.include_router(router_cora)
app.include_router(router_pagar)
app.include_router(router_infinitepay)
app.include_router(router_picpay)
app.include_router(router_whatsapp)
app.include_router(router_api_cliente)

# API aberta para integrações (documentação própria em /v1/docs)
app.mount("/v1", criar_api_v1())


@app.get("/health", tags=["infra"])
def health() -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run("main:app", host=Config.API_HOST, port=Config.API_PORT, reload=False)
