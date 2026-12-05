# Reverse Proxy & DNS

How a hostname actually resolves and reaches the right host — spans
[`caddy.md`](../topics/services/caddy.md) (per-host reverse proxy, TLS) and
[`bind9.md`](../topics/services/bind9.md) (the one shared internal DNS server), neither
of which shows the two working together end to end.

```mermaid
flowchart LR
    client(["LAN client"])

    subgraph services["services"]
        bind9["BIND9<br/>(authoritative, non-recursive,<br/>one zone per app host)"]
        hostzone["Host zone<br/>(one static A record<br/>per host)"]
    end

    subgraph anyhost["Any app host<br/>(services / play / security / storage)"]
        caddy["Caddy<br/>wildcard vhost per host,<br/>one handle block per app,<br/>a second for Tinyauth's domain"]
        app[("Routed app")]
    end

    do[("DigitalOcean DNS<br/>(DNS-01 challenge)")]

    client -- "1 . query app.&lt;caddy_domain&gt;" --> bind9
    bind9 -- "2 . CNAME to this host's<br/>host_fqdn" --> hostzone
    hostzone -- "3 . resolves to<br/>the host's real IP" --> client
    client -- "4 . connects directly" --> caddy
    caddy -- "5 . matched handle block" --> app
    do -. "DNS-01 challenge,<br/>once per host's wildcard cert" .-> caddy
```

Every app host declares its own `dns_zones` in `host_vars` (usually
just its own `caddy_domain`); BIND9 only aggregates and serves what
each host already declared — see
[`bind9.md`](../topics/services/bind9.md#how-zone-data-is-gathered). The CNAME in step
2 is auto-generated for every app with a `caddy` route, from the same
`host_vars` entry that gives it its Caddy routing rule — one place
to add an app gets it both. See
[`host-vars.md`](../topics/deploy/host-vars.md#caddy_domain). Step 3 is a
static record in the host zone, [`bind9.md`](../topics/services/bind9.md#the-host-zone).

`services` is the only server that holds the zones. `storage` runs a second
BIND9 as a secondary for all of them, taking each by a transfer signed with
a shared key, and the gateway's resolver forwards the host zone and the
service zones to both servers. Either can answer, and the secondary serves
what it last received. See
[`bind9.md`](../topics/services/bind9.md#a-secondary).
