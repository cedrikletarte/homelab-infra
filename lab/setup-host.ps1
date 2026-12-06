# One-time setup of the personal computer for the nested Proxmox, in an elevated PowerShell:
#   - adds the current user to "Hyper-V Administrators", so rebuild.ps1 runs without elevation
#     (takes effect at the next sign-in);
#   - creates the internal switch, gives Windows the gateway address on it, and the NAT that
#     takes the lab to the Internet.
# Idempotent: run it again to check. The lab's values are in the Secrets Repo
# (inventories/lab/host_vars/hypervisor.yml).
#Requires -RunAsAdministrator
param(
  [Parameter(Mandatory)] [string] $Subnet,          # <lab-subnet>, e.g. a.b.c.0/24
  [Parameter(Mandatory)] [string] $GatewayAddress,  # <lab-gateway>, Windows on the switch
  [string] $SwitchName = 'homelab-lab'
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
Get-NetNat -Name $SwitchName | Select-Object Name, InternalIPInterfaceAddressPrefix
