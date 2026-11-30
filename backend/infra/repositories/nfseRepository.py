"""Acesso a dados da tabela tb_nfse."""

from types import SimpleNamespace
from typing import List, Optional

from infra import db

_COLUNAS = (
    "n.ID_NFSE, n.ID_EMITENTE, n.ID_CLIENTE, n.ID_RECEBIMENTO, n.AMBIENTE, n.SERIE_DPS, "
    "n.NUMERO_DPS, n.ID_DPS, n.DATA_COMPETENCIA, n.DATA_EMISSAO, n.VALOR_SERVICO, "
    "n.ALIQUOTA_ISS, n.VALOR_ISS, n.COD_TRIB_NACIONAL, n.COD_TRIB_MUNICIPAL, n.COD_NBS, "
    "n.DESCRICAO_SERVICO, n.STATUS, n.CHAVE_ACESSO, n.NUMERO_NFSE, n.MENSAGEM_RETORNO, "
    "n.CONFIRMAR_DADOS, n.EMITENTE_CONFIRMADO, n.DESCRICAO_CONFIRMADA, "
    "n.CRIADO_EM, n.ATUALIZADO_EM, c.RAZAO_SOCIAL, c.CNPJ, "
    "e.RAZAO_SOCIAL AS EMITENTE_RAZAO, e.NOME_FANTASIA AS EMITENTE_FANTASIA, "
    "e.CNPJ AS EMITENTE_CNPJ"
)
_FROM = (
    " FROM tb_nfse n JOIN tb_cliente c ON c.ID_CLIENTE = n.ID_CLIENTE"
    " LEFT JOIN tb_emitente e ON e.ID_EMITENTE = n.ID_EMITENTE"
)

_CAMPOS_EDITAVEIS = (
    "ID_EMITENTE", "ID_CLIENTE", "ID_RECEBIMENTO", "DATA_COMPETENCIA", "VALOR_SERVICO",
    "ALIQUOTA_ISS", "VALOR_ISS", "COD_TRIB_NACIONAL", "COD_TRIB_MUNICIPAL", "COD_NBS",
    "DESCRICAO_SERVICO", "EMITENTE_CONFIRMADO", "DESCRICAO_CONFIRMADA",
)


