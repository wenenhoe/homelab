"""Unit tests for rotation_read_watcher.py.

Run via `uv run pytest ansible/tests/ -v`. Imports across the
docker/openbao/watcher boundary deliberately - that script is
hand-installed, not part of the ansible/ package tree, but still
gets real test coverage like everything else in this repo.

The R2 fixture lines below are copied verbatim from a real audit-log
capture against a live 2.6.2 instance (the spike that grounded ADR 0026's
watcher design) - not synthesized, so the exact field shapes are
trustworthy. The other paths reuse those lines with only the path swapped:
the audit device writes the same shape for every KV read.
"""

from __future__ import annotations

import datetime
import http.server
import ssl
import sys
import threading
from unittest.mock import create_autospec, patch

import hvac
import pytest
import requests
import rotation_read_watcher as watcher
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

REAL_R2_REQUEST_LINE = (
    '{"time":"2026-09-09T06:12:11.937092952Z","type":"request","auth":{"client_token":"hmac-sha256:x",'
    '"accessor":"hmac-sha256:y","display_name":"approle","policies":["controller","default"],'
    '"token_policies":["controller","default"],"policy_results":{"allowed":true,"granting_policies":'
    '[{"name":"controller","namespace_id":"root","type":"acl"}]},"metadata":{"role_name":"controller"},'
    '"entity_id":"5cb4e785-fe8a-5d82-b991-31e74980d2b8","token_type":"service","token_ttl":3600,'
    '"token_issue_time":"2026-09-09T13:54:37+08:00"},"request":{"id":"c85c8c0a-fe1e-1905-3969-05389499a36e",'
    '"client_id":"5cb4e785-fe8a-5d82-b991-31e74980d2b8","operation":"read","mount_point":"secret/",'
    '"mount_type":"kv","mount_running_version":"v2.6.2+builtin.bao","mount_class":"secret",'
    '"client_token":"hmac-sha256:x","client_token_accessor":"hmac-sha256:y","namespace":{"id":"root"},'
    '"path":"secret/data/cloud_credentials/rotation/_rotation-key-cloudflare-r2-token",'
    '"remote_address":"127.0.0.1","remote_port":50326}}'
)

REAL_R2_RESPONSE_LINE = (
    '{"time":"2026-09-09T06:12:11.93737049Z","type":"response","auth":{"client_token":"hmac-sha256:x",'
    '"display_name":"approle","metadata":{"role_name":"controller"}},"request":{"operation":"read",'
    '"path":"secret/data/cloud_credentials/rotation/_rotation-key-cloudflare-r2-token"},'
    '"response":{"data":{"data":{"value":"hmac-sha256:z"}}}}'
)

ROTATION_PREFIX = "secret/data/cloud_credentials/rotation/"
R2_PATH = ROTATION_PREFIX + "_rotation-key-cloudflare-r2-token"
B2_PATH = ROTATION_PREFIX + "_rotation-key-backblaze-b2-application-key"
OCI_PATH = ROTATION_PREFIX + "_rotation-key-oci-client-secret"


def _with_path(line: str, path: str) -> str:
    assert R2_PATH in line
    return line.replace(R2_PATH, path)


REAL_UNRELATED_LINE = (
    '{"time":"2026-09-09T06:11:55.374857106Z","type":"request","auth":{"policy_results":{"allowed":true},'
    '"token_type":"default"},"request":{"id":"6d29a0c9-8215-cbba-c7cf-cdd8270f45b1","operation":"read",'
    '"mount_point":"sys/","mount_type":"system","path":"sys/internal/ui/mounts/secret",'
    '"remote_address":"127.0.0.1","remote_port":45854}}'
)


@pytest.fixture
def hvac_client() -> hvac.Client:
    """A real hvac.Client whose network calls are autospec'd stand-ins.

    Every request funnels through the adapter, so nothing can leave the
    process; the calls the watcher makes are stubbed on top with their real
    signatures. token starts as None so a token in the environment never
    reaches a test.
    """
    client = hvac.Client(url=watcher.OPENBAO_BASE_URL)
    client.token = None
    for name in ("request", "get", "post", "put", "delete", "list"):
        setattr(client.adapter, name, create_autospec(getattr(client.adapter, name)))
    for owner, name in ((client.secrets.kv.v2, "read_secret_version"), (client.auth.approle, "login")):
        setattr(owner, name, create_autospec(getattr(owner, name)))
    return client


