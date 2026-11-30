"""POST /v1/auth/token — troca client_id + client_secret por um access token.

Aceita o corpo em JSON ou em application/x-www-form-urlencoded (padrão
OAuth2), e também as credenciais por HTTP Basic (Authorization: Basic …).
"""

import base64
import binascii
import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Request

from api_v1.erros import ErroApi
from api_v1.esquemas import Erro, TokenEntrada, TokenSaida
from api_v1.seguranca import emitir_token

router = APIRouter(prefix="/auth", tags=["Autenticação"])

_CORPO_DOC = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": TokenEntrada.model_json_schema()},
            "application/x-www-form-urlencoded": {"schema": TokenEntrada.model_json_schema()},
        },
    }
}


@router.post(
    "/token",
    response_model=TokenSaida,
    summary="Gerar access token",
    description=(
        "Troca as credenciais da integração por um **access token** (JWT) válido por **1 hora**.\n\n"
        "Envie `client_id` e `client_secret` no corpo (JSON ou formulário) **ou** por HTTP Basic "
        "(`Authorization: Basic base64(client_id:client_secret)`).\n\n"
        "Guarde o token e reutilize-o até perto de expirar — não peça um token por requisição "
        "(o pedido de token é limitado a 10 por minuto por IP)."
    ),
    responses={400: {"model": Erro}, 401: {"model": Erro, "description": "Credencial inválida ou inativa."},
               403: {"model": Erro, "description": "IP não liberado."}, 429: {"model": Erro}},
    openapi_extra=_CORPO_DOC,
)
async def token(request: Request) -> dict:
    tipo = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    bruto = await request.body()
    dados: dict = {}
    try:
        if tipo == "application/json" and bruto:
            dados = json.loads(bruto)
            if not isinstance(dados, dict):
                raise ValueError
        elif bruto:
            dados = {k: v[0] for k, v in parse_qs(bruto.decode("utf-8")).items()}
    except (ValueError, UnicodeDecodeError):
        raise ErroApi(400, "requisicao_invalida", "Corpo inválido: envie JSON ou formulário.")

    client_id, client_secret = dados.get("client_id"), dados.get("client_secret")
    autorizacao = request.headers.get("authorization") or ""
    if autorizacao.lower().startswith("basic "):
        try:
            par = base64.b64decode(autorizacao[6:].strip()).decode("utf-8")
            client_id, _, client_secret = par.partition(":")
        except (binascii.Error, UnicodeDecodeError):
            raise ErroApi(400, "requisicao_invalida", "Cabeçalho Basic inválido.")

    grant = dados.get("grant_type") or "client_credentials"
    if grant != "client_credentials":
        raise ErroApi(400, "grant_type_invalido", "grant_type deve ser client_credentials.")
    if not client_id or not client_secret:
        raise ErroApi(400, "requisicao_invalida", "Informe client_id e client_secret.")

    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(emitir_token, request, str(client_id), str(client_secret),
                                   str(dados.get("scope") or ""))
