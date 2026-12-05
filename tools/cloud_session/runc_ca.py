#!/usr/bin/python3 -I
"""runc wrapper: makes each new container trust the certificate authorities the session's environment added, and a dockerd inside it pull
through the registry mirrors the session's own daemon uses.

`cloud_session.prepare` copies this file to the session's machine and names it as dockerd's runtime, so it runs by itself
on that machine's python3 and imports only the standard library.
"""

import glob
import json
import os
import re
import sys

RUNC = "/usr/bin/runc"
DAEMON_JSON = "/etc/docker/daemon.json"
BUNDLE = "/root/.ccr/ca-bundle.crt"
STANDARD = "/usr/share/ca-certificates/mozilla/*.crt"
PEM = re.compile(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.DOTALL)


def certificates(path):
    with open(path) as handle:
        return PEM.findall(handle.read())


def key(certificate):
    return "".join(certificate.split())


def added(bundle=BUNDLE, standard=STANDARD):
    """The certificates in the environment's bundle that Mozilla's set lacks."""
    known = {key(c) for path in glob.glob(standard) for c in certificates(path)}
    if not known:
        sys.exit("runc-ca: no Mozilla certificates to compare against")
    return list({key(c): c for c in certificates(bundle) if key(c) not in known}.values())


def inside(root, path):
    """Whether `path` is under `root` once links are followed: an image's symlink must not send a write outside its own root."""
    return os.path.realpath(path).startswith(root + os.sep)


def trust(root, extra):
    """Add `extra` to the trust store of the container filesystem at `root`, and write nothing outside it."""
    root = os.path.realpath(root)
    store = os.path.join(root, "etc/ssl/certs/ca-certificates.crt")
    if not inside(root, store) or not os.path.isfile(store):
        return
    present = {key(c) for c in certificates(store)}
    missing = [c for c in extra if key(c) not in present]
    if missing:
        with open(store, "a") as handle:
            handle.write("\n" + "\n".join(missing) + "\n")
    local = os.path.join(root, "usr/local/share/ca-certificates")
    if not inside(root, local):
        return
    os.makedirs(local, exist_ok=True)
    # One certificate to a file, so update-ca-certificates in the container keeps them.
    for number, certificate in enumerate(extra):
        target = os.path.join(local, f"session-egress-{number}.crt")
        if not os.path.islink(target):
            with open(target, "w") as handle:
                handle.write(certificate + "\n")


def read_json(path):
    """The JSON in the file at `path`, or None when it cannot be read or parsed."""
    try:
        with open(path) as handle:
            return json.load(handle)
    except OSError:
        return None
    except ValueError:
        return None


def mirrors(path=DAEMON_JSON):
    """The registry mirrors the session's own daemon is set to use, none when it has no readable config."""
    settings = read_json(path)
    found = settings.get("registry-mirrors") if isinstance(settings, dict) else None
    return found if isinstance(found, list) else []


def mirror(root, registry_mirrors):
    """Name `registry_mirrors` in the daemon.json of a container that holds a dockerd, unless that file already names some.

    A scenario's instance runs its own dockerd, which would pull from Docker Hub with no mirror and spend the anonymous pull allowance.
    The other keys of the file stay, and a file that is not a JSON object is left as it is.
    """
    root = os.path.realpath(root)
    dockerd = os.path.join(root, "usr/bin/dockerd")
    config = os.path.join(root, "etc/docker/daemon.json")
    if not registry_mirrors or not inside(root, dockerd) or not os.path.isfile(dockerd) or not inside(root, config):
        return
    settings = read_json(config) if os.path.exists(config) else {}
    if not isinstance(settings, dict) or "registry-mirrors" in settings:
        return
    os.makedirs(os.path.dirname(config), exist_ok=True)
    with open(config, "w") as handle:
        json.dump({**settings, "registry-mirrors": registry_mirrors}, handle, indent=2)
        handle.write("\n")


def container_root(args):
    """The filesystem of the container `args` create, or None when they create none."""
    if "create" not in args or "--bundle" not in args:
        return None
    bundle = args[args.index("--bundle") + 1]
    with open(os.path.join(bundle, "config.json")) as handle:
        return os.path.join(bundle, json.load(handle)["root"]["path"])


def main(args):
    root = container_root(args)
    if root is not None:
        trust(root, added())
        mirror(root, mirrors())
    os.execv(RUNC, ["runc", *args])  # noqa: S606 -- hands over to runc with the arguments dockerd gave


if __name__ == "__main__":
    main(sys.argv[1:])