class NfseRepository:
    def listar(self, texto: str, inicio, fim, status_nf, id_emitente=None) -> List[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE n.DATA_COMPETENCIA BETWEEN %s AND %s"
        params: list = [inicio, fim]
        if status_nf is not None:
            sql += " AND n.STATUS = %s"
            params.append(status_nf)
        if id_emitente:
            sql += " AND n.ID_EMITENTE = %s"
            params.append(id_emitente)
        for termo in (texto or "").split():
            sql += " AND (c.RAZAO_SOCIAL LIKE %s OR c.CNPJ LIKE %s OR n.NUMERO_NFSE LIKE %s)"
            like = f"%{termo}%"
            params += [like, like, like]
        sql += " ORDER BY n.DATA_COMPETENCIA DESC, n.ID_NFSE DESC LIMIT 500"
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)

    def para_exportacao(self, base: str, inicio, fim, ambiente: int, id_emitente=None,
                        incluir_canceladas: bool = True, com_xml: bool = False) -> List[SimpleNamespace]:
        """Notas autorizadas (e canceladas) do período, sem limite de linhas.
        base: 'competencia' (DATA_COMPETENCIA) ou 'emissao' (DATA_EMISSAO)."""
        coluna = "DATE(n.DATA_EMISSAO)" if base == "emissao" else "n.DATA_COMPETENCIA"
        status = (1, 3) if incluir_canceladas else (1,)
        sql = (
            "SELECT n.ID_NFSE, n.ID_EMITENTE, n.NUMERO_NFSE, n.CHAVE_ACESSO, n.STATUS, n.AMBIENTE, "
            "n.DATA_COMPETENCIA, n.DATA_EMISSAO, n.VALOR_SERVICO, n.VALOR_ISS, "
            "(n.XML_NFSE IS NOT NULL AND n.XML_NFSE <> '') AS TEM_XML, "
            + ("n.XML_NFSE, " if com_xml else "")
            + "c.RAZAO_SOCIAL, c.CNPJ, e.CNPJ AS EMITENTE_CNPJ, "
            "COALESCE(e.NOME_FANTASIA, e.RAZAO_SOCIAL) AS EMITENTE"
            + _FROM
            + f" WHERE {coluna} BETWEEN %s AND %s AND n.AMBIENTE = %s"
            f" AND n.STATUS IN ({', '.join(['%s'] * len(status))})"
        )
        params: list = [inicio, fim, ambiente, *status]
        if id_emitente:
            sql += " AND n.ID_EMITENTE = %s"
            params.append(id_emitente)
        sql += f" ORDER BY e.CNPJ, {coluna}, n.ID_NFSE"
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)

    def buscar(self, id_nfse: int) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE n.ID_NFSE = %s"
        return db.query_one(sql, (id_nfse,), map_cls=SimpleNamespace)

    def buscar_xml(self, id_nfse: int) -> Optional[dict]:
        return db.query_one(
            "SELECT XML_DPS, XML_NFSE, CHAVE_ACESSO FROM tb_nfse WHERE ID_NFSE = %s", (id_nfse,)
        )

    def inserir_in(self, conn, dados: dict, agora) -> int:
        campos = list(_CAMPOS_EDITAVEIS) + [
            "AMBIENTE", "CONFIRMAR_DADOS", "STATUS", "CRIADO_EM", "ATUALIZADO_EM"
        ]
        valores = [dados[c] for c in _CAMPOS_EDITAVEIS] + [
            dados["AMBIENTE"], int(dados.get("CONFIRMAR_DADOS") or 0), 0, agora, agora
        ]
        sql = (
            f"INSERT INTO tb_nfse ({', '.join(campos)}) "
            f"VALUES ({', '.join(['%s'] * len(campos))})"
        )
        return db.execute_in(conn, sql, tuple(valores))

    def atualizar_in(self, conn, id_nfse: int, dados: dict, agora) -> None:
        atribuicoes = ", ".join(f"{c} = %s" for c in _CAMPOS_EDITAVEIS)
        sql = f"UPDATE tb_nfse SET {atribuicoes}, ATUALIZADO_EM = %s WHERE ID_NFSE = %s"
        db.execute_in(
            conn, sql, tuple(dados[c] for c in _CAMPOS_EDITAVEIS) + (agora, id_nfse)
        )

    def gravar_campos(self, id_nfse: int, campos: dict, agora) -> None:
        """Atualiza só os campos informados (retorno da transmissão etc.)."""
        nomes = list(campos)
        atribuicoes = ", ".join(f"{c} = %s" for c in nomes)
        sql = f"UPDATE tb_nfse SET {atribuicoes}, ATUALIZADO_EM = %s WHERE ID_NFSE = %s"
        db.execute(sql, tuple(campos[c] for c in nomes) + (agora, id_nfse))

    def gravar_campos_in(self, conn, id_nfse: int, campos: dict, agora) -> None:
        nomes = list(campos)
        atribuicoes = ", ".join(f"{c} = %s" for c in nomes)
        sql = f"UPDATE tb_nfse SET {atribuicoes}, ATUALIZADO_EM = %s WHERE ID_NFSE = %s"
        db.execute_in(conn, sql, tuple(campos[c] for c in nomes) + (agora, id_nfse))

    def deletar_in(self, conn, id_nfse: int) -> None:
        db.execute_in(conn, "DELETE FROM tb_nfse WHERE ID_NFSE = %s", (id_nfse,))

    def nfse_do_recebimento(self, id_recebimento: int) -> Optional[dict]:
        return db.query_one(
            "SELECT ID_NFSE, STATUS FROM tb_nfse WHERE ID_RECEBIMENTO = %s AND STATUS <> 3 "
            "ORDER BY ID_NFSE DESC LIMIT 1",
            (id_recebimento,),
        )
