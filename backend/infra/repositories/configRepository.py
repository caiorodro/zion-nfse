"""Acesso a tb_config (chave/valor)."""

from typing import Optional

from infra import db


def ler(chave: str) -> Optional[str]:
    row = db.query_one("SELECT VALOR FROM tb_config WHERE CHAVE = %s", (chave,))
    return row["VALOR"] if row else None


def gravar(chave: str, valor: Optional[str]) -> None:
    db.execute(
        "INSERT INTO tb_config (CHAVE, VALOR, ATUALIZADO_EM) VALUES (%s, %s, NOW()) "
        "ON DUPLICATE KEY UPDATE VALOR = VALUES(VALOR), ATUALIZADO_EM = NOW()",
        (chave, valor),
    )


def atualizado_em(chave: str):
    row = db.query_one("SELECT ATUALIZADO_EM FROM tb_config WHERE CHAVE = %s", (chave,))
    return row["ATUALIZADO_EM"] if row else None
