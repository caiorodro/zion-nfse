from fastapi import APIRouter, Depends, Response, status

from base.authentication import usuario_atual
from models.conta import Baixa, BaixaLote, Conta
from views.conta import ContaView

router = APIRouter(prefix="/contas", tags=["contas"], dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(tipo: str, inicio: str, fim: str, situacao: str = "", texto: str = "",
           id_emitente: int = 0, id_grupo: int = 0) -> dict:
    v = ContaView()
    try:
        return v.listar(tipo, inicio, fim, situacao, texto, id_emitente, id_grupo)
    finally:
        del v


@router.post("/baixar-lote")
def baixar_lote(dados: BaixaLote) -> dict:
    v = ContaView()
    try:
        return v.baixar_lote(dados)
    finally:
        del v


@router.get("/{id_conta}")
def buscar(id_conta: int) -> dict:
    v = ContaView()
    try:
        return v.buscar(id_conta)
    finally:
        del v


@router.post("")
def salvar(dados: Conta) -> dict:
    v = ContaView()
    try:
        return v.salvar(dados)
    finally:
        del v


@router.post("/{id_conta}/baixar")
def baixar(id_conta: int, dados: Baixa) -> dict:
    v = ContaView()
    try:
        return v.baixar(id_conta, dados)
    finally:
        del v


@router.post("/{id_conta}/estornar")
def estornar(id_conta: int) -> dict:
    v = ContaView()
    try:
        return v.estornar(id_conta)
    finally:
        del v


@router.post("/{id_conta}/cancelar")
def cancelar(id_conta: int) -> dict:
    v = ContaView()
    try:
        return v.cancelar(id_conta)
    finally:
        del v


@router.delete("/{id_conta}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(id_conta: int) -> Response:
    v = ContaView()
    try:
        v.excluir(id_conta)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    finally:
        del v
