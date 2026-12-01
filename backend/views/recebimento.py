"""Recebimentos bancários (Cora e InfinitePay): sincroniza as entradas do
extrato, monta o cadastro de clientes a partir dos pagadores, alimenta o
contas a receber/pagar e lista o que falta faturar.

Cadastro automático do pagador (só quando há CPF/CNPJ no extrato):
  1. já existe cliente com o documento -> vincula;
  2. CNPJ -> consulta pública (BrasilAPI) para razão social e endereço;
  3. sem endereço -> usa o endereço padrão (o do emitente padrão).
Sem documento no extrato, o usuário cadastra pelo botão "Salvar cliente".
Entradas cujo pagador é um dos emitentes (transferência entre contas) são
gravadas já como ignoradas.
"""

import sys

from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status

from base.documento import documento_valido, so_digitos
from base.qBase import qBase
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.recebimentoRepository import RecebimentoRepository
from infra.schema import agora
from integracoes import cora
from integracoes.consultaPublica import consultar_cnpj
from models.cliente import Cliente, ClienteDoRecebimento
from views.cliente import ClienteView
from views.conta import ContaView

_SITUACOES = {"", "pendente", "emitida", "ignorada"}
_ORIGENS = {"", "CORA", "INFINITEPAY", "PICPAY"}


def _data_cora(valor: str) -> datetime:
    """createdAt do Cora: '2023-04-06T09:00:00+00' (offset às vezes sem minutos)."""
    texto = (valor or "").strip()
    if texto.endswith("Z"):
        texto = texto[:-1] + "+00:00"
    if len(texto) >= 3 and texto[-3] in "+-" and texto[-2:].isdigit():
        texto += ":00"
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        return agora()
    if dt.tzinfo is not None:
        # Guarda no horário de Brasília, sem fuso (padrão do restante do banco).
        dt = dt.astimezone(timezone(timedelta(hours=-3))).replace(tzinfo=None)
    return dt


def _parse_data(texto: str, campo: str) -> date:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"Data {campo} inválida (use AAAA-MM-DD).")


