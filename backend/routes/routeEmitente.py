from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import HTMLResponse

from base.authentication import usuario_atual, validar_token
from models.emitente import CertificadoUpload, Emitente
from views.emitente import EmitenteView

router = APIRouter(prefix="/emitentes", tags=["emitentes"], dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(so_ativos: bool = False) -> list:
    v = EmitenteView()
    try:
        return v.listar(so_ativos)
    finally:
        del v


@router.get("/padrao")
def padrao() -> dict:
    v = EmitenteView()
    try:
        return v.buscar(0)
    finally:
        del v


@router.get("/{id_emitente}")
def buscar(id_emitente: int) -> dict:
    v = EmitenteView()
    try:
        return v.buscar(id_emitente)
    finally:
        del v


@router.post("")
def salvar(dados: Emitente) -> dict:
    v = EmitenteView()
    try:
        return v.salvar(dados)
    finally:
        del v


@router.post("/{id_emitente}/padrao")
def definir_padrao(id_emitente: int) -> dict:
    v = EmitenteView()
    try:
        return v.definir_padrao(id_emitente)
    finally:
        del v


@router.delete("/{id_emitente}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(id_emitente: int) -> Response:
    v = EmitenteView()
    try:
        v.excluir(id_emitente)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    finally:
        del v


@router.get("/{id_emitente}/certificado")
def certificado(id_emitente: int, recarregar: bool = False) -> dict:
    v = EmitenteView()
    try:
        return v.certificado(id_emitente, recarregar)
    finally:
        del v


@router.delete("/{id_emitente}/certificado")
def remover_certificado(id_emitente: int) -> dict:
    v = EmitenteView()
    try:
        return v.remover_certificado(id_emitente)
    finally:
        del v


# ---------------------------------------------------------------------------
# Envio do .pfx pelo navegador. A tela (Flet) abre esta página com o token na
# query `t`; o JavaScript lê o arquivo e manda em base64 para o POST abaixo.
# ---------------------------------------------------------------------------
router_pub = APIRouter(prefix="/emitente-arquivo", tags=["emitentes"])


def _token_query(t: str = "") -> None:
    validar_token(t)


_PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Certificado do emitente</title>
<style>
:root{--bg:#2E3349;--card:#363C56;--line:#4A5170;--ink:#EDEFF5;--dim:#A7ACC4;
--field:#454D70;--acc:#FF7A45;--on:#1A1208;--ok:#4E9A6F;--err:#C9564F}
@media (prefers-color-scheme: light){:root{--bg:#F3F4F8;--card:#FFFFFF;--line:#D9DCE7;
--ink:#1F2333;--dim:#5D6380;--field:#EEF0F6;--acc:#D9541C;--on:#FFFFFF;--ok:#2E7D50;--err:#C0392B}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:var(--bg);color:var(--ink);font-family:system-ui,sans-serif;padding:16px}
.c{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:28px;
width:100%;max-width:460px}
h1{font-size:19px;margin:0 0 4px}
p{color:var(--dim);line-height:1.5;margin:0 0 18px;font-size:14px}
label{display:block;font-size:12px;color:var(--dim);margin:14px 0 6px}
input{width:100%;padding:10px 12px;border-radius:8px;border:1px solid var(--line);
background:var(--field);color:var(--ink);font-size:14px}
button{margin-top:20px;width:100%;background:var(--acc);color:var(--on);border:0;
padding:12px;border-radius:8px;font-weight:600;font-size:14px;cursor:pointer}
button:disabled{opacity:.6;cursor:default}
#m{margin-top:14px;font-size:14px;line-height:1.5;min-height:20px}
</style></head><body><div class="c">
<h1>Certificado digital A1</h1>
<p>Emitente: <b>{emitente}</b><br>Envie o arquivo .pfx (e-CNPJ) e a senha. Ele fica
guardado no servidor e passa a assinar as notas deste emitente.</p>
<form id="f">
<label for="a">Arquivo .pfx / .p12</label>
<input id="a" type="file" accept=".pfx,.p12" required>
<label for="s">Senha do certificado</label>
<input id="s" type="password" autocomplete="off">
<button id="b" type="submit">Enviar certificado</button>
<div id="m" role="status"></div>
</form></div>
<script>
const f=document.getElementById('f'),m=document.getElementById('m'),b=document.getElementById('b');
f.addEventListener('submit',e=>{e.preventDefault();
 const arq=document.getElementById('a').files[0];if(!arq)return;
 b.disabled=true;m.style.color='';m.textContent='Enviando…';
 const r=new FileReader();
 r.onload=async()=>{try{
  const resp=await fetch(location.href,{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({ARQUIVO_B64:r.result,SENHA:document.getElementById('s').value})});
  const j=await resp.json();
  if(!resp.ok)throw new Error(j.detail||('Erro '+resp.status));
  m.style.color='var(--ok)';
  m.textContent=(j.ok?'Certificado salvo: ':'Certificado salvo, mas: ')+(j.titular||'')+
   (j.validade?' · válido até '+j.validade:'')+(j.ok?'':' · '+j.mensagem)+
   '. Pode fechar esta aba e clicar em "Verificar" no sistema.';
 }catch(err){m.style.color='var(--err)';m.textContent=err.message;b.disabled=false;}};
 r.readAsDataURL(arq);});
</script></body></html>"""


@router_pub.get("/{id_emitente}/certificado", dependencies=[Depends(_token_query)],
                include_in_schema=False)
def pagina_certificado(id_emitente: int) -> HTMLResponse:
    from html import escape

    v = EmitenteView()
    try:
        e = v.buscar(id_emitente)
    finally:
        del v
    nome = escape(f'{e["RAZAO_SOCIAL"]} ({e["CNPJ"]})')
    return HTMLResponse(_PAGINA.replace("{emitente}", nome))


@router_pub.post("/{id_emitente}/certificado", dependencies=[Depends(_token_query)])
def enviar_certificado(id_emitente: int, dados: CertificadoUpload) -> dict:
    v = EmitenteView()
    try:
        return v.enviar_certificado(id_emitente, dados)
    finally:
        del v
