from fastapi import APIRouter, Depends

from base.authentication import UsuarioAtual, usuario_atual
from models.auth import CredenciaisLogin
from views.auth import Auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(credenciais: CredenciaisLogin) -> dict:
    _auth = Auth()
    try:
        return _auth.login(credenciais)
    finally:
        del _auth


@router.get("/me")
def me(usuario: UsuarioAtual = Depends(usuario_atual)) -> dict:
    _auth = Auth()
    try:
        return _auth.me(usuario.ID_USUARIO)
    finally:
        del _auth
