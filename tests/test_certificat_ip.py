"""Certificatul Hub-ului e acceptat și pe IP-ul din rețea, iar IP-urile nepermise de CA nu îl strică."""
import socket
import ssl
import threading

import pytest
from cryptography import x509

from app import tlscert
from app.config import CONFIG

IPS = ["192.168.50.101", "169.254.1.5", "82.76.238.113"]


@pytest.fixture
def dosar(tmp_path, monkeypatch):
    for n, f in (("CA_CRT", "ca.crt"), ("CA_KEY", "ca.key")):
        monkeypatch.setattr(tlscert, n, tmp_path / f)
    monkeypatch.setattr(tlscert, "TLS", tmp_path)
    monkeypatch.setitem(CONFIG, "cert_file", str(tmp_path / "cert.pem"))
    monkeypatch.setitem(CONFIG, "key_file", str(tmp_path / "key.pem"))
    monkeypatch.setattr(tlscert.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (i, 0)) for i in IPS])
    return tmp_path


def _handshake(d, name):
    """Conectare TLS reală, cu verificarea completă a lanțului față de certificatul firmei."""
    srv = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    srv.load_cert_chain(d / "cert.pem", d / "key.pem")
    a, b = socket.socketpair()

    def serve():
        try:
            srv.wrap_socket(a, server_side=True).close()
        except (ssl.SSLError, OSError):
            a.close()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        ctx = ssl.create_default_context(cafile=str(d / "ca.crt"))
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT      # Python 3.13+ cere extensii pe care browserele nu le cer
        ctx.wrap_socket(b, server_hostname=name).close()
    finally:
        b.close()
        t.join(5)


@pytest.mark.parametrize("host", ["blade", "blade.esurvey.ro"])
def test_ip_si_nume_acceptate(dosar, monkeypatch, host):
    monkeypatch.setattr(tlscert.socket, "gethostname", lambda: host)
    tlscert.ensure()
    for name in ("hub.esurvey.ro", "192.168.50.101", "localhost"):
        _handshake(dosar, name)
    with pytest.raises(ssl.SSLCertVerificationError):
        _handshake(dosar, "82.76.238.113")


def test_certificatul_vechi_e_refacut_o_singura_data(dosar, monkeypatch):
    lan = tlscert._lan_ips
    monkeypatch.setattr(tlscert, "_lan_ips", lambda: ["127.0.0.1"])      # ca în 0.2.8: fără IP-ul din rețea
    tlscert.ensure()
    vechi, ca = (dosar / "cert.pem").read_bytes(), (dosar / "ca.crt").read_bytes()
    monkeypatch.setattr(tlscert, "_lan_ips", lan)
    tlscert.ensure()
    nou = (dosar / "cert.pem").read_bytes()
    assert nou != vechi and (dosar / "ca.crt").read_bytes() == ca
    tlscert.ensure()
    assert (dosar / "cert.pem").read_bytes() == nou
    # la boot, cu rețeaua încă nepornită, certificatul bun rămâne
    monkeypatch.setattr(tlscert, "_lan_ips", lambda: ["127.0.0.1"])
    tlscert.ensure()
    assert (dosar / "cert.pem").read_bytes() == nou
    assert x509.load_pem_x509_certificate(nou).not_valid_before_utc
