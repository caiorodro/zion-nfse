"""Emissão de NFS-e pela API aberta (individual e em lote).

Quem chama a API informa (ou aceita os padrões de) emitente e descrição de
forma explícita, então a nota não fica pendente de confirmação como as
geradas pelo sistema a partir de recebimentos.

Emissões pela API são feitas uma de cada vez (trava global): evita duas
transmissões da mesma nota em requisições simultâneas e mantém o ritmo
de chamadas à Sefin Nacional.
"""

import json
import queue
import secrets
import sys
import threading
from datetime import date

from fastapi import HTTPException

from api_v1.erros import ErroApi
from api_v1.esquemas import NfseEntrada
from infra import db
from infra.repositories.apiRepository import ApiRepository
from infra.repositories.contaRepository import ContaRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.nfseRepository import NfseRepository
from infra.schema import agora
from models.nfse import AUTORIZADA, CANCELADA, RASCUNHO, REJEITADA, NotaServico
from views.nfse import NfseView

_trava_emissao = threading.Lock()


def _float(v) -> float:
    return round(float(v or 0), 2)


def montar_nota(e: NfseEntrada) -> tuple:
    """(NotaServico, id_conta) com os padrões do emitente/conta aplicados."""
    emit_repo = EmitenteRepository()
    k = None
    id_nfse = 0
    id_rec = None
    if e.ID_CONTA:
        k = ContaRepository().buscar(e.ID_CONTA)
        if k is None:
            raise ErroApi(404, "nao_encontrado", f"Conta {e.ID_CONTA} não encontrada.")
        if k.TIPO != "R":
            raise ErroApi(400, "requisicao_invalida", "Só contas a receber geram NFS-e.")
        if k.STATUS == 2:
            raise ErroApi(409, "conflito", "A conta está cancelada.")
        if e.ID_CLIENTE and k.ID_CLIENTE and e.ID_CLIENTE != k.ID_CLIENTE:
            raise ErroApi(400, "requisicao_invalida", "ID_CLIENTE diferente do cliente da conta.")
        if k.ID_NFSE:
            atual = NfseRepository().buscar(k.ID_NFSE)
            if atual is not None and atual.STATUS in (RASCUNHO, REJEITADA):
                id_nfse = atual.ID_NFSE           # reaproveita o rascunho da conta
            elif atual is not None and atual.STATUS == AUTORIZADA:
                raise ErroApi(409, "conta_ja_faturada",
                              f"A conta já tem a NFS-e autorizada (ID_NFSE {atual.ID_NFSE}).",
                              extra={"ID_NFSE": atual.ID_NFSE})
        id_rec = k.ID_RECEBIMENTO
        if id_rec:
            outra = NfseRepository().nfse_do_recebimento(id_rec)
            if outra and outra["ID_NFSE"] != id_nfse:
                id_rec = None                     # o recebimento já tem nota própria

    id_emit = e.ID_EMITENTE or (k.ID_EMITENTE if k is not None else None)
    emit = emit_repo.buscar(id_emit) if id_emit else emit_repo.buscar_padrao()
    if emit is None:
        raise ErroApi(400, "requisicao_invalida",
                      f"Emitente {id_emit} não encontrado." if id_emit else "Nenhum emitente padrão cadastrado.")
    if not emit.ATIVO:
        raise ErroApi(400, "requisicao_invalida", f"O emitente {emit.RAZAO_SOCIAL} está inativo.")

    id_cliente = e.ID_CLIENTE or (k.ID_CLIENTE if k is not None else None)
    if not id_cliente:
        raise ErroApi(400, "validacao", "Informe ID_CLIENTE (ou ID_CONTA de uma conta com cliente).")
    if e.VALOR_SERVICO:
        valor = _float(e.VALOR_SERVICO)
    elif k is not None:
        valor = _float(k.VALOR_PAGO if k.VALOR_PAGO is not None else k.VALOR)
    else:
        raise ErroApi(400, "validacao", "Informe VALOR_SERVICO.")
    descricao = (e.DESCRICAO_SERVICO or "").strip()
    if not descricao and k is not None:
        descricao = (k.DESCRICAO_NFSE or emit.DESCRICAO_SERVICO or (k.DESCRICAO or "")).strip()
    descricao = descricao or (emit.DESCRICAO_SERVICO or "").strip()
    if not descricao:
        raise ErroApi(400, "validacao", "Informe DESCRICAO_SERVICO (o emitente não tem descrição padrão).")
    if e.DATA_COMPETENCIA:
        competencia = e.DATA_COMPETENCIA
    elif k is not None and k.DATA_PAGAMENTO:
        competencia = k.DATA_PAGAMENTO.isoformat()
    else:
        competencia = date.today().isoformat()

    nota = NotaServico(
        ID_NFSE=id_nfse,
        ID_EMITENTE=emit.ID_EMITENTE,
        ID_CLIENTE=id_cliente,
        ID_RECEBIMENTO=id_rec,
        DATA_COMPETENCIA=competencia,
        VALOR_SERVICO=valor,
        ALIQUOTA_ISS=_float(e.ALIQUOTA_ISS if e.ALIQUOTA_ISS is not None else emit.ALIQUOTA_ISS),
        COD_TRIB_NACIONAL=e.COD_TRIB_NACIONAL or emit.COD_TRIB_NACIONAL,
        COD_TRIB_MUNICIPAL=e.COD_TRIB_MUNICIPAL or emit.COD_TRIB_MUNICIPAL,
        COD_NBS=e.COD_NBS or emit.COD_NBS,
        DESCRICAO_SERVICO=descricao,
        EMITENTE_CONFIRMADO=True,
        DESCRICAO_CONFIRMADA=True,
    )
    return nota, (e.ID_CONTA or None)


