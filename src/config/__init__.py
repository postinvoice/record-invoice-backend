import socket

# Force all socket connections (including SMTP) to use IPv4 to prevent IPv6 routing errors in container hosts
_orig_create_connection = socket.create_connection

def _ipv4_create_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    host, port = address
    try:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        err = None
        for res in infos:
            af, socktype, proto, canonname, sa = res
            sock = None
            try:
                sock = socket.socket(af, socktype, proto)
                if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sa)
                return sock
            except Exception as e:
                err = e
                if sock is not None:
                    sock.close()
        if err is not None:
            raise err
        else:
            raise socket.error("getaddrinfo returned empty list")
    except Exception:
        return _orig_create_connection(address, timeout, source_address)

socket.create_connection = _ipv4_create_connection


from .celery import app as celery_app

__all__ = ("celery_app",)

