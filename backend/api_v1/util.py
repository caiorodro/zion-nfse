"""Auxiliares das rotas da API aberta."""

from fastapi import Query

from api_v1.esquemas import Erro

POR_PAGINA_PADRAO = 50
POR_PAGINA_MAX = 200


def paginar(itens: list, pagina: int, por_pagina: int) -> dict:
    total = len(itens)
    paginas = max(1, (total + por_pagina - 1) // por_pagina)
    inicio = (pagina - 1) * por_pagina
    return {"itens": itens[inicio:inicio + por_pagina], "total": total, "pagina": pagina,
            "por_pagina": por_pagina, "paginas": paginas}


def q_pagina():
    return Query(1, ge=1, description="Página (começa em 1).")


def q_por_pagina():
    return Query(POR_PAGINA_PADRAO, ge=1, le=POR_PAGINA_MAX, description="Itens por página (máx. 200).")


def respostas(*codigos: int) -> dict:
    """Documenta as respostas de erro de uma rota."""
    textos = {
        400: "Dados inválidos ou regra de negócio não atendida.",
        401: "Token ausente, inválido ou expirado.",
        403: "Credencial sem o escopo necessário (ou IP não liberado).",
        404: "Registro não encontrado.",
        409: "Conflito com o estado atual (ex.: duplicado, já transmitida, em uso).",
        422: "Rejeitada (ex.: Idempotency-Key reutilizada, falha na Sefin).",
        429: "Limite de requisições atingido (veja Retry-After).",
    }
    base = (401, 403, 429)
    return {c: {"model": Erro, "description": textos[c]} for c in sorted(set(base + codigos))}
