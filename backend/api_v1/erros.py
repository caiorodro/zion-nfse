"""Formato único de erro da API aberta:

    {"erro": {"status": 404, "codigo": "nao_encontrado",
              "mensagem": "Cliente não encontrado.", "id_requisicao": "…"}}

Erros de validação do corpo trazem também "campos": [{"campo", "mensagem"}].
As regras de negócio (views) levantam HTTPException com a mensagem em
português; aqui elas ganham o código conforme o status HTTP.
"""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_CODIGOS = {
    400: "requisicao_invalida",
    401: "nao_autenticado",
    403: "sem_permissao",
    404: "nao_encontrado",
    405: "metodo_nao_permitido",
    409: "conflito",
    413: "corpo_grande_demais",
    422: "rejeitada",
    429: "limite_excedido",
    500: "erro_interno",
    502: "falha_externa",
    503: "indisponivel",
}


class ErroApi(Exception):
    def __init__(self, status: int, codigo: str, mensagem: str, cabecalhos: dict = None, extra: dict = None):
        super().__init__(mensagem)
        self.status = status
        self.codigo = codigo
        self.mensagem = mensagem
        self.cabecalhos = cabecalhos or {}
        self.extra = extra or {}


def corpo_erro(request: Request, status: int, codigo: str, mensagem: str, extra: dict = None) -> dict:
    erro = {"status": status, "codigo": codigo, "mensagem": mensagem}
    erro.update(extra or {})
    rid = getattr(request.state, "id_requisicao", None)
    if rid:
        erro["id_requisicao"] = rid
    return {"erro": erro}


def _resposta(request, status, codigo, mensagem, cabecalhos=None, extra=None) -> JSONResponse:
    return JSONResponse(corpo_erro(request, status, codigo, mensagem, extra), status_code=status,
                        headers=cabecalhos or None)


async def _erro_api(request: Request, ex: ErroApi):
    return _resposta(request, ex.status, ex.codigo, ex.mensagem, ex.cabecalhos, ex.extra)


async def _erro_http(request: Request, ex: StarletteHTTPException):
    msg = ex.detail if isinstance(ex.detail, str) else "Erro na requisição."
    if ex.status_code == 404 and msg == "Not Found":
        msg = "Rota não encontrada. Confira o caminho na documentação (/v1/docs)."
    elif ex.status_code == 405:
        msg = "Método não permitido nesta rota."
    return _resposta(request, ex.status_code, _CODIGOS.get(ex.status_code, "erro"), msg,
                     getattr(ex, "headers", None))


def _nome_campo(loc) -> str:
    partes = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(partes) or "corpo"


_TRADUCOES = {
    "missing": "campo obrigatório",
    "int_parsing": "deve ser um número inteiro",
    "float_parsing": "deve ser um número",
    "bool_parsing": "deve ser true ou false",
    "string_too_long": "texto longo demais",
    "string_too_short": "texto curto demais",
    "json_invalid": "JSON inválido",
    "model_attributes_type": "deve ser um objeto JSON",
    "list_type": "deve ser uma lista",
    "too_long": "itens demais",
    "too_short": "itens de menos",
    "extra_forbidden": "campo desconhecido",
    "literal_error": "valor não permitido",
    "greater_than": "valor baixo demais",
    "greater_than_equal": "valor baixo demais",
    "less_than_equal": "valor alto demais",
}


async def _erro_validacao(request: Request, ex: RequestValidationError):
    campos = []
    for e in ex.errors():
        msg = _TRADUCOES.get(e.get("type"), e.get("msg", "valor inválido"))
        ctx = e.get("ctx") or {}
        if e.get("type") == "literal_error" and ctx.get("expected"):
            msg += f" (use {ctx['expected']})"
        if e.get("type") in ("too_long", "string_too_long") and ctx.get("max_length") is not None:
            msg += f" (máximo {ctx['max_length']})"
        campos.append({"campo": _nome_campo(e.get("loc", ())), "mensagem": msg})
    resumo = "; ".join(f'{c["campo"]}: {c["mensagem"]}' for c in campos[:5])
    return _resposta(request, 400, "validacao", f"Dados inválidos — {resumo}.", extra={"campos": campos})


async def _erro_inesperado(request: Request, ex: Exception):
    import sys
    import traceback

    traceback.print_exception(ex, file=sys.stderr)
    return _resposta(request, 500, "erro_interno",
                     "Erro interno. Informe o id_requisicao ao suporte.")


def registrar(app) -> None:
    app.add_exception_handler(ErroApi, _erro_api)
    app.add_exception_handler(StarletteHTTPException, _erro_http)
    app.add_exception_handler(RequestValidationError, _erro_validacao)
    app.add_exception_handler(Exception, _erro_inesperado)
