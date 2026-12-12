import ssl
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from wrislib.core.tls import _verified_context


def issue(name, parent=None):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    issuer, signing_key = (subject, key) if parent is None else (parent[0].subject, parent[1])
    now = datetime.now(timezone.utc)
    ca = name != "indiawris.gov.in"
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if not ca:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), False)
    return builder.sign(signing_key, hashes.SHA256()), key


def pem(pair):
    return pair[0].public_bytes(serialization.Encoding.PEM).decode("ascii")


def handshake(client, server, hostname):
    outgoing, incoming = ssl.MemoryBIO(), ssl.MemoryBIO()
    peer = client.wrap_bio(incoming, outgoing, server_hostname=hostname)
    service = server.wrap_bio(outgoing, incoming, server_side=True)
    for _ in range(10):
        try:
            peer.do_handshake()
            return
        except ssl.SSLWantReadError:
            try:
                service.do_handshake()
            except ssl.SSLWantReadError:
                pass
    pytest.fail("handshake stalled")


def test_replacement_issuer_requires_trusted_root_and_hostname(tmp_path):
    root = issue("Test root")
    issuer = issue("Replacement intermediate", root)
    leaf = issue("indiawris.gov.in", issuer)
    chain, key = tmp_path / "chain.pem", tmp_path / "key.pem"
    key.write_bytes(leaf[1].private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    chain.write_text(pem(leaf) + pem(issuer))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(chain, key)
    client = _verified_context()
    client.load_verify_locations(cadata=pem(root))
    handshake(client, server, "indiawris.gov.in")
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(client, server, "other.example")
    chain.write_text(pem(leaf))
    server.load_cert_chain(chain, key)
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(client, server, "indiawris.gov.in")
    partial = _verified_context()
    partial.load_verify_locations(cadata=pem(issuer))
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(partial, server, "indiawris.gov.in")
