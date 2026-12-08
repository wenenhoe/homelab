# Internal PKI: Issuance and Renewal

How an app's TLS certificate gets issued by step-ca once and renewed on a timer afterwards — spans
[`step-ca.md`](../topics/services/step-ca.md), [`lldap.md`](../topics/services/lldap.md) and
[`deployment.md`](../topics/security/openbao/deployment.md), which each use the same `step_ca_cert` role and differ only
in how the app picks up a renewed certificate.

## Issuance (once, in `deploy.yaml` Play 6)

Issuance needs the provisioner password, because there is no certificate yet to authenticate with.

```mermaid
%%{init: {"sequence": {"width": 100, "actorMargin": 10, "boxMargin": 6, "noteMargin": 6, "messageMargin": 30, "wrap": true}}}%%
sequenceDiagram
    participant Role as step_ca_cert<br/>role
    participant Step as step-cli<br/>container
    participant CA as step-ca
    participant Vol as app_certs<br/>volume
    participant App as app<br/>container

    Role->>Vol: certificate already there?
    Note over Role,Vol: if yes, compare its names<br/>to the requested ones and stop
    Role->>Role: write provisioner password<br/>to a 0600 scratch file
    Role->>Step: run step ca certificate (JWK provisioner)
    Step->>CA: request, authenticated<br/>by the password
    CA-->>Step: signed certificate
    Step->>Vol: fullchain.pem, privkey.pem
    Role->>Vol: chown to the app's user,<br/>if the image needs it
    Role->>App: restart so it loads<br/>the certificate
    Role->>Role: delete the scratch<br/>password file
    Role->>Role: install cert-renewer units<br/>and enable the timer
```

## Renewal (every timer firing, on the host)

Renewal authenticates with the existing certificate over mTLS, so it never touches the provisioner password.

```mermaid
%%{init: {"sequence": {"width": 100, "actorMargin": 10, "boxMargin": 6, "noteMargin": 6, "messageMargin": 30, "wrap": true}}}%%
sequenceDiagram
    participant Svc as cert-renewer<br/>@app.service
    participant Step as step-cli<br/>container
    participant CA as step-ca
    participant Vol as app_certs<br/>volume
    participant App as app<br/>container

    Note over Svc: started by cert-renewer@app.timer
    Svc->>Step: ExecCondition:<br/>step certificate needs-renewal
    Step->>Vol: read fullchain.pem
    alt not due
        Step-->>Svc: exit 1,<br/>unit skipped
    else due
        Svc->>Step: ExecStart:<br/>step ca renew (mTLS)
        Step->>CA: renew with the<br/>current certificate
        CA-->>Step: renewed certificate
        Step->>Vol: overwrite fullchain.pem,<br/>privkey.pem
        Svc->>Vol: ExecStartPost: chown,<br/>if CHOWN_IMAGE is set
        alt RENEW_ACTION=signal
            Svc->>App: docker kill --signal=HUP
        else restart
            Svc->>App: docker compose restart
        end
    end
    Note over Svc,CA: any failure runs<br/>OnFailure: telegram-notify@app
```

Which action an app uses is in its own `/etc/cert-renewer/<app>.env`: OpenBao sends `SIGHUP` so a renewal doesn't
reseal it ([`deployment.md`](../topics/security/openbao/deployment.md#cert-renewal-uses-sighup-not-a-restart)), and lldap restarts.