def _ok_response() -> requests.Response:
    resp = requests.Response()
    resp.status_code = 200
    return resp


class TestMatchWatchedRead:
    def test_extracts_the_read_details_from_a_real_request_line(self):
        match = watcher.match_watched_read(REAL_R2_REQUEST_LINE)
        assert match is not None
        assert match["role_name"] == "controller"
        assert match["display_name"] == "approle"
        assert match["remote_address"] == "127.0.0.1"

    @pytest.mark.parametrize(
        ("path", "secret"),
        [
            pytest.param(R2_PATH, "_rotation-key-cloudflare-r2-token", id="r2"),
            pytest.param(B2_PATH, "_rotation-key-backblaze-b2-application-key", id="b2"),
            pytest.param(OCI_PATH, "_rotation-key-oci-client-secret", id="oci"),
        ],
    )
    def test_matches_a_read_of_each_rotation_secret_and_names_it(self, path, secret):
        match = watcher.match_watched_read(_with_path(REAL_R2_REQUEST_LINE, path))
        assert match is not None
        assert match["secret"] == secret

    def test_watches_exactly_the_three_secret_bearing_paths(self):
        assert {R2_PATH, B2_PATH, OCI_PATH} == watcher.WATCHED_PATHS

    @pytest.mark.parametrize(
        "line",
        [
            pytest.param(REAL_R2_RESPONSE_LINE, id="response-line-for-the-same-read"),
            pytest.param(REAL_UNRELATED_LINE, id="unrelated-path"),
            pytest.param(_with_path(REAL_R2_REQUEST_LINE, ROTATION_PREFIX + "_rotation-key-backblaze-b2-key-id"), id="b2-key-id"),
            pytest.param(_with_path(REAL_R2_REQUEST_LINE, ROTATION_PREFIX + "_rotation-key-oci-client-id"), id="oci-client-id"),
            pytest.param(_with_path(REAL_R2_REQUEST_LINE, ROTATION_PREFIX + "_rotation-key-oci-app-id"), id="oci-app-id"),
            pytest.param(_with_path(REAL_R2_REQUEST_LINE, ROTATION_PREFIX + "_rotation-key-oci-domain-url"), id="oci-domain-url"),
            pytest.param(_with_path(REAL_R2_REQUEST_LINE, ROTATION_PREFIX + "_rotation-key-oci-created-at"), id="oci-created-at"),
            pytest.param(REAL_R2_REQUEST_LINE.replace('"path":"' + R2_PATH + '"', '"path":["' + R2_PATH + '"]'), id="path-that-is-not-a-string"),
            pytest.param("not json at all {{{", id="malformed-json"),
            pytest.param("", id="empty-line"),
            pytest.param("[1, 2, 3]", id="json-that-is-not-a-dict"),
            pytest.param(REAL_R2_REQUEST_LINE.replace('"operation":"read"', '"operation":"update"'), id="write-to-the-same-path"),
        ],
    )
    def test_ignores_a_line_that_is_not_a_read_of_a_watched_secret(self, line):
        assert watcher.match_watched_read(line) is None


