"""Acesso a dados da tabela tb_conta (contas a receber e a pagar)."""

from datetime import timedelta
from types import SimpleNamespace
from typing import List, Optional

from infra import db

_COLUNAS = (
    "k.ID_CONTA, k.TIPO, k.ID_EMITENTE, k.ID_CLIENTE, k.NOME_PESSOA, k.DOC_PESSOA, "
    "k.DESCRICAO, k.ID_GRUPO, k.ID_SUBGRUPO, k.DATA_LANCAMENTO, k.DATA_VENCIMENTO, k.VALOR, "
    "k.DATA_PAGAMENTO, k.VALOR_PAGO, k.STATUS, k.ORIGEM, k.ID_NFSE, k.ID_RECEBIMENTO, "
    "k.ID_EXTERNO, k.COBRANCA_ID, k.LINK_PAGAMENTO, k.OBSERVACAO, "
    "k.EMITIR_AO_RECEBER, k.DESCRICAO_NFSE, k.NFSE_AUTO_MSG, "
    "k.COBRANCA_ORIGEM, k.PAGAMENTO_TOKEN, k.BOLETO_URL, k.LINHA_DIGITAVEL, k.PIX_EMV, "
    "k.COBRANCA_VENCIMENTO, k.WHATSAPP_ENVIADO_EM, c.TELEFONE AS TELEFONE_CLIENTE, "
    "c.EMAIL AS EMAIL_CLIENTE, "
    "c.RAZAO_SOCIAL, c.CNPJ, e.RAZAO_SOCIAL AS EMITENTE_RAZAO, "
    "e.NOME_FANTASIA AS EMITENTE_FANTASIA, n.NUMERO_NFSE, n.STATUS AS STATUS_NFSE, "
    "g.NOME AS GRUPO, s.NOME AS SUBGRUPO"
)
_FROM = (
    " FROM tb_conta k"
    " LEFT JOIN tb_cliente c ON c.ID_CLIENTE = k.ID_CLIENTE"
    " LEFT JOIN tb_emitente e ON e.ID_EMITENTE = k.ID_EMITENTE"
    " LEFT JOIN tb_nfse n ON n.ID_NFSE = k.ID_NFSE"
    " LEFT JOIN tb_grupo_conta g ON g.ID_GRUPO = k.ID_GRUPO"
    " LEFT JOIN tb_subgrupo_conta s ON s.ID_SUBGRUPO = k.ID_SUBGRUPO"
)