def transmitir(id_nfse: int) -> dict:
    """Transmite a nota. Rejeição da Sefin volta na própria nota (STATUS 2 +
    MENSAGEM_RETORNO); falha antes da resposta volta em ERRO_EMISSAO."""
    v = NfseView()
    with _trava_emissao:
        atual = v.buscar(id_nfse)
        if atual["STATUS"] == AUTORIZADA:
            return atual
        if atual["STATUS"] == CANCELADA:
            raise ErroApi(409, "conflito", "Nota cancelada não pode ser emitida.")
        if atual["CONFIRMAR_DADOS"] and atual["PENDENCIAS"]:
            # Rascunho gerado pelo sistema: quem chama a API assume a confirmação.
            db.execute("UPDATE tb_nfse SET EMITENTE_CONFIRMADO = 1, DESCRICAO_CONFIRMADA = 1 WHERE ID_NFSE = %s",
                       (id_nfse,))
        try:
            return v.emitir(id_nfse)
        except HTTPException as ex:
            if ex.status_code in (409, 422):
                return {**v.buscar(id_nfse), "ERRO_EMISSAO": str(ex.detail)}
            raise


def criar_nota(e: NfseEntrada, emitir: bool = True) -> dict:
    nota, id_conta = montar_nota(e)
    v = NfseView()
    salva = v.salvar(nota, confirmar_dados=False)
    if id_conta:
        from views.conta import ContaView

        ContaView().vincular_nfse(id_conta, salva["ID_NFSE"])
    if not emitir:
        return salva
    return transmitir(salva["ID_NFSE"])


# ===================================================================== lotes
_fila: "queue.Queue[str]" = queue.Queue()
_trabalhador = None
_trava_trab = threading.Lock()


def _iniciar_trabalhador() -> None:
    global _trabalhador
    with _trava_trab:
        if _trabalhador is None or not _trabalhador.is_alive():
            _trabalhador = threading.Thread(target=_processar_fila, name="api-lotes-nfse", daemon=True)
            _trabalhador.start()


def retomar_pendentes() -> None:
    """Na subida do serviço: recoloca na fila os lotes que não terminaram."""
    try:
        for r in ApiRepository().lotes_pendentes():
            _fila.put(r["ID_LOTE"])
        _iniciar_trabalhador()
    except Exception as ex:  # noqa: BLE001
        print(f"[api-lotes] falha ao retomar: {ex}", file=sys.stderr)


def criar_lote(id_api_cliente: int, notas: list) -> dict:
    id_lote = "lote_" + secrets.token_hex(10)
    itens = [n.model_dump() for n in notas]
    resultados = [{"INDICE": i, "SITUACAO": "PENDENTE"} for i in range(len(itens))]
    ApiRepository().inserir_lote({
        "ID_LOTE": id_lote, "ID_API_CLIENTE": id_api_cliente, "STATUS": "PENDENTE",
        "QUANTIDADE": len(itens), "ITENS": json.dumps(itens, ensure_ascii=False),
        "RESULTADOS": json.dumps(resultados, ensure_ascii=False), "CRIADO_EM": agora(),
    })
    _fila.put(id_lote)
    _iniciar_trabalhador()
    return consultar_lote(id_lote, id_api_cliente)