class TestSendAlert:
    @patch("rotation_read_watcher.requests.post", autospec=True)
    def test_includes_topic_id_when_present(self, mock_post):
        mock_post.return_value = _ok_response()
        telegram = {"token": "t", "chat_id": "c", "topic_id": "42"}
        match = {"time": "now", "secret": "s", "role_name": "controller", "display_name": "approle", "remote_address": "1.2.3.4"}

        watcher.send_alert(telegram, match)

        _, kwargs = mock_post.call_args
        assert kwargs["data"]["message_thread_id"] == "42"

    @patch("rotation_read_watcher.requests.post", autospec=True)
    def test_omits_topic_id_when_blank(self, mock_post):
        mock_post.return_value = _ok_response()
        telegram = {"token": "t", "chat_id": "c", "topic_id": ""}
        match = {"time": "now", "secret": "s", "role_name": "controller", "display_name": "approle", "remote_address": "1.2.3.4"}

        watcher.send_alert(telegram, match)

        _, kwargs = mock_post.call_args
        assert "message_thread_id" not in kwargs["data"]

    @patch("rotation_read_watcher.requests.post", autospec=True)
    def test_escapes_html_special_characters_in_match_fields(self, mock_post):
        mock_post.return_value = _ok_response()
        telegram = {"token": "t", "chat_id": "c", "topic_id": ""}
        match = {"time": "now", "secret": "s", "role_name": "<script>", "display_name": "approle", "remote_address": "1.2.3.4"}

        watcher.send_alert(telegram, match)

        _, kwargs = mock_post.call_args
        assert "<script>" not in kwargs["data"]["text"]
        assert "&lt;script&gt;" in kwargs["data"]["text"]

    @patch("rotation_read_watcher.requests.post", autospec=True)
    def test_names_the_secret_that_was_read(self, mock_post):
        mock_post.return_value = _ok_response()
        telegram = {"token": "t", "chat_id": "c", "topic_id": ""}
        match = {"time": "now", "secret": "_rotation-key-oci-client-secret", "role_name": "controller", "display_name": "approle", "remote_address": "1.2.3.4"}

        watcher.send_alert(telegram, match)

        _, kwargs = mock_post.call_args
        assert "Secret: _rotation-key-oci-client-secret" in kwargs["data"]["text"]

    @pytest.mark.parametrize(
        ("failure", "reported"),
        [
            pytest.param(
                requests.ConnectionError("Max retries exceeded with url: /bot123:abc/sendMessage"),
                "telegram: alert send failed: ConnectionError\n",
                id="transport-failure",
            ),
            pytest.param(
                requests.Timeout("Read timed out for url: https://api.telegram.org/bot123:abc/sendMessage"),
                "telegram: alert send failed: Timeout\n",
                id="timeout",
            ),
        ],
    )
    @patch("rotation_read_watcher.requests.post", autospec=True)
    def test_a_failed_send_is_reported_on_stderr_without_the_bot_token(self, mock_post, failure, reported, capsys):
        mock_post.side_effect = failure
        telegram = {"token": "123:abc", "chat_id": "c", "topic_id": ""}
        match = {"time": "now", "secret": "s", "role_name": "controller", "display_name": "approle", "remote_address": "1.2.3.4"}

        sent = watcher.send_alert(telegram, match)

        assert sent is False
        assert capsys.readouterr().err == reported

    @patch("rotation_read_watcher.requests.post", autospec=True)
    def test_a_rejected_send_reports_the_http_status_without_the_bot_token(self, mock_post, capsys):
        rejected = requests.Response()
        rejected.status_code = 401
        rejected.url = "https://api.telegram.org/bot123:abc/sendMessage"
        mock_post.return_value = rejected
        telegram = {"token": "123:abc", "chat_id": "c", "topic_id": ""}
        match = {"time": "now", "secret": "s", "role_name": "controller", "display_name": "approle", "remote_address": "1.2.3.4"}

        sent = watcher.send_alert(telegram, match)

        assert sent is False
        assert capsys.readouterr().err == "telegram: alert send failed: HTTPError (HTTP 401)\n"


