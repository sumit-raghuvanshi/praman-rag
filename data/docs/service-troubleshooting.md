# Linux Network Service Troubleshooting

## Check service state and logs

For a systemd-managed service, use `systemctl status <service>` to inspect its current state and recent messages. Use `journalctl -u <service> --since "15 minutes ago"` to inspect a bounded log window. Confirm the service name and host before running commands.

Check whether the service is enabled, whether its process is listening with `ss -lntup`, and whether its configured bind address matches the expected interface. A process bound only to `127.0.0.1` is not reachable through the host's external address.

## Port reachable but application failing

Separate network transport from application health. Verify the destination host and port, then inspect application logs, dependency health, and listener binding. A successful TCP handshake does not prove that the application protocol or backend is healthy.

Capture the exact error, timestamp, client and server addresses, port, and request identifier where available. Redact credentials, tokens, and personal data before sharing logs.

## Service restart precautions

Before restarting a network-facing service, identify impact, redundancy, active connections, and the approved maintenance procedure. Prefer collecting status and logs first. Do not restart shared DNS, DHCP, routing, or firewall services solely because a client reports a connectivity symptom.
