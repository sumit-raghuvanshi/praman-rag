# Linux Network Interface Diagnostics

## Identify interface state

Use `ip -brief link` and `ip -brief address` to inspect interface state and assigned addresses. `ip link show dev <interface>` reports administrative and carrier state. An interface marked `DOWN` is administratively disabled; `NO-CARRIER` usually indicates a missing link partner, cable, or virtual link.

Before changing a link, identify whether it is managed by NetworkManager, systemd-networkd, or another host network manager. Avoid changing a remote management interface without an approved recovery path.

## Inspect addresses and routes

`ip address show dev <interface>` lists addresses and their scope. `ip route show` lists routes in the main table, and `ip route get <destination>` shows the route Linux would select for a destination.

If a host has an unexpected source address or gateway, compare the selected route with the intended subnet and policy-routing configuration. Check `ip rule show` and `ip route show table all` before assuming the main routing table is the only one in use.

## RTNETLINK answers: File exists

`RTNETLINK answers: File exists` means the requested netlink operation conflicts with an existing kernel object. During route configuration, a route with the same destination and table may already exist; during address configuration, the address may already be assigned.

Start with read-only checks: `ip address show`, `ip route show table all`, and `ip rule show`. Compare the target prefix, gateway, device, and routing table with the existing object. A duplicate route is not automatically equivalent if its gateway, metric, or table differs. Coordinate any replacement or deletion with the network owner; do not blindly flush routes on a remote host.

## Packet-path diagnostics

Use `ping -c 3 <destination>` as a basic reachability check where ICMP is permitted. Use `tracepath <destination>` to inspect the path and MTU behavior. Packet loss or blocked ICMP alone does not establish that an application port is unavailable.

For a local listening socket, use `ss -lntup`. For a specific TCP connection, `ss -ntp` shows established and pending sockets. Correlate timestamps, interface counters from `ip -s link`, and application logs before making changes.
