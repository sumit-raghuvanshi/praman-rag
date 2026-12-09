# DNS Troubleshooting on Linux

## Confirm resolver configuration

Inspect `/etc/resolv.conf` and identify which service manages it. On systemd-resolved hosts, `resolvectl status` reports per-link DNS servers and search domains, and `resolvectl query <name>` queries through the configured resolver path.

Do not overwrite a generated `/etc/resolv.conf` before confirming its manager. NetworkManager, DHCP clients, containers, and systemd-resolved can regenerate the file.

## Compare name resolution paths

Use `getent ahosts <name>` to test the system name-service switch path used by many applications. Use `dig <name>` to query DNS and inspect the response status, answer section, and responding server. Compare `dig @<resolver> <name>` against the configured resolver when a specific server needs testing.

If `dig` succeeds but an application lookup fails, inspect `/etc/nsswitch.conf`, local caches, search domains, and the application's resolver behavior. A DNS query tool and an application may use different resolution paths.

## SERVFAIL

`SERVFAIL` is a DNS response indicating that the responding server could not complete resolution. It is not the same as `NXDOMAIN`, which states that the queried name does not exist.

Query the same name against the configured resolver and, where policy allows, another approved resolver. Check whether failures affect one record type, one zone, or all names. For a locally operated resolver, inspect its service health and logs; for example, `systemctl status systemd-resolved` and `journalctl -u systemd-resolved --since "15 minutes ago"` are useful on systemd-resolved hosts.

Intermittent `SERVFAIL` can be associated with upstream reachability, DNSSEC validation, delegation, or authoritative-server problems. Preserve the full query name, record type, timestamp, resolver address, and response when escalating.

## Flush or restart cautiously

Check whether a local cache is present before clearing it. `resolvectl flush-caches` clears the systemd-resolved cache; it does not repair upstream DNS or authoritative-zone errors. Avoid restarting shared resolvers without change approval and an impact assessment.
