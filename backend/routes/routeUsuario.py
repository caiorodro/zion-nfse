from fastapi import APIRouter, Depends, Response, status

from base.authentication import UsuarioAtual, usuario_atual
from models.usuario import TrocaSenha, Usuario
from views.usuario import UsuarioView

router = APIRouter(prefix="/usuarios", tags=["usuarios"], dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(texto: str = "") -> dict:
    v = UsuarioView()
    try:
        return v.listar(texto)
    finally:
        del v


# Antes de "/{id_usuario}".
@router.post("/minha-senha", status_code=status.HTTP_204_NO_CONTENT)
def trocar_minha_senha(dados: TrocaSenha, usuario: UsuarioAtual = Depends(usuario_atual)) -> Response:
    v = UsuarioView()
    try:
        v.trocar_senha(usuario.ID_USUARIO, dados)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    finally:
        del v


@router.get("/{id_usuario}")
def buscar(id_usuario: int) -> dict:
    v = UsuarioView()
    try:
        return v.buscar(id_usuario)
    finally:
        del v


@router.post("")
def salvar(dados: Usuario, usuario: UsuarioAtual = Depends(usuario_atual)) -> dict:
    v = UsuarioView()
    try:
        return v.salvar(dados, usuario.ID_USUARIO)
    finally:
        del v
