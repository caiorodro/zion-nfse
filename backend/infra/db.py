"""Camada de infraestrutura de acesso a dados.

Pool de conexões MySQL via mysql-connector-python, com SQL parametrizado.
Mesmo padrão do backend Zion PDV Nativo: nenhum SQL específico de tabela mora
aqui — isso fica em infra/repositories/.
"""

import os
import threading
from contextlib import contextmanager

from mysql.connector import pooling

from base.env import env_obrigatoria, load_env

load_env()

DB_HOST = env_obrigatoria("DB_HOST")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = env_obrigatoria("DB_NAME")
DB_USER = env_obrigatoria("DB_USER")
DB_PASSWORD = env_obrigatoria("DB_PASSWORD")

# Cada processo worker do uvicorn tem o seu próprio pool; o total de conexões no
# MySQL é aproximadamente `workers × DB_POOL_SIZE`. Mantido pequeno de propósito.
_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "3"))

_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    """Cria o pool na primeira conexão pedida, não na importação do módulo."""
    global _pool

    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = pooling.MySQLConnectionPool(
                    pool_name="zion_nfse_pool",
                    pool_size=_POOL_SIZE,
                    pool_reset_session=True,
                    host=DB_HOST,
                    port=DB_PORT,
                    database=DB_NAME,
                    user=DB_USER,
                    password=DB_PASSWORD,
                    autocommit=False,
                    connection_timeout=10,
                    use_pure=True,
                )

    return _pool


@contextmanager
def get_connection():
    """Empresta uma conexão do pool para uma operação isolada.

    Testa a conexão antes de entregar (evita "MySQL server has gone away" em
    conexão ociosa) e devolve ao pool ao sair, com rollback em caso de exceção.
    """
    conn = _get_pool().get_connection()
    conn.ping(reconnect=True, attempts=2, delay=1)
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()  # devolve ao pool, não encerra de fato


@contextmanager
def transaction():
    """Para operações que precisam de múltiplos `execute` atômicos.

    Uso:
        with transaction() as conn:
            execute_in(conn, ...)
            execute_in(conn, ...)
        # commit automático ao sair sem exceção; rollback se algo levantar
    """
    conn = _get_pool().get_connection()
    conn.ping(reconnect=True, attempts=2, delay=1)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query_all(sql, params=(), map_cls=None):
    """Executa um SELECT e devolve todas as linhas (dict por linha)."""
    with get_connection() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(sql, params)
            rows = cursor.fetchall()
        finally:
            cursor.close()

    if map_cls is None:
        return rows
    return [map_cls(**row) for row in rows]


def query_one(sql, params=(), map_cls=None):
    """Executa um SELECT e devolve a primeira linha (ou None)."""
    rows = query_all(sql, params, map_cls=map_cls)
    return rows[0] if rows else None


def execute(sql, params=()):
    """Executa um INSERT/UPDATE/DELETE isolado, com commit automático.

    Devolve o lastrowid (útil em INSERTs com autoincrement).
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
            conn.commit()
            return cursor.lastrowid
        finally:
            cursor.close()


def execute_count(sql, params=()):
    """Como `execute`, mas devolve quantas linhas foram afetadas (UPDATE
    condicional usado como trava: 1 = esta chamada ganhou)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(sql, params)
            conn.commit()
            return cursor.rowcount
        finally:
            cursor.close()


# ---------------------------------------------------------------------------
# Variantes "_in": operam dentro de uma conexão/transação já aberta por quem
# chama (`with transaction() as conn:`). Não abrem conexão própria nem commitam.
# ---------------------------------------------------------------------------

def query_all_in(conn, sql, params=(), map_cls=None):
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(sql, params)
        rows = cursor.fetchall()
    finally:
        cursor.close()

    if map_cls is None:
        return rows
    return [map_cls(**row) for row in rows]


def query_one_in(conn, sql, params=(), map_cls=None):
    rows = query_all_in(conn, sql, params, map_cls=map_cls)
    return rows[0] if rows else None


def execute_in(conn, sql, params=()):
    """Como `execute`, mas roda na conexão/transação recebida, sem commit."""
    cursor = conn.cursor()
    try:
        cursor.execute(sql, params)
        return cursor.lastrowid
    finally:
        cursor.close()
