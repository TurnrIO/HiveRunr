"""Email Trigger only signs in to a mail server that proves who it is."""
import datetime
import ipaddress
import logging
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.nodes import trigger_email


@pytest.fixture
def mail_server(tmp_path, monkeypatch):
    """start(name, trusted, days) runs an IMAP server with such a certificate; returns its port and what it was sent."""
    listeners = []

    def start(name="localhost", trusted=True, days=1):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
        now = datetime.datetime.now(datetime.timezone.utc)
        names = [x509.DNSName(name)] + ([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))] if name == "localhost" else [])
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
                .serial_number(1).not_valid_before(now - datetime.timedelta(days=9)).not_valid_after(now + datetime.timedelta(days=days))
                .add_extension(x509.SubjectAlternativeName(names), False)
                .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
        pem = tmp_path / "cert.pem"
        pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (tmp_path / "key.pem").write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        if trusted:
            monkeypatch.setenv("SSL_CERT_FILE", str(pem))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(pem, tmp_path / "key.pem")
        listener = socket.create_server(("127.0.0.1", 0))
        listener.settimeout(10)
        listeners.append(listener)
        sent = []

        def serve():
            try:
                with context.wrap_socket(listener.accept()[0], server_side=True) as conn:
                    conn.settimeout(10)
                    conn.sendall(b"* OK ready\r\n")
                    for line in conn.makefile("rb"):
                        sent.append(line)
                        tag, command = line.split()[:2]
                        if command == b"CAPABILITY":
                            conn.sendall(b"* CAPABILITY IMAP4rev1\r\n" + tag + b" OK done\r\n")
                        else:
                            conn.sendall(tag + b" NO wrong password\r\n")
            except OSError:
                pass   # the step hung up

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        return listener.getsockname()[1], sent, thread

    yield start
    for listener in listeners:
        listener.close()


def read(port):
    config = {"host": "localhost", "port": str(port), "username": "ann", "password": "sekret"}
    return trigger_email.run(config, {}, {}, logging.getLogger("test"))["__error"]


@pytest.mark.parametrize("certificate", [{"trusted": False}, {"name": "other.test"}, {"days": -1}],
                         ids=["self-signed", "other name", "expired"])
def test_password_is_not_sent_to_a_server_without_a_valid_certificate(mail_server, certificate):
    port, sent, thread = mail_server(**certificate)
    error = read(port)
    thread.join(10)
    assert "certificate of localhost is not valid" in error and "sekret" not in error
    assert sent == []


def test_signs_in_to_a_server_with_a_valid_certificate(mail_server):
    port, sent, thread = mail_server()
    assert "login failed" in read(port)
    assert any(b"sekret" in line for line in sent)
