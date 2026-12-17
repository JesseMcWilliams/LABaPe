# Internal DNS (batch D1)

> **Stage: Planning, then built in steps.** Question 244, answered 2026-12-15: local name resolution for the stack's own items and for environments that have no AD DNS. An AD DNS forwards the stack's names to the stack; the stack forwards everything else to an external DNS or to the one DHCP hands out. Defaults below were chosen by Claude from that answer and the recommendation in question 244; change any by saying so.

## 1. Decisions (defaults)

| # | Decision |
|---|---|
| 1 | A resolver service `labape-dns` in the stack, **off until set up** (compose profile `dns`), so a stack that has a DNS today is not disturbed. |
| 2 | **CoreDNS** (pinned, in the SBOM): the `hosts` plugin answers from a file LABaPe writes (and reloads by itself), `forward` sends the rest upstream, `reload` picks up a changed Corefile. No zone files to keep consistent. |
| 3 | LABaPe's API writes the hosts file and the Corefile into `container/dns/` (mounted into the API read-write and into CoreDNS read-only). The update agent is needed only to start or stop the service. |
| 4 | **Which names:** the stack's own (web name, alternative names, Forgejo's name), the Web proxy's extra sites, every environment VM (`<vm>.<environment>.<domain>`, from its static allocation or its found DHCP address), and manual records an admin adds. All point at the stack's address, except the VMs, which point at themselves. |
| 5 | **Upstream:** a setting; empty means the resolvers of the stack host (`/etc/resolv.conf` of the host, which carries the DHCP-provided one). |
| 6 | **Port 53** is published on the stack host's address (a setting, detected by the agent when empty), not on every interface: a host's own `systemd-resolved` keeps `127.0.0.53`. |
| 7 | Nothing changes what a VM or the LAN uses: pointing DHCP, the router or an AD DNS forwarder at the stack is the admin's step; Admin -> DNS shows the address and the exact forwarder to set. |

## 2. Batches

| Batch | What | Verified by |
|---|---|---|
| D1a (**built 2026-12-15, design §92**) | The records (computed from the database and settings), the hosts file and Corefile writers, Admin -> DNS (records with their source, manual records, the stack's address, upstream), the compose service and the agent's `dns` action | pytest; live on OZ: `dig` against the stack's address answers the stack's names, an environment's VM, a manual record and forwards an outside name |
| D1b (**built 2026-12-16**) | Refresh when something changes (an environment, the Web proxy) and a monitoring row for the service | Refresh built with D1a (the worker rewrites the files every tick). **Monitoring:** every self-check queries the resolver at its own address (UDP 53) for one of its names; no answer raises the stack alert *the internal DNS at ... isn't answering*. **DHCP VMs:** an environment's inventory `ansible_host` (where the found address lands) is a record too, `<vm>.<environment>.<domain>`, when no static allocation names it; pytest for both |
| D1c (**built 2026-12-15, design §92**) | Conditional forwarding to an AD domain's DNS (the DCs of an environment with AD) | pytest; live on OZ against lab2 (its DC was powered off: zone created, stack names first, unknown names went to the DC) |
