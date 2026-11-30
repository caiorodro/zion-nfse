"""NFS-e: consulta, emissão individual e em lote, cancelamento, XML e DANFSe."""

from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Header, Query, Request, Response, status

from api_v1 import emissao, idempotencia
from api_v1.erros import ErroApi
from api_v1.esquemas import (
    CancelamentoEntrada, ListaNfse, LoteEntrada, LoteSaida, NfseEntrada, NfseSaida,
)
from api_v1.seguranca import ClienteApi, escopo
from api_v1.util import paginar, q_pagina, q_por_pagina, respostas
from views.nfse import NfseView

router = APIRouter(prefix="/nfse", tags=["NFS-e"])

_H_IDEMP = Header(None, alias="Idempotency-Key",
                  description="**Recomendado.** Chave única por nota (ex.: UUID ou o id do pedido no seu "
                              "sistema). Reenviar com a mesma chave devolve o mesmo resultado, sem emitir de novo.")


@router.get("", summary="Listar NFS-e", response_model=ListaNfse,
            description="Período pela **data de competência**. Sem datas: os últimos 30 dias.",
            responses=respostas(400))
def listar(inicio: Optional[str] = Query(None, description="Competência a partir de (AAAA-MM-DD)."),
           fim: Optional[str] = Query(None, description="Competência até (AAAA-MM-DD)."),
           status_nf: int = Query(-1, alias="status", description="-1 todas, 0 rascunho, 1 autorizada, 2 rejeitada, 3 cancelada."),
           id_emitente: int = Query(0, description="0 = todos."),
           id_cliente: int = Query(0, description="0 = todos."),
           busca: str = Query("", description="Parte do nome/CNPJ do tomador, número ou descrição."),
           pagina: int = q_pagina(), por_pagina: int = q_por_pagina(),
           cli: ClienteApi = escopo("nfse:ler")) -> dict:
    hoje = date.today()
    r = NfseView().listar(busca, inicio or (hoje - timedelta(days=30)).isoformat(), fim or hoje.isoformat(),
                          status_nf, id_emitente)
    itens = r["itens"]
    if id_cliente:
        itens = [i for i in itens if i["ID_CLIENTE"] == id_cliente]
    total = round(sum(i["VALOR_SERVICO"] for i in itens if i["STATUS"] == 1), 2)
    return {**paginar(itens, pagina, por_pagina), "total_autorizado": total}


@router.post("/lote", summary="Emitir em lote", response_model=LoteSaida, status_code=status.HTTP_202_ACCEPTED,
             description=(
                 "Recebe de 1 a 100 notas e devolve **na hora** o lote com `STATUS = PENDENTE` (HTTP 202). "
                 "As notas são emitidas em segundo plano, uma a uma. Acompanhe por "
                 "`GET /v1/nfse/lote/{ID_LOTE}` (consulte a cada 5–10 s) até `STATUS = CONCLUIDO`.\n\n"
                 "Cada item do resultado traz `SITUACAO` (AUTORIZADA, REJEITADA ou ERRO), o `ID_NFSE` e a "
                 "mensagem. Itens com falha **não** impedem os demais. Uma nota REJEITADA pode ser corrigida "
                 "e reenviada com `POST /v1/nfse/{id}/emitir`."
             ),
             responses=respostas(400, 409, 422))
def emitir_lote(dados: LoteEntrada, request: Request, cli: ClienteApi = escopo("nfse:emitir"),
                idempotency_key: Optional[str] = _H_IDEMP):
    return idempotencia.executar(request, cli, idempotency_key, dados,
                                 lambda: emissao.criar_lote(cli.ID_API_CLIENTE, dados.NOTAS),
                                 status_sucesso=status.HTTP_202_ACCEPTED)


@router.get("/lote/{id_lote}", summary="Consultar lote", response_model=LoteSaida, responses=respostas(404))
def consultar_lote(id_lote: str, cli: ClienteApi = escopo("nfse:emitir")) -> dict:
    return emissao.consultar_lote(id_lote, cli.ID_API_CLIENTE)


@router.get("/xmls", summary="Exportar XMLs do período (ZIP)", response_class=Response,
            description=(
                "Baixa um **ZIP** com os XMLs das NFS-e emitidas no período — o pacote que o contador pede.\n\n"
                "Conteúdo: `autorizadas/NFSe_<numero>_<chave>.xml`, `canceladas/…` (se `incluir_canceladas`) e "
                "`resumo.csv` (uma linha por nota; separador `;`, vírgula decimal, abre direto no Excel). "
                "Com mais de um emitente no período, cada um fica na sua pasta (`<CNPJ>_<NOME>/…`).\n\n"
                "Período máximo: 1 ano. Sem notas no filtro: `404`."
            ),
            responses={200: {"content": {"application/zip": {}},
                             "description": "Arquivo ZIP (Content-Disposition com o nome do arquivo)."},
                       **respostas(400, 404)})
