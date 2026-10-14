"""IP real del cliente detrás de proxies de confianza y pertenencia a redes configuradas."""

from ipaddress import ip_network

import pytest

from app.client_ip import in_networks, resolve_client_ip

PROXY = [ip_network("10.9.0.0/29")]


@pytest.mark.parametrize(
    ("peer", "xff", "proxies", "expected"),
    [
        ("10.0.0.5", None, [], "10.0.0.5"),
        ("10.0.0.5", "203.0.113.5", [], "10.0.0.5"),  # sin proxies configurados: se ignora XFF
        ("10.0.0.5", "203.0.113.5", PROXY, "10.0.0.5"),  # el par no es proxy: XFF puede ser falso
        ("10.9.0.1", "203.0.113.5", PROXY, "203.0.113.5"),
        ("10.9.0.1", "1.1.1.1, 203.0.113.5", PROXY, "203.0.113.5"),  # el primero lo pone el cliente
        ("10.9.0.1", "203.0.113.5, 10.9.0.2", PROXY, "203.0.113.5"),  # cadena de proxies propios
        ("10.9.0.1", "10.9.0.3, 10.9.0.2", PROXY, "10.9.0.3"),  # todo son proxies: el más lejano
        ("10.9.0.1", None, PROXY, "10.9.0.1"),
        ("10.9.0.1", "basura, 203.0.113.5", PROXY, "203.0.113.5"),
        ("10.9.0.1", "203.0.113.5, basura", PROXY, "10.9.0.1"),  # valor ilegible: no se confía más allá
        # Con puerto o IPv6 entre corchetes el salto es ilegible: se usa la IP del proxy (configura el proxy
        # para que escriba solo la IP; ver docs/reglas-negocio.md §8).
        ("10.9.0.1", "203.0.113.5:5678", PROXY, "10.9.0.1"),
        ("10.9.0.1", "[2001:db8::1]", PROXY, "10.9.0.1"),
        ("10.9.0.1", "2001:db8::1", PROXY, "2001:db8::1"),
        (None, None, [], "desconocida"),
    ],
)
def test_resolve_client_ip(peer, xff, proxies, expected):
    assert resolve_client_ip(peer, xff, proxies) == expected


def test_in_networks():
    nets = [ip_network("192.168.10.0/24"), ip_network("2001:db8::/32")]
    assert in_networks("192.168.10.200", nets)
    assert in_networks("2001:db8::1", nets)
    assert not in_networks("192.168.11.1", nets)
    assert not in_networks("desconocida", nets)
    assert not in_networks("192.168.10.1", [])
