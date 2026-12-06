# One-time setup of the personal computer for the nested Proxmox, in an elevated PowerShell:
#   - adds the current user to "Hyper-V Administrators", so rebuild.ps1 runs without elevation
#     (takes effect at the next sign-in);
#   - creates the internal switch, gives Windows the gateway address on it, and the NAT that
#     takes the lab to the Internet;
#   - lets Windows route between WSL (NAT networking) and the lab switch, so Ansible in WSL
#     reaches the lab's addresses. WSL's interface is created again at each start of WSL:
#     run this script again after a sign-out, a reboot or a wsl --shutdown (rebuild.yml
#     checks it first);
#   - forwards the gateway's port 9418 to WSL's (through WSL's localhost forwarding), where
#     lab/git-daemon.sh serves the working clone to the lab's Doco-CD instances, and opens it to
#     the lab's subnet in Windows' firewall.
# Idempotent: run it again to check. The lab's values are in the Secrets Repo
# (inventories/lab/host_vars/hypervisor.yml).
#Requires -RunAsAdministrator
param(
  [Parameter(Mandatory)] [string] $Subnet,          # <lab-subnet>, e.g. a.b.c.0/24
  [Parameter(Mandatory)] [string] $GatewayAddress,  # <lab-gateway>, Windows on the switch
  [string] $SwitchName = 'homelab-lab',
  [string] $WslInterface = 'vEthernet (WSL (Hyper-V firewall))'
)
$ErrorActionPreference = 'Stop'
$prefixLength = [int]($Subnet -split '/')[1]

# Hyper-V Administrators, by its well-known SID (the name is translated on some systems).
$group = Get-LocalGroup -SID 'S-1-5-32-578'
$user = "$env:USERDOMAIN\$env:USERNAME"
if (Get-LocalGroupMember -Group $group | Where-Object Name -eq $user) {
  "$user is already in $($group.Name)."
} else {
  Add-LocalGroupMember -Group $group -Member $user
  "$user added to $($group.Name): sign out and in again."
}

if (-not (Get-VMSwitch -Name $SwitchName -ErrorAction SilentlyContinue)) {
  New-VMSwitch -Name $SwitchName -SwitchType Internal | Out-Null
  "Switch $SwitchName created."
}
$adapter = Get-NetAdapter -Name "vEthernet ($SwitchName)"
$address = Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
  Where-Object IPAddress -eq $GatewayAddress
if (-not $address) {
  New-NetIPAddress -InterfaceIndex $adapter.ifIndex -IPAddress $GatewayAddress -PrefixLength $prefixLength | Out-Null
  "Address $GatewayAddress/$prefixLength given to vEthernet ($SwitchName)."
}
if (-not (Get-NetNat -Name $SwitchName -ErrorAction SilentlyContinue)) {
  New-NetNat -Name $SwitchName -InternalIPInterfaceAddressPrefix $Subnet | Out-Null
  "NAT $SwitchName created for $Subnet."
}
foreach ($alias in "vEthernet ($SwitchName)", $WslInterface) {
  Set-NetIPInterface -InterfaceAlias $alias -AddressFamily IPv4 -Forwarding Enabled
}
"Routing enabled between $WslInterface and vEthernet ($SwitchName)."

# git:// for the lab's Doco-CD instances. WSL's address changes at each start, its localhost
# does not: Windows' localhost:9418 reaches the git daemon in WSL.
$gitPort = 9418
$proxies = netsh interface portproxy show v4tov4 | Out-String
if ($proxies -notmatch "$([regex]::Escape($GatewayAddress))\s+$gitPort\s") {
  netsh interface portproxy add v4tov4 listenaddress=$GatewayAddress listenport=$gitPort connectaddress=127.0.0.1 connectport=$gitPort | Out-Null
  "Port $GatewayAddress`:$gitPort forwarded to WSL's git daemon."
}
if (-not (Get-NetFirewallRule -Name 'homelab-lab-git' -ErrorAction SilentlyContinue)) {
  New-NetFirewallRule -Name 'homelab-lab-git' -DisplayName 'homelab lab: git daemon in WSL' `
    -Direction Inbound -Protocol TCP -LocalAddress $GatewayAddress -LocalPort $gitPort `
    -RemoteAddress $Subnet -Action Allow | Out-Null
  "Firewall rule homelab-lab-git created."
}
Get-NetNat -Name $SwitchName | Select-Object Name, InternalIPInterfaceAddressPrefix