def exportar_xmls(inicio: str = Query(..., description="Data inicial (AAAA-MM-DD)."),
                  fim: str = Query(..., description="Data final (AAAA-MM-DD)."),
                  base: Literal["competencia", "emissao"] = Query("competencia", description="Filtrar pela data de competência ou pela data de emissão (autorização)."),
                  id_emitente: int = Query(0, description="0 = todos os emitentes."),
                  incluir_canceladas: bool = Query(True, description="Inclui as notas canceladas (pasta canceladas/)."),
                  ambiente: Literal[1, 2] = Query(1, description="1 produção, 2 produção restrita (homologação)."),
                  cli: ClienteApi = escopo("nfse:ler")) -> Response:
    from views.exportacaoXml import ExportacaoXmlView

    conteudo, nome = ExportacaoXmlView().gerar_zip(inicio, fim, base, id_emitente, incluir_canceladas, ambiente)
    return Response(content=conteudo, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/{id_nfse}", summary="Consultar NFS-e", response_model=NfseSaida, responses=respostas(404))
def buscar(id_nfse: int, cli: ClienteApi = escopo("nfse:ler")) -> dict:
    return NfseView().buscar(id_nfse)


@router.post("", summary="Emitir NFS-e", response_model=NfseSaida, status_code=status.HTTP_201_CREATED,
             description=(
                 "Cria a nota e (com `EMITIR: true`, o padrão) **transmite na hora** para a Sefin Nacional — "
                 "a resposta leva de 2 a 10 segundos.\n\n"
                 "**Confira o `STATUS` da resposta** (HTTP 201 em todos os casos abaixo):\n"
                 "- `1` autorizada — `NUMERO_NFSE` e `CHAVE_ACESSO` preenchidos;\n"
                 "- `2` rejeitada pela Sefin — motivo em `MENSAGEM_RETORNO`; corrija o cadastro e reenvie com "
                 "`POST /v1/nfse/{id}/emitir`;\n"
                 "- `0` rascunho com `ERRO_EMISSAO` — a nota não chegou a ser analisada (dados faltando, "
                 "certificado, sem conexão); reenvie com `POST /v1/nfse/{id}/emitir`.\n\n"
                 "Campos não enviados usam os padrões do emitente. Com `ID_CONTA`, a nota fatura aquela "
                 "conta a receber (cliente, valor e descrição saem dela se não forem enviados).\n\n"
                 "Use **Idempotency-Key**: se a conexão cair antes da resposta, reenvie com a mesma chave — "
                 "a nota não é emitida duas vezes."
             ),
             responses=respostas(400, 404, 409, 422))
def emitir(dados: NfseEntrada, request: Request, cli: ClienteApi = escopo("nfse:emitir"),
           idempotency_key: Optional[str] = _H_IDEMP):
    return idempotencia.executar(request, cli, idempotency_key, dados,
                                 lambda: emissao.criar_nota(dados, emitir=dados.EMITIR),
                                 status_sucesso=status.HTTP_201_CREATED)


@router.post("/{id_nfse}/emitir", summary="Transmitir rascunho / reenviar rejeitada", response_model=NfseSaida,
             description="Transmite uma nota em rascunho ou rejeitada (o mesmo número de DPS é reaproveitado). "
                         "Nota já autorizada volta como está.",
             responses=respostas(404, 409))
def transmitir(id_nfse: int, cli: ClienteApi = escopo("nfse:emitir")) -> dict:
    return emissao.transmitir(id_nfse)


@router.delete("/{id_nfse}", summary="Excluir rascunho", status_code=status.HTTP_204_NO_CONTENT,
               description="Só rascunhos e notas rejeitadas. Nota autorizada: use o cancelamento.",
               responses=respostas(404, 409))
def excluir(id_nfse: int, cli: ClienteApi = escopo("nfse:emitir")) -> Response:
    NfseView().excluir(id_nfse)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{id_nfse}/cancelar", summary="Cancelar NFS-e", response_model=NfseSaida,
             description="Registra o evento de cancelamento na Sefin Nacional. A conta a receber ligada à nota "
                         "é cancelada junto (se ainda estiver aberta).",
             responses=respostas(400, 404, 409, 422))
def cancelar(id_nfse: int, dados: CancelamentoEntrada, cli: ClienteApi = escopo("nfse:emitir")) -> dict:
    return NfseView().cancelar(id_nfse, dados.MOTIVO, dados.COD_MOTIVO)


@router.get("/{id_nfse}/xml", summary="Baixar XML", response_class=Response,
            description="XML da NFS-e autorizada (ou da DPS, se ainda não autorizada).",
            responses={200: {"content": {"application/xml": {}}}, **respostas(404)})
def xml(id_nfse: int, cli: ClienteApi = escopo("nfse:ler")) -> Response:
    conteudo = NfseView().xml(id_nfse)
    if not conteudo:
        raise ErroApi(404, "nao_encontrado", "Esta nota ainda não tem XML.")
    return Response(content=conteudo, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="nfse_{id_nfse}.xml"'})


@router.get("/{id_nfse}/danfse", summary="Baixar DANFSe (PDF)", response_class=Response,
            description="PDF da nota autorizada ou cancelada.",
            responses={200: {"content": {"application/pdf": {}}}, **respostas(404, 409)})
def danfse(id_nfse: int, cli: ClienteApi = escopo("nfse:ler")) -> Response:
    return Response(content=NfseView().danfse(id_nfse), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="nfse_{id_nfse}.pdf"'})