class TestWatch:
    @patch("rotation_read_watcher._save_state", autospec=True)
    @patch("rotation_read_watcher.subprocess.Popen", autospec=True)
    def test_calls_send_alert_exactly_once_for_a_matching_line_and_returns_the_docker_logs_exit_code(self, mock_popen, mock_save_state):
        mock_proc = mock_popen.return_value
        mock_proc.stdout = iter([REAL_R2_REQUEST_LINE + "\n", REAL_UNRELATED_LINE + "\n"])
        mock_proc.wait.return_value = 3

        with patch("rotation_read_watcher.send_alert", autospec=True) as mock_send:
            rc = watcher.watch({"token": "t", "chat_id": "c", "topic_id": ""}, None)

        assert rc == 3
        mock_send.assert_called_once()

    @patch("rotation_read_watcher._save_state", autospec=True)
    @patch("rotation_read_watcher.subprocess.Popen", autospec=True)
    def test_alerts_once_per_read_across_the_three_secrets_naming_each(self, mock_popen, mock_save_state):
        # One real read writes a request and a response line; each pair must raise one alert.
        lines = []
        for path in (R2_PATH, B2_PATH, OCI_PATH):
            lines += [_with_path(REAL_R2_REQUEST_LINE, path), _with_path(REAL_R2_RESPONSE_LINE, path)]
        mock_proc = mock_popen.return_value
        mock_proc.stdout = iter(line + "\n" for line in lines)
        mock_proc.wait.return_value = 0

        with patch("rotation_read_watcher.send_alert", autospec=True) as mock_send:
            watcher.watch({"token": "t", "chat_id": "c", "topic_id": ""}, None)

        alerted = [call.args[1]["secret"] for call in mock_send.call_args_list]
        assert alerted == [
            "_rotation-key-cloudflare-r2-token",
            "_rotation-key-backblaze-b2-application-key",
            "_rotation-key-oci-client-secret",
        ]

    @patch("rotation_read_watcher._save_state", autospec=True)
    @patch("rotation_read_watcher.subprocess.Popen", autospec=True)
    def test_a_read_is_not_saved_as_handled_when_telegram_secrets_are_unavailable(self, mock_popen, mock_save_state, capsys):
        mock_proc = mock_popen.return_value
        mock_proc.stdout = iter([REAL_R2_REQUEST_LINE + "\n"])

        with patch("rotation_read_watcher.send_alert", autospec=True) as mock_send:
            rc = watcher.watch(None, None)

        assert rc == 1
        assert "Rotation credential read" in capsys.readouterr().err
        mock_send.assert_not_called()
        mock_save_state.assert_not_called()
        mock_proc.terminate.assert_called_once()

    @patch("rotation_read_watcher._save_state", autospec=True)
    @patch("rotation_read_watcher.subprocess.Popen", autospec=True)
    def test_a_read_whose_alert_failed_is_not_saved_and_the_watcher_stops_there(self, mock_popen, mock_save_state):
        lines = [_with_path(REAL_R2_REQUEST_LINE, R2_PATH), _with_path(REAL_R2_REQUEST_LINE, B2_PATH)]
        mock_proc = mock_popen.return_value
        mock_proc.stdout = iter(line + "\n" for line in lines)

        with patch("rotation_read_watcher.send_alert", autospec=True, return_value=False) as mock_send:
            rc = watcher.watch({"token": "t", "chat_id": "c", "topic_id": ""}, None)

        assert rc == 1
        mock_send.assert_called_once()
        mock_save_state.assert_not_called()

    @patch("rotation_read_watcher._save_state", autospec=True)
    @patch("rotation_read_watcher.subprocess.Popen", autospec=True)
    def test_a_read_is_saved_once_its_alert_was_sent(self, mock_popen, mock_save_state):
        mock_proc = mock_popen.return_value
        mock_proc.stdout = iter([REAL_R2_REQUEST_LINE + "\n"])
        mock_proc.wait.return_value = 0

        with patch("rotation_read_watcher.send_alert", autospec=True, return_value=True):
            watcher.watch({"token": "t", "chat_id": "c", "topic_id": ""}, None)

        mock_save_state.assert_called_once_with(watcher.STATE_PATH, watcher.match_watched_read(REAL_R2_REQUEST_LINE))


class TestVaultLogin:
    def test_logs_in_with_the_given_role_and_secret_id(self, hvac_client):
        watcher._vault_login(hvac_client, "some-role-id", "some-secret-id")

        hvac_client.auth.approle.login.assert_called_once_with(role_id="some-role-id", secret_id="some-secret-id")


