from fastapi import APIRouter, Depends

from base.authentication import usuario_atual
from models.cliente import ClienteDoRecebimento
from views.recebimento import RecebimentoView

router = APIRouter(
    prefix="/recebimentos", tags=["recebimentos"], dependencies=[Depends(usuario_atual)]
)


@router.get("")
def listar(inicio: str, fim: str, situacao: str = "", origem: str = "") -> dict:
    v = RecebimentoView()
    try:
        return v.listar(inicio, fim, situacao, origem)
    finally:
        del v


@router.post("/sincronizar")
def sincronizar(inicio: str, fim: str, criar_clientes: bool = True,
                lancar_financeiro: bool = True) -> dict:
    v = RecebimentoView()
    try:
        return v.sincronizar(inicio, fim, criar_clientes, lancar_financeiro)
    finally:
        del v


@router.post("/{id_recebimento}/salvar-cliente")
def salvar_cliente(id_recebimento: int, dados: ClienteDoRecebimento) -> dict:
    v = RecebimentoView()
    try:
        return v.salvar_cliente(id_recebimento, dados)
    finally:
        del v


@router.post("/{id_recebimento}/ignorar")
def ignorar(id_recebimento: int, ignorar: bool = True) -> dict:
    v = RecebimentoView()
    try:
        return v.ignorar(id_recebimento, ignorar)
    finally:
        del v


@router.post("/{id_recebimento}/cliente/{id_cliente}")
def vincular_cliente(id_recebimento: int, id_cliente: int) -> dict:
    v = RecebimentoView()
    try:
        return v.vincular_cliente(id_recebimento, id_cliente)
    finally:
        del v
