"""Explicit, session-scoped checkout server for the desktop administrator."""
from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path
import secrets
import socket
import ssl
import tempfile
import threading
import time

import uvicorn
from shop_api import create_shop_app


def _windows_protect(data, *, decrypt=False):
    """Use Windows user-scoped DPAPI. No application-managed master key."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming, outgoing = Blob(len(data), buffer), Blob()
    if not fn(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        kernel.LocalFree(outgoing.data)


def _password_file(private):
    return Path(str(private) + ".secret")


def _key_password(private, *, create=False):
    secret = _password_file(private)
    if create and not secret.exists():
        password = secrets.token_urlsafe(32).encode("ascii")
        protected = _windows_protect(password) if os.name == "nt" else password
        # On POSIX the separate password file is protected by owner-only mode.
        fd = os.open(secret, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(protected)
            stream.flush()
            os.fsync(stream.fileno())
    data = secret.read_bytes()
    if os.name != "nt" and secret.stat().st_mode & 0o077:
        raise PermissionError("TLS password file must be owner-only.")
    if os.name == "nt":
        data = _windows_protect(data, decrypt=True)
    return data.decode("ascii")


def _protect_existing_key(public, private):
    """Encrypt a legacy key in place without changing its certificate identity."""
    from cryptography.hazmat.primitives import serialization

    raw = private.read_bytes()
    encrypted = b"ENCRYPTED PRIVATE KEY" in raw.splitlines()[0]
    password = _key_password(private, create=not encrypted)
    if not encrypted:
        key = serialization.load_pem_private_key(raw, password=None)
        encoded = key.private_bytes(serialization.Encoding.PEM,
                                    serialization.PrivateFormat.PKCS8,
                                    serialization.BestAvailableEncryption(password.encode("ascii")))
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=private.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(public, temp, password)
            os.replace(temp, private)
            temp = None
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(public, private, password)
    return password


def local_addresses():
    return ["127.0.0.1"] + sorted({host for host in socket.gethostbyname_ex(socket.gethostname())[2]
        if any(ipaddress.ip_address(host) in ipaddress.ip_network(net)
               for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))})


def certificate(folder, host):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    folder.mkdir(parents=True, exist_ok=True)
    public=folder / (host+".crt")
    private=folder / (host+".key")
    now=datetime.now(timezone.utc)
    if not public.exists() and not private.exists():
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"Yuva Billing")])
        cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name)
              .public_key(key.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
              .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))]),False)
              .add_extension(x509.BasicConstraints(ca=False,path_length=None),True)
              .sign(key,hashes.SHA256()))
        password = _key_password(private, create=True)
        fd = os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(password.encode("ascii"))))
        with public.open("xb") as stream:
            stream.write(cert.public_bytes(serialization.Encoding.PEM))
    _protect_existing_key(public, private)
    cert=x509.load_pem_x509_certificate(public.read_bytes())
    if now >= cert.not_valid_after_utc:
        raise ValueError("The billing certificate has expired. Renew it before connecting tills.")
    return public,private


class BillingHost:
    def __init__(self):
        self.thread=None
        self.server=None
        self.url=""
        self.public=None
        self.failure=None

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive() and self.server.started and not self.server.should_exit)

    def start(self, db, host, folder, port=8765):
        if self.thread and self.thread.is_alive():
            raise RuntimeError("Server already active.")
        if host not in local_addresses():
            raise ValueError("Select a local shop address.")
        self.failure=None
        self.public,key=certificate(Path(folder),host)
        password = _key_password(key)
        listener=socket.socket()
        try:
            listener.bind((host, port))
            self.url=f"https://{host}:{listener.getsockname()[1]}"
            self.server=uvicorn.Server(uvicorn.Config(create_shop_app(db), log_config=None,
                access_log=False,proxy_headers=False,loop="asyncio",http="h11",ws="none",
                lifespan="on",timeout_graceful_shutdown=6,ssl_certfile=str(self.public),
                ssl_keyfile=str(key),ssl_keyfile_password=password))
            def run():
                try:
                    self.server.run(sockets=[listener])
                except (Exception,SystemExit) as exc:
                    self.failure=str(exc)
                finally:
                    listener.close()
            self.thread=threading.Thread(target=run,daemon=True)
            self.thread.start()
            deadline=time.monotonic()+10
            while not self.running and self.thread.is_alive() and time.monotonic()<deadline:
                time.sleep(.025)
            if not self.running:
                self.stop()
                raise RuntimeError(self.failure or "Billing server did not start.")
        except Exception:
            listener.close()
            raise

    def stop(self):
        if self.thread and self.thread.is_alive():
            self.server.should_exit=True
            self.thread.join(12)
            if self.thread.is_alive():
                raise RuntimeError("Still finishing network requests. Retry after a few seconds.")
