"""Contas a receber (R) e a pagar (P)."""

from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Header, Query, Request, Response, status

from api_v1 import idempotencia
from api_v1.erros import ErroApi
from api_v1.esquemas import BaixaEntrada, ContaAlteracao, ContaEntrada, ContaSaida, ListaContas, sem_nulos
from api_v1.seguranca import ClienteApi, escopo
from api_v1.util import paginar, q_pagina, q_por_pagina, respostas
from models.conta import Baixa, Conta
from views.conta import ContaView

router = APIRouter(prefix="/contas", tags=["Contas a receber e a pagar"])

_CAMPOS = [c for c in Conta.__dataclass_fields__ if c != "ID_CONTA"]
_H_IDEMP = Header(None, alias="Idempotency-Key",
                  description="Opcional. Chave única (ex.: UUID) para repetir a requisição com segurança.")


@router.get("", summary="Listar contas", response_model=ListaContas,
            description="Período pela **data de vencimento**. Sem datas: do primeiro dia do mês passado "
                        "até o último dia do próximo mês. Os totais consideram todas as contas filtradas "
                        "(não só a página).",
            responses=respostas(400))
def listar(tipo: Optional[Literal["R", "P"]] = Query(None, description="R a receber, P a pagar. Vazio = as duas."),
           inicio: Optional[str] = Query(None, description="Vencimento a partir de (AAAA-MM-DD)."),
           fim: Optional[str] = Query(None, description="Vencimento até (AAAA-MM-DD)."),
           situacao: Literal["", "aberta", "vencida", "paga", "cancelada"] = Query("", description="Vazio = todas."),
           busca: str = Query("", description="Parte da descrição, cliente ou fornecedor."),
           id_emitente: int = Query(0, description="Filtra pela empresa (0 = todas)."),
           id_grupo: int = Query(0, description="Filtra pelo grupo (0 = todos)."),
           id_cliente: int = Query(0, description="Filtra pelo cliente (0 = todos)."),
           pagina: int = q_pagina(), por_pagina: int = q_por_pagina(),
           cli: ClienteApi = escopo("contas:ler")) -> dict:
    hoje = date.today()
    if not inicio:
        inicio = (hoje.replace(day=1) - timedelta(days=1)).replace(day=1).isoformat()
    if not fim:
        prox = (hoje.replace(day=28) + timedelta(days=40)).replace(day=1)
        fim = ((prox.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)).isoformat()
    v = ContaView()
    itens, totais = [], {"total_aberto": 0.0, "total_vencido": 0.0, "total_pago": 0.0}
    for t in ([tipo] if tipo else ["R", "P"]):
        r = v.listar(t, inicio, fim, situacao, busca, id_emitente, id_grupo)
        itens += r["itens"]
        for k in totais:
            totais[k] += r[k]
    if id_cliente:
        itens = [i for i in itens if i["ID_CLIENTE"] == id_cliente]
        totais = {
            "total_aberto": sum(i["VALOR"] for i in itens if i["STATUS"] == 0),
            "total_vencido": sum(i["VALOR"] for i in itens if i["STATUS"] == 0 and i["VENCIDA"]),
            "total_pago": sum((i["VALOR_PAGO"] or i["VALOR"]) for i in itens if i["STATUS"] == 1),
        }
    itens.sort(key=lambda i: (i["DATA_VENCIMENTO"], i["ID_CONTA"]))
    return {**paginar(itens, pagina, por_pagina), **{k: round(v_, 2) for k, v_ in totais.items()}}


@router.get("/{id_conta}", summary="Consultar conta", response_model=ContaSaida, responses=respostas(404))
def buscar(id_conta: int, cli: ClienteApi = escopo("contas:ler")) -> dict:
    return ContaView().buscar(id_conta)


@router.post("", summary="Criar conta", response_model=ContaSaida, status_code=status.HTTP_201_CREATED,
             description="Conta **a receber** (TIPO R) precisa de ID_CLIENTE (ou NOME_PESSOA); conta **a pagar** "
                         "(TIPO P) precisa de NOME_PESSOA (fornecedor). O grupo precisa valer para o TIPO. "
                         "A conta nasce **aberta** com ORIGEM = API.",
             responses=respostas(400, 409, 422))
def criar(dados: ContaEntrada, request: Request, cli: ClienteApi = escopo("contas:escrever"),
          idempotency_key: Optional[str] = _H_IDEMP):
    return idempotencia.executar(
        request, cli, idempotency_key, dados,
        lambda: ContaView().salvar(Conta(**dados.model_dump()), origem="API"),
        status_sucesso=status.HTTP_201_CREATED,
    )


@router.patch("/{id_conta}", summary="Alterar conta", response_model=ContaSaida,
              description="Só contas **abertas**. Envie só os campos que mudam. O TIPO não muda; o valor de "
                          "conta ligada a NFS-e ou a uma cobrança já gerada também não.",
              responses=respostas(400, 404, 409))
def alterar(id_conta: int, dados: ContaAlteracao, cli: ClienteApi = escopo("contas:escrever")) -> dict:
    v = ContaView()
    k = v._exige(id_conta)
    mudancas = sem_nulos(dados)
    for c in ("DESCRICAO", "ID_GRUPO", "DATA_VENCIMENTO", "VALOR"):
        if c in mudancas and mudancas[c] is None:
            raise ErroApi(400, "validacao", f"{c} não pode ficar vazio.")
    atual = {c: getattr(k, c, None) for c in _CAMPOS}
    atual["DATA_VENCIMENTO"] = k.DATA_VENCIMENTO.isoformat()
    atual["VALOR"] = float(k.VALOR)
    novo = {**atual, **mudancas}
    if "ID_GRUPO" in mudancas and "ID_SUBGRUPO" not in mudancas:
        novo["ID_SUBGRUPO"] = None   # trocou de grupo: o subgrupo antigo não vale mais
    return v.salvar(Conta(ID_CONTA=id_conta, **novo))


@router.delete("/{id_conta}", summary="Excluir conta", status_code=status.HTTP_204_NO_CONTENT,
               description="Só contas lançadas à mão ou pela API, sem baixa e sem NFS-e. As demais: "
                           "use `POST /v1/contas/{id}/cancelar`.",
               responses=respostas(404, 409))
def excluir(id_conta: int, cli: ClienteApi = escopo("contas:escrever")) -> Response:
    ContaView().excluir(id_conta)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{id_conta}/baixar", summary="Baixar (registrar pagamento)", response_model=ContaSaida,
             responses=respostas(400, 404, 409))
def baixar(id_conta: int, dados: BaixaEntrada, cli: ClienteApi = escopo("contas:escrever")) -> dict:
    return ContaView().baixar(id_conta, Baixa(DATA_PAGAMENTO=dados.DATA_PAGAMENTO, VALOR_PAGO=dados.VALOR_PAGO))


@router.post("/{id_conta}/estornar", summary="Estornar a baixa", response_model=ContaSaida,
             description="Volta uma conta paga para aberta (não vale para contas lançadas pelo extrato do banco).",
             responses=respostas(404, 409))
def estornar(id_conta: int, cli: ClienteApi = escopo("contas:escrever")) -> dict:
    return ContaView().estornar(id_conta)


@router.post("/{id_conta}/cancelar", summary="Cancelar conta", response_model=ContaSaida,
             description="Conta ligada a NFS-e autorizada só é cancelada cancelando a nota. Boleto Cora em "
                         "aberto é cancelado junto.",
             responses=respostas(404, 409))
def cancelar(id_conta: int, cli: ClienteApi = escopo("contas:escrever")) -> dict:
    return ContaView().cancelar(id_conta)