class TestReadVaultSecret:
    def test_returns_none_on_invalid_path(self, hvac_client):
        hvac_client.secrets.kv.v2.read_secret_version.side_effect = hvac.exceptions.InvalidPath
        assert watcher._read_vault_secret(hvac_client, "telegram-token") is None

    def test_returns_value_on_success(self, hvac_client):
        hvac_client.secrets.kv.v2.read_secret_version.return_value = {"data": {"data": {"value": "the-token"}}}
        assert watcher._read_vault_secret(hvac_client, "telegram-token") == "the-token"

    def test_uses_the_telegram_scope_and_mount(self, hvac_client):
        hvac_client.secrets.kv.v2.read_secret_version.return_value = {"data": {"data": {"value": "x"}}}
        watcher._read_vault_secret(hvac_client, "telegram-token")
        hvac_client.secrets.kv.v2.read_secret_version.assert_called_once_with(
            path="hosts/all/telegram/telegram-token",
            mount_point=watcher.VAULT_KV_MOUNT,
            raise_on_deleted_version=True,
        )


class TestFetchTelegramSecrets:
    @pytest.fixture
    def stub_reads(self, hvac_client):
        def _stub_reads(values: dict[str, str | None]) -> None:
            def fake_read_secret_version(path: str, **_: object) -> dict:
                name = path.rsplit("/", 1)[-1]
                if values.get(name) is None:
                    raise hvac.exceptions.InvalidPath
                return {"data": {"data": {"value": values[name]}}}

            hvac_client.secrets.kv.v2.read_secret_version.side_effect = fake_read_secret_version

        return _stub_reads

    def test_returns_none_when_token_missing(self, hvac_client, stub_reads):
        stub_reads({"telegram-token": None, "telegram-chat-id": "c"})
        assert watcher._fetch_telegram_secrets(hvac_client) is None

    def test_returns_none_when_chat_id_missing(self, hvac_client, stub_reads):
        stub_reads({"telegram-token": "t", "telegram-chat-id": None})
        assert watcher._fetch_telegram_secrets(hvac_client) is None

    def test_returns_secrets_with_empty_topic_id_when_absent(self, hvac_client, stub_reads):
        stub_reads({"telegram-token": "t", "telegram-chat-id": "c", "telegram-topic-id-backups": None})
        secrets = watcher._fetch_telegram_secrets(hvac_client)
        assert secrets == {"token": "t", "chat_id": "c", "topic_id": ""}

    def test_returns_secrets_with_topic_id_when_present(self, hvac_client, stub_reads):
        stub_reads({"telegram-token": "t", "telegram-chat-id": "c", "telegram-topic-id-backups": "42"})
        secrets = watcher._fetch_telegram_secrets(hvac_client)
        assert secrets == {"token": "t", "chat_id": "c", "topic_id": "42"}


class TestMain:
    @patch("rotation_read_watcher.watch", return_value=0, autospec=True)
    @patch("rotation_read_watcher._load_state", return_value=None, autospec=True)
    @patch("rotation_read_watcher._fetch_telegram_secrets", autospec=True)
    @patch("rotation_read_watcher._vault_login", autospec=True)
    @patch("rotation_read_watcher.hvac.Client", autospec=True)
    @patch("rotation_read_watcher._read_file", side_effect=["some-role-id", "some-secret-id", "openbao.example.test"], autospec=True)
    def test_builds_one_client_and_threads_it_through_login_and_fetch(
        self, mock_read_file, mock_client_cls, mock_login, mock_fetch, mock_load_state, mock_watch
    ):
        watcher.main()

        client_arg = mock_client_cls.return_value
        mock_login.assert_called_once_with(client_arg, "some-role-id", "some-secret-id")
        mock_fetch.assert_called_once_with(client_arg)
        _, kwargs = mock_client_cls.call_args
        assert kwargs["url"] == watcher.OPENBAO_BASE_URL
        assert kwargs["verify"] == watcher.ROOT_CA_PATH
        assert kwargs["timeout"] == watcher._TIMEOUT_SECONDS

    @patch("rotation_read_watcher.watch", autospec=True)
    @patch("rotation_read_watcher._load_state", return_value=None, autospec=True)
    @patch("rotation_read_watcher._fetch_telegram_secrets", return_value=None, autospec=True)
    @patch("rotation_read_watcher._vault_login", autospec=True)
    @patch("rotation_read_watcher._verified_client", autospec=True)
    @patch("rotation_read_watcher._read_file", side_effect=["some-role-id", "some-secret-id", "openbao.example.test"], autospec=True)
    def test_exits_without_following_the_log_when_telegram_secrets_are_unavailable(
        self, mock_read_file, mock_client, mock_login, mock_fetch, mock_load_state, mock_watch, capsys
    ):
        assert watcher.main() == 1

        mock_watch.assert_not_called()
        assert "exiting so the restart tries again" in capsys.readouterr().err

    @patch("rotation_read_watcher.watch", return_value=0, autospec=True)
    @patch("rotation_read_watcher._load_state", return_value=None, autospec=True)
    @patch("rotation_read_watcher._fetch_telegram_secrets", return_value={"token": "t", "chat_id": "c", "topic_id": ""}, autospec=True)
    @patch("rotation_read_watcher._vault_login", autospec=True)
    @patch("rotation_read_watcher.hvac.Client", autospec=True)
    @patch("rotation_read_watcher._read_file", side_effect=["some-role-id", "some-secret-id", "openbao.example.test"], autospec=True)
    def test_passes_fetched_telegram_secrets_and_prior_state_to_watch(
        self, mock_read_file, mock_client_cls, mock_login, mock_fetch, mock_load_state, mock_watch
    ):
        watcher.main()

        mock_watch.assert_called_once_with({"token": "t", "chat_id": "c", "topic_id": ""}, None)


