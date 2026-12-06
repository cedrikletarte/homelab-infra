# Destroys and rebuilds the nested Proxmox Hyper-V VM, or brings it back to its checkpoint.
# Called by rebuild.yml, which passes the values of the lab inventory; needs membership of
# "Hyper-V Administrators" (setup-host.ps1), not elevation.
#   -Action Rebuild: delete the VM and its disks, create them again, install Proxmox from the
#     prepared ISO (the installer powers the VM off when done), detach the ISO, attach the disk
#     that plays IronWolf #1, take the checkpoint, start.
#   -Action Restore: go back to the checkpoint "Proxmox installed, before Ansible" and start.
#   -Action Destroy: only delete the VM and its disks (it may hold the prepared ISO open).
param(
  [Parameter(Mandatory)] [ValidateSet('Rebuild', 'Restore', 'Destroy')] [string] $Action,
  [Parameter(Mandatory)] [string] $Name,
  [Parameter(Mandatory)] [string] $Dir,   # <lab-dir>, holds the ISO and one folder per VM
  [string] $Iso,                          # prepared ISO, for Rebuild
  [string] $Mac,                          # static MAC, for Rebuild
  [string] $SwitchName = 'homelab-lab',
  [int] $InstallTimeoutMinutes = 40
)
$ErrorActionPreference = 'Stop'
# UTF-8 output: Ansible refuses the console's code page (accents of a translated Windows).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$checkpoint = 'Proxmox installed, before Ansible'

function Stop-LabVM {
  $vm = Get-VM -Name $Name -ErrorAction SilentlyContinue
  if ($vm -and $vm.State -ne 'Off') { Stop-VM -VM $vm -TurnOff -Force }
  $vm
}

if ($Action -eq 'Restore') {
  Stop-LabVM | Out-Null
  Restore-VMCheckpoint -VMName $Name -Name $checkpoint -Confirm:$false
  Start-VM -Name $Name
  "Restored '$checkpoint' and started $Name."
  return
}

# Destroy: the VM, its checkpoints and its whole folder (disks included).
$vmDir = Join-Path $Dir $Name
if (Stop-LabVM) {
  Remove-VM -Name $Name -Force
  "Removed VM $Name."
}
if (Test-Path $vmDir) { Remove-Item $vmDir -Recurse -Force }
if ($Action -eq 'Destroy') { return }

if (-not $Iso -or -not (Test-Path $Iso)) { throw "Prepared ISO not found: '$Iso'." }
if (-not $Mac) { throw 'Rebuild needs -Mac.' }

# Create: Gen2, Secure Boot with the third-party UEFI CA (Proxmox's shim), static memory
# (required by nested virtualization), MAC spoofing (else the guests on vmbr0 get no network).
$disks = Join-Path $vmDir 'disks'
New-Item -ItemType Directory -Path $disks | Out-Null
New-VM -Name $Name -Generation 2 -MemoryStartupBytes 12GB -SwitchName $SwitchName -Path $Dir -NoVHD | Out-Null
Set-VM -Name $Name -StaticMemory -ProcessorCount 8 -CheckpointType Standard `
  -AutomaticCheckpointsEnabled $false -AutomaticStartAction Nothing -AutomaticStopAction ShutDown
Set-VMProcessor -VMName $Name -ExposeVirtualizationExtensions $true
Set-VMNetworkAdapter -VMName $Name -StaticMacAddress ($Mac -replace '[:-]', '') -MacAddressSpoofing On
# The two installed disks play the two NVMe drives (ZFS RAID1, sda and sdb in the answer file).
foreach ($i in 0, 1) {
  $vhd = Join-Path $disks "nvme$i.vhdx"
  New-VHD -Path $vhd -SizeBytes 100GB -Dynamic | Out-Null
  Add-VMHardDiskDrive -VMName $Name -ControllerType SCSI -ControllerNumber 0 -ControllerLocation $i -Path $vhd
}
$dvd = Add-VMDvdDrive -VMName $Name -ControllerNumber 0 -ControllerLocation 2 -Path $Iso -Passthru
Set-VMFirmware -VMName $Name -EnableSecureBoot On -SecureBootTemplate MicrosoftUEFICertificateAuthority `
  -FirstBootDevice $dvd

# Install, unattended; the answer file powers the VM off at the end.
Start-VM -Name $Name
"Installing Proxmox in $Name (up to $InstallTimeoutMinutes minutes)..."
$deadline = (Get-Date).AddMinutes($InstallTimeoutMinutes)
while ((Get-VM -Name $Name).State -ne 'Off') {
  if ((Get-Date) -gt $deadline) {
    throw "The install did not finish in $InstallTimeoutMinutes minutes: look at the VM's console."
  }
  Start-Sleep -Seconds 15
}
"Install finished."

# After the install: no ISO (it would install again), boot from the first installed disk, and the
# disk that plays IronWolf #1, left blank for Ansible.
Remove-VMDvdDrive -VMName $Name -ControllerNumber 0 -ControllerLocation 2
Set-VMFirmware -VMName $Name -FirstBootDevice (Get-VMHardDiskDrive -VMName $Name -ControllerLocation 0)
$ironwolf = Join-Path $disks 'ironwolf1.vhdx'
New-VHD -Path $ironwolf -SizeBytes 50GB -Dynamic | Out-Null
Add-VMHardDiskDrive -VMName $Name -ControllerType SCSI -ControllerNumber 0 -ControllerLocation 2 -Path $ironwolf

Checkpoint-VM -Name $Name -SnapshotName $checkpoint
Start-VM -Name $Name
"Checkpoint '$checkpoint' taken, $Name started."
