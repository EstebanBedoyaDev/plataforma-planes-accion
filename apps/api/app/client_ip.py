"""IP real del cliente para el bloqueo de login.

X-Forwarded-For solo se acepta si la conexión viene de un proxy de confianza (TRUSTED_PROXIES); se recorre de
derecha a izquierda saltando proxies propios: lo que está más a la izquierda lo escribe el cliente y puede ser falso.
"""

from collections.abc import Sequence
from ipaddress import IPv4Network, IPv6Network, ip_address

UNKNOWN = "desconocida"

Network = IPv4Network | IPv6Network


def in_networks(ip: str, networks: Sequence[Network]) -> bool:
    try:
        addr = ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def resolve_client_ip(peer: str | None, forwarded_for: str | None, trusted_proxies: Sequence[Network]) -> str:
    if not peer:
        return UNKNOWN
    if not forwarded_for or not in_networks(peer, trusted_proxies):
        return peer
    ip = peer
    for hop in reversed([h.strip() for h in forwarded_for.split(",")]):
        try:
            ip_address(hop)
        except ValueError:
            return ip  # valor ilegible: no se confía en nada más a la izquierda
        ip = hop
        if not in_networks(hop, trusted_proxies):
            return hop
    return ip
