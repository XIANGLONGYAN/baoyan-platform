"""Verify owner-only test artifacts using the host filesystem's permissions."""
import os
import stat
import subprocess


def assert_private_file(path):
    assert stat.S_ISREG(path.lstat().st_mode)
    if os.name != 'nt':
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        return
    # Windows reports writable files as 0666 even under a private ACL.
    # Inspect numeric SIDs so this works on localized developer machines.
    check = r"""
$ErrorActionPreference = 'Stop'
$acl = [System.IO.File]::GetAccessControl($env:BAOYAN_PERMISSION_TEST_FILE)
$sid = [System.Security.Principal.SecurityIdentifier]
$current = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$allowed = @($current, 'S-1-5-18', 'S-1-5-32-544')
$owner = $acl.GetOwner($sid).Value
if ($owner -notin $allowed) { throw 'Unexpected file owner' }
$own = 0
foreach ($entry in $acl.GetAccessRules($true, $true, $sid)) {
    if ($entry.AccessControlType -ne 'Allow') { continue }
    $identity = $entry.IdentityReference.Value
    if ($identity -eq 'S-1-3-4') { $identity = $owner }  # OWNER RIGHTS
    if ($identity -notin $allowed) { throw 'Non-private file ACL' }
    if ($identity -eq $current) {
        $own = $own -bor [int]$entry.FileSystemRights
    }
}
if (($own -band 3) -ne 3) { throw 'Owner read/write access missing' }
"""
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', check],
                   env={**os.environ, 'BAOYAN_PERMISSION_TEST_FILE': str(path.resolve())},
                   check=True, timeout=30)
