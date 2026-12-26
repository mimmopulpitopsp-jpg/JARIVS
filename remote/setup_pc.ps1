# Prepara il PC per essere acceso da remoto. Eseguilo UNA volta: tasto destro > "Esegui con PowerShell" come amministratore.
# Uso:  powershell -ExecutionPolicy Bypass -File setup_pc.ps1  [-Launcher "C:\percorso\avvia_jarvis.bat"]
param([string]$Launcher = "")
$ErrorActionPreference = "Continue"
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host "Serve l'amministratore: riapro con i permessi..." -ForegroundColor Yellow
  Start-Process powershell -Verb RunAs -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" -Launcher `"$Launcher`""; exit
}
$here = Split-Path -Parent $PSCommandPath

# 1) scheda di rete cablata attiva e suo MAC
$nic = Get-NetAdapter -Physical | Where-Object { $_.Status -eq "Up" -and $_.MediaType -match "802.3" } | Select-Object -First 1
if (-not $nic) { $nic = Get-NetAdapter -Physical | Where-Object Status -eq "Up" | Select-Object -First 1 }
if (-not $nic) { Write-Host "Nessuna scheda di rete attiva." -ForegroundColor Red; exit 1 }
$mac = $nic.MacAddress -replace "-", ":"
$ip  = (Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 | Select-Object -First 1)
$bc  = ($ip.IPAddress -replace "\.\d+$", ".255")
Write-Host "Scheda: $($nic.Name)   MAC: $mac   IP: $($ip.IPAddress)" -ForegroundColor Cyan
if ($nic.MediaType -notmatch "802.3") { Write-Host "ATTENZIONE: il Wake-on-LAN funziona di norma solo col cavo di rete, non col Wi-Fi." -ForegroundColor Yellow }

# 2) accensione da rete nella scheda
try { Set-NetAdapterPowerManagement -Name $nic.Name -WakeOnMagicPacket Enabled -WakeOnPattern Enabled -ErrorAction Stop } catch { Write-Host "  (power management: $($_.Exception.Message))" }
foreach ($p in "Wake on Magic Packet", "Wake on pattern match", "Shutdown Wake-On-Lan", "Energy Efficient Ethernet", "Green Ethernet") {
  $v = if ($p -like "Energy*" -or $p -like "Green*") { "Disabled" } else { "Enabled" }
  try { Set-NetAdapterAdvancedProperty -Name $nic.Name -DisplayName $p -DisplayValue $v -ErrorAction Stop } catch {}
}
powercfg /deviceenablewake "$($nic.InterfaceDescription)" 2>$null | Out-Null

# 3) avvio rapido spento (altrimenti da "spento" molte schede non si svegliano)
Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power" -Name HiberbootEnabled -Value 0 -Type DWord
Write-Host "Avvio rapido disattivato." -ForegroundColor Green

# 4) firewall: l'API di Jarvis (8765) risponde solo dentro la tua rete di casa
Remove-NetFirewallRule -DisplayName "Jarvis remoto" -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName "Jarvis remoto" -Direction Inbound -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -Action Allow -Profile Any | Out-Null
Write-Host "Firewall: porta 8765 aperta solo alla rete locale." -ForegroundColor Green

# 5) scrive MAC, IP e broadcast nella configurazione
$py = (Get-Command python -ErrorAction SilentlyContinue)
if ($py) { Push-Location (Split-Path $here -Parent); & python -c "from remote import server; server.load_cfg()"; Pop-Location }
$cfgPath = Join-Path $here "remote_config.json"
if (Test-Path $cfgPath) {
  $c = Get-Content $cfgPath -Raw | ConvertFrom-Json
  $c.pc_mac = $mac; $c.pc_host = $ip.IPAddress; $c.broadcast = $bc
  $json = $c | ConvertTo-Json
  $utf8NoBom = New-Object System.Text.UTF8Encoding -ArgumentList $false
  [System.IO.File]::WriteAllText($cfgPath, $json, $utf8NoBom)
  Write-Host "Configurazione aggiornata: $cfgPath" -ForegroundColor Green
} else { Write-Host "Scrivi a mano in remote_config.json:  pc_mac=$mac  pc_host=$($ip.IPAddress)  broadcast=$bc" -ForegroundColor Yellow }

# 6) Jarvis parte da solo quando Windows è pronto
if ($Launcher -and (Test-Path $Launcher)) {
  $lnk = Join-Path ([Environment]::GetFolderPath("Startup")) "Jarvis.lnk"
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk); $s.TargetPath = $Launcher; $s.WorkingDirectory = Split-Path $Launcher; $s.WindowStyle = 7; $s.Save()
  Write-Host "Jarvis si avvia con Windows: $lnk" -ForegroundColor Green
} else { Write-Host "Per l'avvio automatico di Jarvis rilancia con  -Launcher `"C:\...\avvia_jarvis.bat`"  (oppure usa l'auto-start dentro Jarvis)." -ForegroundColor Yellow }

Write-Host "Lo sblocco del PC resta in Windows. Jarvis parte dopo l'accesso." -ForegroundColor Cyan
Write-Host "Nel BIOS/UEFI attiva 'Wake on LAN' (o 'Power on by PCI-E') e disattiva 'ErP / EuP'." -ForegroundColor Yellow
Write-Host "Poi copia remote_config.json su dispositivo sempre acceso (il gateway)." -ForegroundColor Yellow
Read-Host "Premi Invio per chiudere"
