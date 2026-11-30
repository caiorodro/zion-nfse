"""Acesso a dados da tabela tb_emitente (um ou mais prestadores)."""

from types import SimpleNamespace
from typing import List, Optional

from infra import db
from models.emitente import Emitente

# Campos editáveis pela tela (o ID não entra no SET/INSERT).
_CAMPOS = tuple(c for c in Emitente.__dataclass_fields__ if c != "ID_EMITENTE")
_COLUNAS = "ID_EMITENTE, " + ", ".join(_CAMPOS) + ", CERT_ARQUIVO, CERT_SENHA"


class EmitenteRepository:
    def listar(self, so_ativos: bool = False) -> List[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS} FROM tb_emitente"
        if so_ativos:
            sql += " WHERE ATIVO = 1"
        sql += " ORDER BY PADRAO DESC, ATIVO DESC, RAZAO_SOCIAL"
        return db.query_all(sql, map_cls=SimpleNamespace)

    def buscar(self, id_emitente: Optional[int] = None) -> Optional[SimpleNamespace]:
        """Sem id, devolve o emitente padrão."""
        if not id_emitente:
            return self.buscar_padrao()
        sql = f"SELECT {_COLUNAS} FROM tb_emitente WHERE ID_EMITENTE = %s"
        return db.query_one(sql, (id_emitente,), map_cls=SimpleNamespace)

    def buscar_padrao(self) -> Optional[SimpleNamespace]:
        sql = (
            f"SELECT {_COLUNAS} FROM tb_emitente "
            "ORDER BY ATIVO DESC, PADRAO DESC, ID_EMITENTE LIMIT 1"
        )
        return db.query_one(sql, map_cls=SimpleNamespace)

    def cnpjs(self) -> set:
        """CNPJs de todos os emitentes (transferências entre contas próprias)."""
        return {r["CNPJ"] for r in db.query_all("SELECT CNPJ FROM tb_emitente")}

    def cnpj_em_uso(self, cnpj: str, ignorar_id: int = 0) -> bool:
        row = db.query_one(
            "SELECT 1 AS X FROM tb_emitente WHERE CNPJ = %s AND ID_EMITENTE <> %s",
            (cnpj, ignorar_id),
        )
        return row is not None

    def inserir(self, dados: dict) -> int:
        campos = [c for c in _CAMPOS if c in dados]
        sql = (
            f"INSERT INTO tb_emitente ({', '.join(campos)}) "
            f"VALUES ({', '.join(['%s'] * len(campos))})"
        )
        return db.execute(sql, tuple(dados[c] for c in campos))

    def atualizar(self, id_emitente: int, dados: dict) -> None:
        campos = [c for c in _CAMPOS if c in dados]
        atribuicoes = ", ".join(f"{c} = %s" for c in campos)
        sql = f"UPDATE tb_emitente SET {atribuicoes} WHERE ID_EMITENTE = %s"
        db.execute(sql, tuple(dados[c] for c in campos) + (id_emitente,))

    def definir_padrao(self, id_emitente: int) -> None:
        db.execute("UPDATE tb_emitente SET PADRAO = (ID_EMITENTE = %s)", (id_emitente,))

    def definir_certificado(self, id_emitente: int, arquivo: Optional[str],
                            senha_cifrada: Optional[str]) -> None:
        db.execute(
            "UPDATE tb_emitente SET CERT_ARQUIVO = %s, CERT_SENHA = %s WHERE ID_EMITENTE = %s",
            (arquivo, senha_cifrada, id_emitente),
        )

    def tem_nfse(self, id_emitente: int) -> bool:
        row = db.query_one(
            "SELECT 1 AS X FROM tb_nfse WHERE ID_EMITENTE = %s LIMIT 1", (id_emitente,)
        )
        return row is not None

    def deletar(self, id_emitente: int) -> None:
        db.execute("DELETE FROM tb_emitente WHERE ID_EMITENTE = %s", (id_emitente,))

    def reservar_numero_dps_in(self, conn, id_emitente: int) -> int:
        """Incrementa e devolve o próximo nº de DPS, com lock de linha."""
        row = db.query_one_in(
            conn,
            "SELECT ULTIMO_NUMERO_DPS FROM tb_emitente WHERE ID_EMITENTE = %s FOR UPDATE",
            (id_emitente,),
        )
        proximo = int(row["ULTIMO_NUMERO_DPS"] or 0) + 1
        db.execute_in(
            conn,
            "UPDATE tb_emitente SET ULTIMO_NUMERO_DPS = %s WHERE ID_EMITENTE = %s",
            (proximo, id_emitente),
        )
        return proximo
