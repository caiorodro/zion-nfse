"""Idempotency-Key nas rotas POST que criam algo.

Mesma chave + mesmo corpo  -> devolve a resposta guardada (cabeçalho
                              Idempotent-Replayed: true), sem executar de novo.
Mesma chave + outro corpo  -> 422 (chave reutilizada).
Chave ainda em execução    -> 409 (tente de novo em instantes).
Erro 5xx não fica guardado: a mesma chave pode ser usada na nova tentativa.
As chaves valem por 30 dias.
"""

import hashlib
import json
from typing import Callable

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from api_v1.erros import ErroApi, corpo_erro
from infra.repositories.apiRepository import ApiRepository
from infra.schema import agora


def _hash(corpo) -> str:
    texto = json.dumps(jsonable_encoder(corpo), sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(texto.encode()).hexdigest()


def executar(request: Request, cli, chave, corpo, acao: Callable[[], object],
             status_sucesso: int = 200) -> JSONResponse:
    """Executa `acao` (que devolve o corpo da resposta) respeitando a chave."""
    if not chave:
        return JSONResponse(jsonable_encoder(acao()), status_code=status_sucesso)

    chave = chave.strip()
    if not (1 <= len(chave) <= 100):
        raise ErroApi(400, "idempotency_key_invalida", "Idempotency-Key deve ter de 1 a 100 caracteres.")
    rota = f"{request.method} {request.url.path}"
    h = _hash(corpo)
    repo = ApiRepository()

    if not repo.reservar_idempotencia(cli.ID_API_CLIENTE, chave, rota, h, agora()):
        ant = repo.buscar_idempotencia(cli.ID_API_CLIENTE, chave)
        if ant is None:  # liberada entre o INSERT e o SELECT: segue como nova
            return executar(request, cli, chave, corpo, acao, status_sucesso)
        if ant["ROTA"] != rota or ant["HASH_CORPO"] != h:
            raise ErroApi(422, "idempotency_key_reutilizada",
                          "Esta Idempotency-Key já foi usada com outra rota ou outro corpo.")
        if ant["STATUS_HTTP"] is None:
            raise ErroApi(409, "em_processamento",
                          "Uma requisição com esta Idempotency-Key ainda está em execução.",
                          cabecalhos={"Retry-After": "5"})
        return JSONResponse(json.loads(ant["RESPOSTA"] or "null"), status_code=int(ant["STATUS_HTTP"]),
                            headers={"Idempotent-Replayed": "true"})

    try:
        resultado = jsonable_encoder(acao())
        status_http = status_sucesso
    except ErroApi as ex:
        if ex.status >= 500:
            repo.liberar_idempotencia(cli.ID_API_CLIENTE, chave)
            raise
        resultado = corpo_erro(request, ex.status, ex.codigo, ex.mensagem, ex.extra)
        status_http = ex.status
    except HTTPException as ex:
        if ex.status_code >= 500:
            repo.liberar_idempotencia(cli.ID_API_CLIENTE, chave)
            raise
        from api_v1.erros import _CODIGOS

        msg = ex.detail if isinstance(ex.detail, str) else "Erro na requisição."
        resultado = corpo_erro(request, ex.status_code, _CODIGOS.get(ex.status_code, "erro"), msg)
        status_http = ex.status_code
    except Exception:
        repo.liberar_idempotencia(cli.ID_API_CLIENTE, chave)
        raise

    repo.concluir_idempotencia(cli.ID_API_CLIENTE, chave, status_http,
                               json.dumps(resultado, ensure_ascii=False, default=str))
    return JSONResponse(resultado, status_code=status_http)