SERVER_NAME = "openbao.example.test"


def _key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _make_ca(common_name: str) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key, now = _key(), datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(_name(common_name))
        .issuer_name(_name(common_name))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return key, cert


def _write_pem(path, cert: x509.Certificate) -> str:
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return str(path)


class _Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"initialized": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class _QuietServer(http.server.HTTPServer):
    """A client that rejects the certificate hangs up mid-request, which `socketserver` would print as a traceback; any other error still is."""

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError | ssl.SSLError):
            super().handle_error(request, client_address)


@pytest.fixture
def tls_server(tmp_path):
    """A loopback HTTPS server whose certificate is for SERVER_NAME only, signed by a throwaway CA."""
    ca_key, ca_cert = _make_ca("test root")
    key, now = _key(), datetime.datetime.now(datetime.UTC)
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name(SERVER_NAME))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(SERVER_NAME)]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    cert_path = tmp_path / "server.pem"
    cert_path.write_bytes(
        leaf.public_bytes(serialization.Encoding.PEM)
        + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path)
    server = _QuietServer(("127.0.0.1", 0), _Health)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"https://127.0.0.1:{server.server_port}", _write_pem(tmp_path / "root.pem", ca_cert)
    server.shutdown()
    server.server_close()


class TestVerifiedClient:
    """Real TLS against a local server: the connection is to 127.0.0.1, the certificate is for a DNS name."""

    @pytest.fixture
    def trusting(self, monkeypatch, tls_server):
        url, root = tls_server
        monkeypatch.setattr(watcher, "OPENBAO_BASE_URL", url)
        monkeypatch.setattr(watcher, "ROOT_CA_PATH", root)

    @pytest.mark.usefixtures("trusting")
    def test_connects_when_the_root_and_name_match(self):
        client = watcher._verified_client(SERVER_NAME)
        assert client.adapter.get("/v1/sys/health") == {"initialized": True}

    @pytest.mark.usefixtures("trusting")
    def test_refuses_a_certificate_for_another_name(self):
        client = watcher._verified_client("other.example.test")
        with pytest.raises(requests.exceptions.SSLError, match=r"(?i)hostname|doesn.t match"):
            client.adapter.get("/v1/sys/health")

    def test_refuses_a_certificate_the_root_did_not_sign(self, monkeypatch, tls_server, tmp_path):
        url, _ = tls_server
        _, other_root = _make_ca("another root")
        monkeypatch.setattr(watcher, "OPENBAO_BASE_URL", url)
        monkeypatch.setattr(watcher, "ROOT_CA_PATH", _write_pem(tmp_path / "other.pem", other_root))
        client = watcher._verified_client(SERVER_NAME)
        with pytest.raises(requests.exceptions.SSLError, match="CERTIFICATE_VERIFY_FAILED"):
            client.adapter.get("/v1/sys/health")
