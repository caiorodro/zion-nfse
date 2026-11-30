"""Persistência da API aberta (v1): credenciais, log de acesso,
idempotência e lotes de emissão."""

from typing import List, Optional

from infra import db

_CAMPOS_CLIENTE = (
    "ID_API_CLIENTE, NOME, CLIENT_ID, SECRET_HASH, SECRET_FINAL, ESCOPOS, IPS_PERMITIDOS, "
    "ATIVO, CRIADO_EM, CRIADO_POR, ATUALIZADO_EM, ULTIMO_USO_EM, ULTIMO_IP"
)


class ApiRepository:
    # ------------------------------------------------------------ credenciais
    def listar_clientes(self) -> List[dict]:
        return db.query_all(f"SELECT {_CAMPOS_CLIENTE} FROM tb_api_cliente ORDER BY NOME")

    def buscar_cliente(self, id_api_cliente: int) -> Optional[dict]:
        return db.query_one(f"SELECT {_CAMPOS_CLIENTE} FROM tb_api_cliente WHERE ID_API_CLIENTE = %s",
                            (id_api_cliente,))

    def buscar_por_client_id(self, client_id: str) -> Optional[dict]:
        return db.query_one(f"SELECT {_CAMPOS_CLIENTE} FROM tb_api_cliente WHERE CLIENT_ID = %s",
                            (client_id,))

    def inserir_cliente(self, dados: dict) -> int:
        campos = list(dados)
        return db.execute(
            f"INSERT INTO tb_api_cliente ({', '.join(campos)}) VALUES ({', '.join(['%s'] * len(campos))})",
            tuple(dados[c] for c in campos),
        )

    def atualizar_cliente(self, id_api_cliente: int, dados: dict) -> None:
        sets = ", ".join(f"{c} = %s" for c in dados)
        db.execute(f"UPDATE tb_api_cliente SET {sets} WHERE ID_API_CLIENTE = %s",
                   (*dados.values(), id_api_cliente))

    def deletar_cliente(self, id_api_cliente: int) -> None:
        db.execute("DELETE FROM tb_api_idempotencia WHERE ID_API_CLIENTE = %s", (id_api_cliente,))
        db.execute("DELETE FROM tb_api_cliente WHERE ID_API_CLIENTE = %s", (id_api_cliente,))

    def registrar_uso(self, id_api_cliente: int, momento, ip: str) -> None:
        db.execute("UPDATE tb_api_cliente SET ULTIMO_USO_EM = %s, ULTIMO_IP = %s WHERE ID_API_CLIENTE = %s",
                   (momento, (ip or "")[:45] or None, id_api_cliente))

    # -------------------------------------------------------------------- log
    def registrar_log(self, dados: dict) -> None:
        campos = list(dados)
        db.execute(
            f"INSERT INTO tb_api_log ({', '.join(campos)}) VALUES ({', '.join(['%s'] * len(campos))})",
            tuple(dados[c] for c in campos),
        )

    def listar_log(self, id_api_cliente: int = 0, limite: int = 100) -> List[dict]:
        sql = ("SELECT l.ID_API_LOG, l.ID_API_CLIENTE, c.NOME, l.DATA_HORA, l.METODO, l.ROTA, "
               "l.STATUS_HTTP, l.DURACAO_MS, l.IP, l.ID_REQUISICAO FROM tb_api_log l "
               "LEFT JOIN tb_api_cliente c ON c.ID_API_CLIENTE = l.ID_API_CLIENTE")
        params: tuple = ()
        if id_api_cliente:
            sql += " WHERE l.ID_API_CLIENTE = %s"
            params = (id_api_cliente,)
        sql += " ORDER BY l.ID_API_LOG DESC LIMIT %s"
        return db.query_all(sql, (*params, int(limite)))

    def resumo_uso(self, desde) -> List[dict]:
        """Requisições e erros por credencial desde `desde`."""
        return db.query_all(
            "SELECT ID_API_CLIENTE, COUNT(*) AS N, SUM(STATUS_HTTP >= 400) AS ERROS "
            "FROM tb_api_log WHERE DATA_HORA >= %s GROUP BY ID_API_CLIENTE",
            (desde,),
        )

    def limpar_log(self, antes_de) -> None:
        db.execute("DELETE FROM tb_api_log WHERE DATA_HORA < %s", (antes_de,))

    def limpar_idempotencia(self, antes_de) -> None:
        db.execute("DELETE FROM tb_api_idempotencia WHERE CRIADO_EM < %s", (antes_de,))

    # ----------------------------------------------------------- idempotência
    def buscar_idempotencia(self, id_api_cliente: int, chave: str) -> Optional[dict]:
        return db.query_one(
            "SELECT ROTA, HASH_CORPO, STATUS_HTTP, RESPOSTA, CRIADO_EM FROM tb_api_idempotencia "
            "WHERE ID_API_CLIENTE = %s AND CHAVE = %s",
            (id_api_cliente, chave),
        )

    def reservar_idempotencia(self, id_api_cliente: int, chave: str, rota: str, hash_corpo: str,
                              momento) -> bool:
        """Reserva a chave (sem resposta ainda). False = já existia."""
        n = db.execute_count(
            "INSERT IGNORE INTO tb_api_idempotencia (ID_API_CLIENTE, CHAVE, ROTA, HASH_CORPO, CRIADO_EM) "
            "VALUES (%s, %s, %s, %s, %s)",
            (id_api_cliente, chave, rota, hash_corpo, momento),
        )
        return n == 1

    def concluir_idempotencia(self, id_api_cliente: int, chave: str, status_http: int,
                              resposta: str) -> None:
        db.execute(
            "UPDATE tb_api_idempotencia SET STATUS_HTTP = %s, RESPOSTA = %s "
            "WHERE ID_API_CLIENTE = %s AND CHAVE = %s",
            (status_http, resposta, id_api_cliente, chave),
        )

    def liberar_idempotencia(self, id_api_cliente: int, chave: str) -> None:
        db.execute("DELETE FROM tb_api_idempotencia WHERE ID_API_CLIENTE = %s AND CHAVE = %s",
                   (id_api_cliente, chave))

    # ------------------------------------------------------------------ lotes
    def inserir_lote(self, dados: dict) -> None:
        campos = list(dados)
        db.execute(
            f"INSERT INTO tb_api_lote ({', '.join(campos)}) VALUES ({', '.join(['%s'] * len(campos))})",
            tuple(dados[c] for c in campos),
        )

    def buscar_lote(self, id_lote: str) -> Optional[dict]:
        return db.query_one("SELECT * FROM tb_api_lote WHERE ID_LOTE = %s", (id_lote,))

    def atualizar_lote(self, id_lote: str, dados: dict) -> None:
        sets = ", ".join(f"{c} = %s" for c in dados)
        db.execute(f"UPDATE tb_api_lote SET {sets} WHERE ID_LOTE = %s", (*dados.values(), id_lote))

    def lotes_pendentes(self) -> List[dict]:
        """Lotes que não terminaram (o serviço reiniciou no meio)."""
        return db.query_all(
            "SELECT ID_LOTE FROM tb_api_lote WHERE STATUS IN ('PENDENTE', 'PROCESSANDO') ORDER BY CRIADO_EM"
        )