class ContaRepository:
    def listar(self, tipo: str, inicio, fim, situacao: str, texto: str, hoje,
               id_emitente=None, id_grupo=None) -> List[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE k.TIPO = %s AND k.DATA_VENCIMENTO BETWEEN %s AND %s"
        params: list = [tipo, inicio, fim]
        if situacao == "aberta":
            sql += " AND k.STATUS = 0"
        elif situacao == "vencida":
            sql += " AND k.STATUS = 0 AND k.DATA_VENCIMENTO < %s"
            params.append(hoje)
        elif situacao == "paga":
            sql += " AND k.STATUS = 1"
        elif situacao == "cancelada":
            sql += " AND k.STATUS = 2"
        else:
            sql += " AND k.STATUS <> 2"
        if id_emitente:
            sql += " AND k.ID_EMITENTE = %s"
            params.append(id_emitente)
        if id_grupo:
            sql += " AND k.ID_GRUPO = %s"
            params.append(id_grupo)
        # Cada pedaço digitado precisa aparecer (em qualquer parte) em algum dos
        # campos: "mens nov" acha "Mensalidade novembro". A collation *_ai_ci
        # ignora maiúsculas e acentos.
        for termo in (texto or "").split():
            campos = ["k.DESCRICAO", "k.NOME_PESSOA", "c.RAZAO_SOCIAL", "c.NOME_FANTASIA",
                      "g.NOME", "s.NOME", "k.OBSERVACAO", "n.NUMERO_NFSE"]
            esc = termo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            vals = [f"%{esc}%"] * len(campos)
            digitos = "".join(ch for ch in termo if ch.isdigit())
            if digitos:   # CPF/CNPJ com ou sem pontuação
                campos += ["k.DOC_PESSOA", "c.CNPJ"]
                vals += [f"%{digitos}%"] * 2
            sql += " AND (" + " OR ".join(f"{c} LIKE %s" for c in campos) + ")"
            params += vals
        sql += " ORDER BY k.DATA_VENCIMENTO, k.ID_CONTA LIMIT 1000"
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)

    def buscar(self, id_conta: int) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE k.ID_CONTA = %s"
        return db.query_one(sql, (id_conta,), map_cls=SimpleNamespace)

    def _um(self, where: str, params: tuple) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE {where} ORDER BY k.ID_CONTA LIMIT 1"
        return db.query_one(sql, params, map_cls=SimpleNamespace)

    def por_nfse(self, id_nfse: int) -> Optional[SimpleNamespace]:
        return self._um("k.ID_NFSE = %s AND k.STATUS <> 2", (id_nfse,))

    def por_recebimento(self, id_recebimento: int) -> Optional[SimpleNamespace]:
        return self._um("k.ID_RECEBIMENTO = %s", (id_recebimento,))

    def por_cobranca(self, cobranca_id: str) -> Optional[SimpleNamespace]:
        return self._um("k.COBRANCA_ID = %s", (cobranca_id,))

    def por_token_pagamento(self, token: str) -> Optional[SimpleNamespace]:
        return self._um("k.PAGAMENTO_TOKEN = %s", (token,))

    def receber_cobranca_paga_sem_recebimento(self, id_cliente: int, valor: float,
                                              origem: str) -> Optional[SimpleNamespace]:
        """Conta já baixada pelo webhook da cobrança (`origem`) que ainda espera
        o crédito do extrato: mesmo cliente e mesmo valor pago."""
        return self._um(
            "k.TIPO = 'R' AND k.STATUS = 1 AND k.ID_RECEBIMENTO IS NULL "
            "AND k.COBRANCA_ORIGEM = %s AND k.ID_CLIENTE = %s AND k.VALOR_PAGO = %s",
            (origem, id_cliente, valor),
        )

    def existe_externo(self, id_externo: str) -> bool:
        row = db.query_one("SELECT 1 AS X FROM tb_conta WHERE ID_EXTERNO = %s", (id_externo,))
        return row is not None

    def receber_aberta_do_cliente(self, id_cliente: int, valor: float) -> Optional[SimpleNamespace]:
        """Conta a receber aberta do cliente com o mesmo valor (a mais antiga)."""
        return self._um(
            "k.TIPO = 'R' AND k.STATUS = 0 AND k.ID_RECEBIMENTO IS NULL "
            "AND k.ID_CLIENTE = %s AND k.VALOR = %s",
            (id_cliente, valor),
        )

    def pagar_aberta_compativel(self, valor: float, data, doc: str) -> Optional[SimpleNamespace]:
        """Conta a pagar aberta com o mesmo valor e vencimento perto da saída
        (10 dias para cada lado); se o fornecedor tiver documento, ele precisa bater."""
        return self._um(
            "k.TIPO = 'P' AND k.STATUS = 0 AND k.ID_EXTERNO IS NULL AND k.VALOR = %s "
            "AND k.DATA_VENCIMENTO BETWEEN %s AND %s "
            "AND (k.DOC_PESSOA IS NULL OR k.DOC_PESSOA = '' OR k.DOC_PESSOA = %s)",
            (valor, data - timedelta(days=10), data + timedelta(days=10), doc or ""),
        )

    def inserir(self, dados: dict) -> int:
        campos = list(dados)
        sql = (
            f"INSERT INTO tb_conta ({', '.join(campos)}) "
            f"VALUES ({', '.join(['%s'] * len(campos))})"
        )
        return db.execute(sql, tuple(dados[c] for c in campos))

    def gravar_campos(self, id_conta: int, campos: dict, agora) -> None:
        nomes = list(campos)
        atribuicoes = ", ".join(f"{c} = %s" for c in nomes)
        sql = f"UPDATE tb_conta SET {atribuicoes}, ATUALIZADO_EM = %s WHERE ID_CONTA = %s"
        db.execute(sql, tuple(campos[c] for c in nomes) + (agora, id_conta))

    def reivindicar_emissao(self, id_conta: int, agora) -> bool:
        """Passa a emissão automática para "emitindo" se ela estava aguardando
        (ou falhou). Só uma chamada ganha: protege de webhook repetido."""
        return db.execute_count(
            "UPDATE tb_conta SET EMITIR_AO_RECEBER = 2, ATUALIZADO_EM = %s "
            "WHERE ID_CONTA = %s AND EMITIR_AO_RECEBER IN (1, 4)",
            (agora, id_conta),
        ) == 1

    def deletar(self, id_conta: int) -> None:
        db.execute("DELETE FROM tb_conta WHERE ID_CONTA = %s", (id_conta,))
