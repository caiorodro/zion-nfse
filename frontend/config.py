"""Configuração do front Zion NFS-e."""

import os

# Endereço do back-end FastAPI usado pelo próprio front (chamadas server-side).
API_BASE_URL = os.getenv("ZION_NFSE_API", "http://127.0.0.1:8020")

# Base das URLs abertas no NAVEGADOR do usuário (DANFSe/XML via launch_url).
# Em produção, atrás do proxy: ZION_NFSE_BROWSER_API=https://SEU-DOMINIO/api
BROWSER_API_BASE_URL = os.getenv("ZION_NFSE_BROWSER_API", API_BASE_URL).rstrip("/")

# Porta em que o Flet serve a interface web.
WEB_PORT = int(os.getenv("ZION_NFSE_WEB_PORT", "8565"))

# Timeout padrão das chamadas HTTP ao back-end (segundos). Emissão e
# sincronização com o Cora podem demorar mais — usam timeout próprio.
HTTP_TIMEOUT = 20
HTTP_TIMEOUT_LONGO = 120
