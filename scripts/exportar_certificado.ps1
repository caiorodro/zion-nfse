# Exporta o certificado A1 instalado no Windows para um .pfx, para levar ao
# servidor Linux (CERT_MODO=arquivo). Uso:
#   powershell -ExecutionPolicy Bypass -File scripts\exportar_certificado.ps1 -Serial 00F0A48F369E247BD643B6
# A senha do .pfx é pedida na hora e NÃO fica gravada em lugar nenhum.
param(
    [Parameter(Mandatory = $true)][string]$Serial,
    [string]$Saida = "$PSScriptRoot\..\backend\certs\emitente.pfx"
)
$ErrorActionPreference = 'Stop'
$alvo = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My -ErrorAction SilentlyContinue |
    Where-Object { $_.SerialNumber.TrimStart('0') -eq $Serial.Replace(' ', '').TrimStart('0') } |
    Sort-Object NotAfter -Descending | Select-Object -First 1
if (-not $alvo) { throw "Certificado $Serial nao encontrado." }
Write-Host "Certificado: $($alvo.Subject)  (vence $($alvo.NotAfter.ToString('dd/MM/yyyy')))"
$senha = Read-Host -AsSecureString "Senha para proteger o .pfx"
Export-PfxCertificate -Cert $alvo -FilePath $Saida -Password $senha -ChainOption BuildChain | Out-Null
Write-Host "Gerado: $((Resolve-Path $Saida).Path)"
Write-Host "No servidor: CERT_MODO=arquivo, CERT_PFX_PATH=certs/emitente.pfx, CERT_PFX_SENHA=<a senha>"