def consultar_lote(id_lote: str, id_api_cliente: int) -> dict:
    r = ApiRepository().buscar_lote(id_lote)
    if r is None or r["ID_API_CLIENTE"] != id_api_cliente:
        raise ErroApi(404, "nao_encontrado", "Lote não encontrado.")
    return {
        "ID_LOTE": r["ID_LOTE"], "STATUS": r["STATUS"], "QUANTIDADE": r["QUANTIDADE"],
        "PROCESSADAS": r["PROCESSADAS"], "AUTORIZADAS": r["AUTORIZADAS"], "FALHAS": r["FALHAS"],
        "CRIADO_EM": r["CRIADO_EM"].isoformat(sep=" "),
        "CONCLUIDO_EM": r["CONCLUIDO_EM"].isoformat(sep=" ") if r["CONCLUIDO_EM"] else None,
        "RESULTADOS": json.loads(r["RESULTADOS"] or "[]"),
    }


def _resultado(i: int, nota: dict = None, erro: str = None) -> dict:
    if erro is not None:
        return {"INDICE": i, "SITUACAO": "ERRO", "MENSAGEM": erro,
                **({"ID_NFSE": nota["ID_NFSE"]} if nota else {})}
    if nota["STATUS"] == AUTORIZADA:
        situacao, msg = "AUTORIZADA", nota.get("MENSAGEM_RETORNO")
    elif nota["STATUS"] == REJEITADA:
        situacao, msg = "REJEITADA", nota.get("MENSAGEM_RETORNO")
    else:
        situacao, msg = "ERRO", nota.get("ERRO_EMISSAO") or nota.get("MENSAGEM_RETORNO")
    return {"INDICE": i, "SITUACAO": situacao, "ID_NFSE": nota["ID_NFSE"],
            "NUMERO_NFSE": nota.get("NUMERO_NFSE"), "CHAVE_ACESSO": nota.get("CHAVE_ACESSO"),
            "MENSAGEM": msg}


def _processar_lote(id_lote: str) -> None:
    repo = ApiRepository()
    r = repo.buscar_lote(id_lote)
    if r is None or r["STATUS"] == "CONCLUIDO":
        return
    itens = json.loads(r["ITENS"])
    resultados = json.loads(r["RESULTADOS"] or "[]")
    repo.atualizar_lote(id_lote, {"STATUS": "PROCESSANDO", "INICIADO_EM": r["INICIADO_EM"] or agora()})
    for i, item in enumerate(itens):
        if resultados[i].get("SITUACAO") != "PENDENTE":
            continue                       # já processado antes de um reinício
        try:
            nota = criar_nota(NfseEntrada(**{**item, "EMITIR": True}), emitir=True)
            resultados[i] = _resultado(i, nota)
        except ErroApi as ex:
            resultados[i] = _resultado(i, erro=ex.mensagem)
        except HTTPException as ex:
            resultados[i] = _resultado(i, erro=str(ex.detail))
        except Exception as ex:  # noqa: BLE001
            print(f"[api-lotes] {id_lote}[{i}]: {ex}", file=sys.stderr)
            resultados[i] = _resultado(i, erro="Erro interno ao processar este item.")
        feitos = [x for x in resultados if x.get("SITUACAO") != "PENDENTE"]
        repo.atualizar_lote(id_lote, {
            "PROCESSADAS": len(feitos),
            "AUTORIZADAS": sum(1 for x in feitos if x["SITUACAO"] == "AUTORIZADA"),
            "FALHAS": sum(1 for x in feitos if x["SITUACAO"] != "AUTORIZADA"),
            "RESULTADOS": json.dumps(resultados, ensure_ascii=False, default=str),
        })
    repo.atualizar_lote(id_lote, {"STATUS": "CONCLUIDO", "CONCLUIDO_EM": agora()})


def _processar_fila() -> None:
    while True:
        id_lote = _fila.get()
        try:
            _processar_lote(id_lote)
        except Exception as ex:  # noqa: BLE001
            print(f"[api-lotes] falha no lote {id_lote}: {ex}", file=sys.stderr)
        finally:
            _fila.task_done()
