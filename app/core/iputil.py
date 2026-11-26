"""IP 归一化工具（限流 key 与 INET 列共用）。"""
import ipaddress


def sanitize_ip(value: str | None) -> str | None:
    """归一化客户端 IP 为合法 IPv4/IPv6 字符串；非法→None（存 NULL / Redis subject 用 'unknown'）。"""
    if not value:
        return None
    v = value.strip()
    candidates = [v]
    if v.count(":") == 1:
        candidates.append(v.split(":", 1)[0])
    for cand in candidates:
        try:
            addr = ipaddress.ip_address(cand)
        except ValueError:
            continue
        return str(addr.ipv4_mapped) if addr.version == 6 and addr.ipv4_mapped else str(addr)
    return None
