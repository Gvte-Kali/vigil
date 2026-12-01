---
layout: reference
title: "ClamAV signatures"
permalink: /en/configuration/clamav/
translation_key: configuration-clamav
nav_order: 4
parent: Settings and cases
redirect_from:
  - /en/clamav.html
  - /en/clamav/
---

# Update ClamAV signatures

FreshClam and ClamScan use the same Vigil signature directory. For an
installation in `/opt/vigil`, it is `/opt/vigil/data/state/clamav`.
Open **Quick actions** and update the signatures before the first scan.

- **Online:** run the signature update. Check the reported database directory
  and daily signature version.
- **Offline:** prepare signed `main.cvd` and `daily.cvd` files on a connected
  computer. Add `bytecode.cvd` if available. Run the USB update and follow
  device triage, confirm the verified import, and check the installed versions
  and unmount result.

If FreshClam cannot open the Vigil configuration, check whether an update
attempt created it and look for AppArmor denials.

```bash
sudo journalctl -k -b --no-pager | grep -Ei 'apparmor.*DENIED.*freshclam' | tail -15
namei -l /opt/vigil/data/state/clamav/vigil-freshclam.conf
```

On an existing site, run `bash scripts/post-install/update-cli.sh` from
`/opt/vigil` as the operator to reapply the scoped AppArmor rules and update
the launchers. Then retry the update in Vigil.

## Check the active database

Vigil blocks scanning if its signature database is missing or unreadable.
`clamscan --version` without `--database` describes the system context.
On connected workstations, check the engine version and signature path
shown by Vigil. The distribution's FreshClam service uses a separate profile.

For an installation under `/opt/vigil`, post-install scopes the AppArmor
exception to `/opt/vigil/data/state/clamav` in the local FreshClam profile
and preserves existing rules. After updating the launchers, check the
invocation and then run the signature update again from Vigil:

```bash
freshclam --config-file=/opt/vigil/data/state/clamav/vigil-freshclam.conf --version
```

On a development workstation outside `/opt/vigil`, first check whether
the local AppArmor profile is included:

```bash
grep -n 'local/usr.bin.freshclam' /etc/apparmor.d/usr.bin.freshclam
sudoedit /etc/apparmor.d/local/usr.bin.freshclam
```

If included, add the following rules, replacing `clsi` with the operator:

```text
owner /home/clsi/.local/state/vigil/clamav/ rw,
owner /home/clsi/.local/state/vigil/clamav/** rwk,
```

Reload the profile as administrator, then check FreshClam as the operator.
Run an update from Vigil to confirm actual configuration and database access.

```bash
sudo apparmor_parser -r /etc/apparmor.d/usr.bin.freshclam
cfg="$HOME/.local/state/vigil/clamav/vigil-freshclam.conf"
freshclam --config-file="$cfg" --version
```

See also the [antivirus scan guide](../actions/antivirus.md).