class RecebimentoView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = RecebimentoRepository()
        self._clientes = ClienteRepository()
        self._emitente = EmitenteRepository()

    # --------------------------------------------------------------- listar
    def _para_dict(self, r) -> dict:
        if r.IGNORADO:
            situacao = "IGNORADO"
        elif r.STATUS_NFSE == 1:
            situacao = "NFSE_EMITIDA"
        elif r.STATUS_NFSE in (0, 2):
            situacao = "NFSE_RASCUNHO" if r.STATUS_NFSE == 0 else "NFSE_REJEITADA"
        else:
            situacao = "PENDENTE"
        return {
            "ID_RECEBIMENTO": r.ID_RECEBIMENTO,
            "ORIGEM": r.ORIGEM,
            "DATA_RECEBIMENTO": r.DATA_RECEBIMENTO.strftime("%d/%m/%Y %H:%M"),
            "VALOR": self.qBase.toFloat(r.VALOR),
            "TIPO_TRANSACAO": r.TIPO_TRANSACAO,
            "DESCRICAO": r.DESCRICAO,
            "NOME_PAGADOR": r.NOME_PAGADOR,
            "DOC_PAGADOR": r.DOC_PAGADOR,
            "ID_CLIENTE": r.ID_CLIENTE,
            "RAZAO_SOCIAL": r.RAZAO_SOCIAL,
            "ID_NFSE": r.ID_NFSE,
            "NUMERO_NFSE": r.NUMERO_NFSE,
            "SITUACAO": situacao,
        }

    def listar(self, inicio: str, fim: str, situacao: str = "", origem: str = "") -> dict:
        d_ini, d_fim = _parse_data(inicio, "inicial"), _parse_data(fim, "final")
        if situacao not in _SITUACOES:
            raise HTTPException(status_code=400, detail="Situação inválida.")
        if origem not in _ORIGENS:
            raise HTTPException(status_code=400, detail="Origem inválida.")
        rows = self._repo.listar(d_ini, d_fim + timedelta(days=1), situacao, origem)
        itens = [self._para_dict(r) for r in rows]
        return {
            "itens": itens,
            "total": round(sum(i["VALOR"] for i in itens), 2),
            "quantidade": len(itens),
        }

    # ----------------------------------------------------------- sincronizar
    def _cliente_para_pagador(self, nome: str, doc: str, endereco_padrao, origem: str = "CORA",
                              email: str = None, telefone: str = None) -> tuple:
        """(id_cliente, criado?) para o pagador. Cria o cadastro se preciso."""
        existente = self._clientes.buscar_por_documento(doc)
        if existente is not None:
            return existente.ID_CLIENTE, False

        # Cadastrado antes só pelo nome (importação do CSV do extrato): completa o documento.
        mesmo_nome = self._clientes.buscar_sem_documento_por_nome((nome or "").strip())
        if mesmo_nome is not None:
            self._clientes.definir_documento(mesmo_nome.ID_CLIENTE, doc, agora())
            return mesmo_nome.ID_CLIENTE, False

        dados_rf = consultar_cnpj(doc) if len(doc) == 14 else None

        c = Cliente(RAZAO_SOCIAL=(nome or "").upper() or f"PAGADOR {doc}", CNPJ=doc,
                    ORIGEM=origem, EMAIL=email or None, TELEFONE=telefone or None)
        if dados_rf:
            c.RAZAO_SOCIAL = dados_rf["RAZAO_SOCIAL"] or c.RAZAO_SOCIAL
            c.NOME_FANTASIA = dados_rf["NOME_FANTASIA"] or None
            c.EMAIL = c.EMAIL or dados_rf["EMAIL"] or None
            c.TELEFONE = c.TELEFONE or dados_rf["TELEFONE"] or None
            if dados_rf["ENDERECO"] and dados_rf["COD_MUNICIPIO"]:
                for campo in ("ENDERECO", "NUMERO_ENDERECO", "COMPLEMENTO", "BAIRRO",
                              "CEP", "MUNICIPIO", "COD_MUNICIPIO", "UF"):
                    setattr(c, campo, dados_rf[campo] or None)

        if not c.ENDERECO and endereco_padrao is not None:
            e = endereco_padrao
            c.ENDERECO, c.NUMERO_ENDERECO = e.ENDERECO, e.NUMERO_ENDERECO
            c.COMPLEMENTO, c.BAIRRO, c.CEP = e.COMPLEMENTO, e.BAIRRO, e.CEP
            c.MUNICIPIO, c.COD_MUNICIPIO, c.UF = e.MUNICIPIO, e.COD_MUNICIPIO, e.UF
        if not c.EMAIL and endereco_padrao is not None:
            c.EMAIL = endereco_padrao.EMAIL
        if not c.TELEFONE and endereco_padrao is not None:
            c.TELEFONE = endereco_padrao.TELEFONE

        dados = ClienteView().normalizar(c)
        return self._clientes.inserir(dados, agora()), True

    def sincronizar(self, inicio: str, fim: str, criar_clientes: bool = True,
                    lancar_financeiro: bool = True) -> dict:
        d_ini, d_fim = _parse_data(inicio, "inicial"), _parse_data(fim, "final")
        if d_fim < d_ini:
            raise HTTPException(status_code=400, detail="Data final anterior à inicial.")

        try:
            entries = cora.entradas(d_ini, d_fim)
        except cora.CoraErro as ex:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(ex))

        emitente = self._emitente.buscar_padrao()
        cnpjs_proprios = self._emitente.cnpjs()
        novos = ignorados = clientes_criados = ja_existentes = 0
        cache_clientes: dict = {}
        novos_ids: list = []

        for e in entries:
            if (e.get("type") or "").upper() != "CREDIT":
                continue
            cora_id = str(e.get("id") or "")
            if not cora_id or self._repo.existe_cora(cora_id):
                ja_existentes += 1
                continue

            trx = e.get("transaction") or {}
            cp = trx.get("counterParty") or {}
            doc = so_digitos(cp.get("identity"))
            if doc and not documento_valido(doc):
                doc = ""
            nome = (cp.get("name") or "").strip()

            proprio = bool(doc) and doc in cnpjs_proprios
            id_cliente = None
            if doc and not proprio and criar_clientes:
                if doc not in cache_clientes:
                    cache_clientes[doc], criado = self._cliente_para_pagador(nome, doc, emitente)
                    clientes_criados += int(criado)
                id_cliente = cache_clientes[doc]
            elif doc and not proprio:
                existente = self._clientes.buscar_por_documento(doc)
                id_cliente = existente.ID_CLIENTE if existente else None

            novos_ids.append(self._repo.inserir({
                "ORIGEM": "CORA",
                "CORA_ID": cora_id[:80],
                "CORA_TRANSACAO_ID": str(trx.get("id") or "")[:80] or None,
                "DATA_RECEBIMENTO": _data_cora(e.get("createdAt")),
                "VALOR": round(int(e.get("amount") or 0) / 100, 2),
                "TIPO_TRANSACAO": (trx.get("type") or "")[:30] or None,
                "DESCRICAO": (trx.get("description") or "")[:255] or None,
                "NOME_PAGADOR": nome[:150] or None,
                "DOC_PAGADOR": doc or None,
                "ID_CLIENTE": id_cliente,
                "IGNORADO": 1 if proprio else 0,
                "CRIADO_EM": agora(),
            }))
            novos += 1
            ignorados += int(proprio)

        resultado = {
            "lidos": len(entries),
            "novos": novos,
            "ja_existentes": ja_existentes,
            "ignorados": ignorados,
            "clientes_criados": clientes_criados,
            "contas_baixadas": 0,
            "contas_lancadas": 0,
            "pagamentos_lancados": 0,
            "aviso": None,
        }
        if lancar_financeiro:
            self._lancar_entradas(novos_ids, resultado)
            self._lancar_saidas(d_ini, d_fim, cnpjs_proprios, resultado)
        return resultado

    # ------------------------------------------------------------ financeiro
    def _lancar_entradas(self, ids: list, resultado: dict) -> None:
        contas = ContaView()
        for id_rec in ids:
            rec = self._repo.buscar(id_rec)
            try:
                feito = contas.conciliar_credito(rec)
            except Exception as ex:  # noqa: BLE001
                print(f"[financeiro] recebimento {id_rec}: {ex}", file=sys.stderr)
                continue
            if feito == "baixada":
                resultado["contas_baixadas"] += 1
            elif feito == "lancada":
                resultado["contas_lancadas"] += 1

    def _lancar_saidas(self, d_ini: date, d_fim: date, cnpjs_proprios: set,
                       resultado: dict) -> None:
        """Débitos do Cora -> contas a pagar. Uma falha aqui não desfaz as
        entradas já gravadas: vira aviso no resultado."""
        try:
            saidas = cora.saidas(d_ini, d_fim)
        except cora.CoraErro as ex:
            resultado["aviso"] = f"Saídas do Cora não lidas: {ex}"
            return
        contas = ContaView()
        for e in saidas:
            if (e.get("type") or "").upper() != "DEBIT" or not e.get("id"):
                continue
            trx = e.get("transaction") or {}
            cp = trx.get("counterParty") or {}
            doc = so_digitos(cp.get("identity"))
            if doc and not documento_valido(doc):
                doc = ""
            if doc and doc in cnpjs_proprios:
                continue  # transferência entre contas próprias
            try:
                feito = contas.lancar_debito(
                    f"CORA:{e['id']}"[:100],
                    _data_cora(e.get("createdAt")).date(),
                    round(int(e.get("amount") or 0) / 100, 2),
                    (cp.get("name") or "").strip().upper(),
                    doc,
                    (trx.get("description") or "").strip(),
                )
            except Exception as ex:  # noqa: BLE001
                print(f"[financeiro] débito {e.get('id')}: {ex}", file=sys.stderr)
                continue
            if feito:
                resultado["pagamentos_lancados"] += 1

    def registrar_externo(self, origem: str, id_externo: str, quando: datetime, valor: float,
                          descricao: str, id_cliente=None, nome: str = None, doc: str = None,
                          tipo: str = None) -> int:
        """Entrada vinda de outra integração (InfinitePay). Idempotente pelo id.
        Devolve o ID_RECEBIMENTO (novo ou o já existente)."""
        chave = f"{id_externo}"[:80]
        if self._repo.existe_cora(chave):
            return self._repo.id_por_externo(chave)
        id_rec = self._repo.inserir({
            "ORIGEM": origem,
            "CORA_ID": chave,
            "CORA_TRANSACAO_ID": None,
            "DATA_RECEBIMENTO": quando,
            "VALOR": round(valor, 2),
            "TIPO_TRANSACAO": (tipo or "")[:30] or None,
            "DESCRICAO": (descricao or "")[:255] or None,
            "NOME_PAGADOR": (nome or "")[:150] or None,
            "DOC_PAGADOR": doc or None,
            "ID_CLIENTE": id_cliente,
            "IGNORADO": 0,
            "CRIADO_EM": agora(),
        })
        return id_rec

    # --------------------------------------------------------------- ações
    def _exige(self, id_recebimento: int):
        r = self._repo.buscar(id_recebimento)
        if r is None:
            raise HTTPException(status_code=404, detail="Recebimento não encontrado.")
        return r

    def ignorar(self, id_recebimento: int, ignorar: bool) -> dict:
        r = self._exige(id_recebimento)
        if ignorar and r.STATUS_NFSE == 1:
            raise HTTPException(status_code=409, detail="Recebimento já tem NFS-e emitida.")
        self._repo.definir_ignorado(id_recebimento, 1 if ignorar else 0)
        ContaView().ao_ignorar_recebimento(id_recebimento, ignorar)
        return self._para_dict(self._exige(id_recebimento))

    def _vincular(self, id_recebimento: int, id_cliente: int) -> None:
        self._repo.vincular_cliente(id_recebimento, id_cliente)
        ContaView().ao_vincular_cliente(id_recebimento, id_cliente)

    def vincular_cliente(self, id_recebimento: int, id_cliente: int) -> dict:
        self._exige(id_recebimento)
        if self._clientes.buscar(id_cliente) is None:
            raise HTTPException(status_code=404, detail="Cliente não encontrado.")
        self._vincular(id_recebimento, id_cliente)
        return self._para_dict(self._exige(id_recebimento))

    def salvar_cliente(self, id_recebimento: int, d: ClienteDoRecebimento) -> dict:
        """Cadastra o pagador como cliente (ou acha o já cadastrado pelo
        documento) e vincula ao recebimento — e aos outros recebimentos do
        mesmo documento que estavam sem cliente.

        CNPJ: completa razão social e endereço pela Receita; sem endereço,
        usa o do emitente padrão."""
        r = self._exige(id_recebimento)
        doc = so_digitos(d.CNPJ) or (r.DOC_PAGADOR or "")
        if not doc:
            raise HTTPException(status_code=400, detail="Informe o CNPJ ou CPF do pagador.")
        if not documento_valido(doc):
            raise HTTPException(status_code=400, detail="CNPJ/CPF inválido. Confira os dígitos.")
        if doc in self._emitente.cnpjs():
            raise HTTPException(status_code=400,
                                detail="Este documento é de um emitente (transferência própria).")
        nome = (d.RAZAO_SOCIAL or "").strip() or (r.NOME_PAGADOR or "")
        id_cliente, criado = self._cliente_para_pagador(
            nome, doc, self._emitente.buscar_padrao(), origem=r.ORIGEM or "CORA",
            email=(d.EMAIL or "").strip() or None, telefone=so_digitos(d.TELEFONE) or None,
        )
        self._vincular(id_recebimento, id_cliente)
        outros = 0
        for id_outro in self._repo.sem_cliente_do_documento(doc):
            self._vincular(id_outro, id_cliente)
            outros += 1
        item = self._para_dict(self._exige(id_recebimento))
        item["CLIENTE_CRIADO"] = criado
        item["OUTROS_VINCULADOS"] = outros
        return item
