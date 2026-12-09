# Linux Routing and Gateway Troubleshooting

## Determine the selected route

Run `ip route get <destination>` to see the selected next hop, output interface, and source address. `ip route show` displays routes in the main table; `ip rule show` and `ip route show table all` reveal policy rules and alternate tables.

Compare the route selection with the intended network design. A more-specific prefix, policy rule, metric, or source-based rule can select a path different from the default route.

## Default gateway unreachable

Inspect `ip route`, `ip neigh show`, and `ip -s link`. An `INCOMPLETE` or `FAILED` neighbor entry indicates that neighbor resolution did not complete for that next hop; it does not by itself identify whether the cause is local VLAN configuration, link state, or gateway availability.

Confirm the interface is up, the host address and prefix are correct, and the gateway is on-link for that interface. Check switch or virtual-network attachment with the network owner. Do not delete the default route or flush the neighbor table as an initial diagnostic step.

## Route conflicts and duplicate routes

When adding a route, inspect the destination prefix and table first with `ip route show table all`. Routes with identical prefixes can coexist in some configurations when metrics or tables differ; the selected route depends on table and policy rules.

If `ip route add` returns `RTNETLINK answers: File exists`, inspect the existing route and compare its gateway, device, metric, and table. Use the approved network configuration manager to make a persistent change rather than editing only the runtime kernel state.

## Connection and firewall checks

`ss -nt` can show TCP connection states. `nft list ruleset` displays nftables rules when permissions allow; `iptables-save` may be relevant on systems using the iptables interface. Check whether a local firewall, upstream ACL, or remote service is responsible before changing rules.

Use `nc -vz <host> <port>` only for an authorized connectivity check. A timeout and a refused connection are different observations: a timeout can indicate filtering or path loss, while refusal usually means the peer actively rejected the connection or no service is listening.
