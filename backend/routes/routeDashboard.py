from fastapi import APIRouter, Depends

from base.authentication import usuario_atual
from views.dashboard import DashboardView

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(usuario_atual)])


@router.get("")
def resumo(mes: str = "") -> dict:
    """Painel financeiro do mês (AAAA-MM; vazio = mês corrente)."""
    v = DashboardView()
    try:
        return v.resumo(mes)
    finally:
        del v
