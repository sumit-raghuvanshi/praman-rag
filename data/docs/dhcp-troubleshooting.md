# DHCP Client Troubleshooting

## Inspect the lease and client

Check `ip -brief address`, `ip route`, and the active network manager before requesting a new lease. Inspect the DHCP client or manager logs around the incident time. On systemd-networkd systems, `networkctl status <interface>` and `journalctl -u systemd-networkd` can show link and DHCP state.

Record the interface, MAC address, VLAN or segment, lease state, and timestamp. Confirm that the client is attached to the expected network before diagnosing a server-side scope issue.

## DHCP-NAK-04

`DHCP-NAK-04` is treated here as a deployment-specific diagnostic identifier, not a standardized DHCP protocol code. Check the DHCP service or network-management logs for the vendor-specific meaning and the accompanying transaction details.

A DHCP NAK indicates that a server rejected a client's request for an address. Verify the client is on the intended subnet, the requested address belongs to the correct scope, and any relay or reservation configuration matches the client. Correlate the transaction ID, client identifier, server identifier, and relay information with server logs before renewing or changing a lease.

## DHCP timeout or missing address

Use a packet capture only when authorized and scoped: `tcpdump -ni <interface> 'port 67 or port 68'`. A client may send DHCPDISCOVER without receiving DHCPOFFER if the server is unavailable, the relay path is broken, or filtering blocks the exchange.

If a lease is absent, check link/carrier state, VLAN assignment, relay configuration, and DHCP server reachability. Avoid repeatedly releasing a working lease on a remote host; loss of address can disconnect management access.

## Renewing a lease

Use the host's network manager to request a lease renewal according to local procedures. A client-specific renew operation may briefly interrupt connectivity. Confirm an out-of-band or console recovery path before performing a renewal over the interface being managed.
