from fastapi import APIRouter, Depends, Response, status

from base.authentication import usuario_atual
from models.cliente import Cliente
from views.cliente import ClienteView

router = APIRouter(prefix="/clientes", tags=["clientes"], dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(texto: str = "", pagina: int = 1) -> dict:
    v = ClienteView()
    try:
        return v.listar(texto, pagina)
    finally:
        del v


# Consultas antes de "/{id_cliente}" para não colidir com a rota de busca.
@router.get("/consulta/cep/{cep}")
def consulta_cep(cep: str) -> dict:
    v = ClienteView()
    try:
        return v.consultar_cep(cep)
    finally:
        del v


@router.get("/consulta/cnpj/{cnpj}")
def consulta_cnpj(cnpj: str) -> dict:
    v = ClienteView()
    try:
        return v.consultar_cnpj(cnpj)
    finally:
        del v


@router.get("/{id_cliente}")
def buscar(id_cliente: int) -> dict:
    v = ClienteView()
    try:
        return v.buscar(id_cliente)
    finally:
        del v


@router.post("")
def salvar(dados: Cliente) -> dict:
    v = ClienteView()
    try:
        return v.salvar(dados)
    finally:
        del v


@router.delete("/{id_cliente}", status_code=status.HTTP_204_NO_CONTENT)
def deletar(id_cliente: int) -> Response:
    v = ClienteView()
    try:
        v.deletar(id_cliente)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    finally:
        del v
