"""Gestão das credenciais da API aberta (tela do sistema, usuário logado)."""

from fastapi import APIRouter, Depends, Response, status

from base.authentication import UsuarioAtual, usuario_atual
from models.apiCliente import ApiCliente
from views.apiCliente import ApiClienteView

router = APIRouter(prefix="/api-clientes", tags=["api aberta (gestão)"],
                   dependencies=[Depends(usuario_atual)])


@router.get("")
def listar() -> dict:
    return ApiClienteView().listar()


@router.get("/log")
def log(id_api_cliente: int = 0, limite: int = 100) -> list:
    return ApiClienteView().log(id_api_cliente, limite)


@router.post("")
def salvar(dados: ApiCliente, usuario: UsuarioAtual = Depends(usuario_atual)) -> dict:
    return ApiClienteView().salvar(dados, usuario.ID_USUARIO)


@router.post("/{id_api_cliente}/secret")
def gerar_secret(id_api_cliente: int) -> dict:
    return ApiClienteView().gerar_secret(id_api_cliente)


@router.delete("/{id_api_cliente}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(id_api_cliente: int) -> Response:
    ApiClienteView().excluir(id_api_cliente)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
