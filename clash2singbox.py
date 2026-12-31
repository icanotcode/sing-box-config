#!/usr/bin/env python3
"""Convert a Clash / Mihomo YAML subscription config to a sing-box 1.12+ / 1.14+ JSON config."""

import argparse
from collections import Counter
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

import yaml


def convert_rule_provider_url(name: str, cfg: dict[str, Any]) -> tuple[str, str]:
    """Map Clash rule-provider URLs (.mrs / .yaml) to sing-box rule-set URLs (.srs / .json)."""
    url = cfg.get("url", "")

    # MetaCubeX/meta-rules-dat: meta branch (.mrs) -> sing branch (.srs)
    if "MetaCubeX/meta-rules-dat/meta/" in url and url.endswith(".mrs"):
        return url.replace("/meta/", "/sing/").replace(".mrs", ".srs"), "binary"

    # AWAvenue-Ads-Rule Clash YAML -> Singbox JSON
    if "AWAvenue-Ads-Rule-Clash.yaml" in url:
        return url.replace("AWAvenue-Ads-Rule-Clash.yaml", "AWAvenue-Ads-Rule-Singbox.json"), "source"

    # anti-ad mihomo.mrs -> anti-ad-sing-box.srs
    if "anti-ad.github.io/master/docs/mihomo.mrs" in url:
        return url.replace("mihomo.mrs", "anti-ad-sing-box.srs"), "binary"

    # Fallback: if already .srs or .json
    if url.endswith(".srs"):
        return url, "binary"
    if url.endswith(".json"):
        return url, "source"

    raise ValueError(f"Unsupported rule-provider format for '{name}': {url}")


def convert_proxy(p: dict[str, Any]) -> dict[str, Any]:
    """Convert a single Clash proxy entry to a sing-box outbound."""
    ptype = p.get("type")
    tag = p["name"]

    if ptype == "trojan":
        out: dict[str, Any] = {
            "type": "trojan",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "password": p["password"],
            "tls": {
                "enabled": True,
                "server_name": p.get("sni") or p["server"],
            },
        }
        if p.get("skip-cert-verify"):
            out["tls"]["insecure"] = True
        if p.get("alpn"):
            out["tls"]["alpn"] = list(p["alpn"])
        if p.get("client-fingerprint"):
            out["tls"]["utls"] = {
                "enabled": True,
                "fingerprint": p["client-fingerprint"],
            }
        if p.get("udp") is False:
            out["network"] = "tcp"

        network = p.get("network")
        if network == "grpc":
            grpc_opts = p.get("grpc-opts") or {}
            out["transport"] = {
                "type": "grpc",
                "service_name": grpc_opts.get("grpc-service-name", ""),
            }
        elif network == "ws":
            ws_opts = p.get("ws-opts") or {}
            ws_transport: dict[str, Any] = {
                "type": "ws",
                "path": ws_opts.get("path", "/"),
            }
            if ws_opts.get("headers"):
                ws_transport["headers"] = ws_opts["headers"]
            out["transport"] = ws_transport
        return out

    if ptype == "ss":
        out = {
            "type": "shadowsocks",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "method": p["cipher"],
            "password": p["password"],
        }
        if p.get("udp") is False:
            out["network"] = "tcp"
        return out

    if ptype == "vless":
        out = {
            "type": "vless",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "uuid": p["uuid"],
        }
        if p.get("flow"):
            out["flow"] = p["flow"]
        if p.get("tls"):
            out["tls"] = {
                "enabled": True,
                "server_name": p.get("servername") or p.get("sni") or p["server"],
            }
            if p.get("skip-cert-verify"):
                out["tls"]["insecure"] = True
            if p.get("client-fingerprint"):
                out["tls"]["utls"] = {
                    "enabled": True,
                    "fingerprint": p["client-fingerprint"],
                }
            if p.get("reality-opts"):
                out["tls"]["reality"] = {
                    "enabled": True,
                    "public_key": p["reality-opts"].get("public-key", ""),
                    "short_id": p["reality-opts"].get("short-id", ""),
                }
        return out

    if ptype == "vmess":
        out = {
            "type": "vmess",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "uuid": p["uuid"],
            "security": p.get("cipher", "auto"),
            "alter_id": int(p.get("alterId", 0)),
        }
        if p.get("tls"):
            out["tls"] = {
                "enabled": True,
                "server_name": p.get("servername") or p.get("sni") or p["server"],
            }
            if p.get("skip-cert-verify"):
                out["tls"]["insecure"] = True
        if p.get("network") == "ws":
            ws_opts = p.get("ws-opts") or {}
            out["transport"] = {
                "type": "ws",
                "path": ws_opts.get("path", "/"),
                "headers": ws_opts.get("headers", {}),
            }
        return out

    if ptype == "hysteria2":
        out = {
            "type": "hysteria2",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "password": p["password"],
            "tls": {
                "enabled": True,
                "server_name": p.get("sni") or p["server"],
            },
        }
        if p.get("skip-cert-verify"):
            out["tls"]["insecure"] = True
        return out

    if ptype == "anytls":
        out = {
            "type": "anytls",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "password": p["password"],
            "tls": {
                "enabled": True,
                "server_name": p.get("sni") or p.get("servername") or p["server"],
            },
        }
        if p.get("skip-cert-verify"):
            out["tls"]["insecure"] = True
        if p.get("alpn"):
            out["tls"]["alpn"] = list(p["alpn"])
        if p.get("client-fingerprint"):
            out["tls"]["utls"] = {
                "enabled": True,
                "fingerprint": p["client-fingerprint"],
            }
        for clash_key, sb_key in (
            ("idle-session-check-interval", "idle_session_check_interval"),
            ("idle-session-timeout", "idle_session_timeout"),
        ):
            val = p.get(clash_key)
            if val is not None:
                out[sb_key] = val if isinstance(val, str) else f"{int(val)}s"
        if p.get("min-idle-session") is not None:
            out["min_idle_session"] = int(p["min-idle-session"])
        return out

    if ptype == "tuic":
        out = {
            "type": "tuic",
            "tag": tag,
            "server": p["server"],
            "server_port": int(p["port"]),
            "uuid": p["uuid"],
            "tls": {
                "enabled": True,
                "server_name": p.get("sni") or p.get("servername") or p["server"],
            },
        }
        if p.get("password"):
            out["password"] = p["password"]
        if p.get("congestion-controller"):
            out["congestion_control"] = p["congestion-controller"]
        if p.get("udp-relay-mode"):
            out["udp_relay_mode"] = p["udp-relay-mode"]
        if p.get("reduce-rtt") is not None:
            out["zero_rtt_handshake"] = bool(p["reduce-rtt"])
        if p.get("heartbeat-interval") is not None:
            hb = p["heartbeat-interval"]
            out["heartbeat"] = hb if isinstance(hb, str) else f"{int(hb)}ms"
        if p.get("skip-cert-verify"):
            out["tls"]["insecure"] = True
        if p.get("alpn"):
            out["tls"]["alpn"] = list(p["alpn"])
        if p.get("disable-sni"):
            out["tls"]["disable_sni"] = True
        return out

    raise ValueError(f"Unsupported proxy type '{ptype}' for proxy '{tag}'")


INFO_NODE_KEYWORDS = ("流量", "到期", "过期", "重置", "官网", "套餐", "剩余", "Traffic", "Expire")

BUILTIN_RULE_SETS: dict[str, tuple[str, str]] = {
    "private_domain": (
        "https://gh-proxy.com/https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo/geosite/private.srs",
        "binary",
    ),
    "cn_domain": (
        "https://gh-proxy.com/https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo/geosite/cn.srs",
        "binary",
    ),
    "cn_ip": (
        "https://gh-proxy.com/https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo/geoip/cn.srs",
        "binary",
    ),
}

FAKEIP_CONFLICT_CIDRS = {"198.18.0.0/15", "198.18.0.0/16"}


def is_info_node(name: str) -> bool:
    return any(k in name for k in INFO_NODE_KEYWORDS)


def detect_singbox_version() -> tuple[int, int] | None:
    """Return local sing-box (major, minor) version, or None if unavailable."""
    try:
        out = subprocess.check_output(["sing-box", "version"], text=True, stderr=subprocess.DEVNULL, timeout=3)
    except Exception:
        return None
    m = re.search(r"sing-box version\s+(\d+)\.(\d+)", out)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def resolve_desktop_tun_stack(override: str | None = None) -> str | None:
    """sing-box 1.15.0 deprecated TUN `stack` (removed in 1.17.0) in favor of
    sing-tun's native TCP/IP stack. Only emit `stack: gvisor` on <1.15 desktop
    hosts to work around the Linux 7.1+ mixed/system stack regression."""
    if override is not None:
        return None if override == "none" else override
    ver = detect_singbox_version()
    if ver is not None and ver < (1, 15):
        return "gvisor"
    return None


def load_allowlist_domains(path: Path | None) -> list[str]:
    """Extract domain_suffix entries from an allowlist drop-in (e.g. 01-direct-allow.json)."""
    if path is None or not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    domains: list[str] = []
    for section in ("dns", "route"):
        for r in (data.get(section) or {}).get("rules") or []:
            if not isinstance(r, dict):
                continue
            if r.get("action") == "reject":
                continue
            ds = r.get("domain_suffix") or []
            if isinstance(ds, str):
                ds = [ds]
            for d in ds:
                if d not in domains:
                    domains.append(d)
    return domains


def convert_clash_to_singbox(
    data: dict[str, Any],
    enable_tun: bool = True,
    mixed_port: int | None = None,
    api_listen: str = "127.0.0.1:9090",
    download_detour: str = "DIRECT",
    mobile: bool = False,
    macos: bool = False,
    allowlist_domains: list[str] | None = None,
    dns_direct_domains: list[str] | None = None,
    tun_stack: str | None = None,
) -> dict[str, Any]:
    proxies = data.get("proxies") or []
    proxy_groups = data.get("proxy-groups") or []
    rule_providers = data.get("rule-providers") or {}
    rules = data.get("rules") or []

    # Fallback for bare node-only Clash subscriptions without proxy-groups
    if not proxy_groups and proxies:
        all_proxy_names = [p["name"] for p in proxies]
        proxy_groups = [
            {"name": "Proxies", "type": "select", "proxies": ["Auto", *all_proxy_names, "DIRECT"]},
            {"name": "Auto", "type": "url-test", "proxies": all_proxy_names, "interval": 300},
        ]

    # Detect main selector tag for remote DNS detour & global mode
    main_selector = "🚀 选择节点"
    group_names_all = [g["name"] for g in proxy_groups]
    if main_selector not in group_names_all and group_names_all:
        main_selector = group_names_all[0]
    if not group_names_all:
        main_selector = "DIRECT"

    # Identify reject-first ad-block groups (sing-box 1.13+ removed `block` outbound in favor of rule action `reject`)
    reject_groups: set[str] = set()
    for g in proxy_groups:
        g_proxies = g.get("proxies", [])
        if g_proxies and g_proxies[0] == "REJECT":
            reject_groups.add(g["name"])

    # Build outbounds: groups first (matching Clash UI order), then proxies, then DIRECT
    outbounds: list[dict[str, Any]] = []
    proxy_names = {p["name"] for p in proxies}

    for g in proxy_groups:
        name = g["name"]
        if name in reject_groups:
            continue
        gtype = g.get("type", "select")
        members = [m for m in g.get("proxies", []) if m != "REJECT" and m not in reject_groups]
        if not members:
            members = ["DIRECT"]

        # Move subscription-info dummy nodes (e.g. "当前流量：...", "到期时间：...")
        # to the end of selectors and exclude them from urltest/fallback so the
        # default selected node is always a real proxy.
        real_members = [m for m in members if not (m in proxy_names and is_info_node(m))]
        info_members = [m for m in members if m in proxy_names and is_info_node(m)]

        if gtype in ("url-test", "fallback"):
            active_members = real_members or members
            interval_sec = int(g.get("interval", 300))
            outbounds.append(
                {
                    "type": "urltest",
                    "tag": name,
                    "outbounds": active_members,
                    "url": g.get("url", "http://www.gstatic.com/generate_204"),
                    "interval": f"{interval_sec}s",
                    "tolerance": 5000 if gtype == "fallback" else 50,
                }
            )
        else:
            outbounds.append(
                {
                    "type": "selector",
                    "tag": name,
                    "outbounds": real_members + info_members,
                }
            )

    for p in proxies:
        outbounds.append(convert_proxy(p))

    outbounds.append({"type": "direct", "tag": "DIRECT"})

    # Convert rule-providers to sing-box rule_set
    rule_sets: list[dict[str, Any]] = []
    rule_set_tags: set[str] = set()
    ad_rule_sets: list[str] = []

    def ensure_rule_set(tag: str) -> None:
        if tag in rule_set_tags or tag not in BUILTIN_RULE_SETS:
            return
        url, fmt = BUILTIN_RULE_SETS[tag]
        rule_sets.append(
            {
                "tag": tag,
                "type": "remote",
                "format": fmt,
                "url": url,
                "update_interval": "86400s",
            }
        )
        rule_set_tags.add(tag)

    for rp_name, rp_cfg in rule_providers.items():
        url, fmt = convert_rule_provider_url(rp_name, rp_cfg)
        interval_sec = int(rp_cfg.get("interval", 86400))
        rule_sets.append(
            {
                "tag": rp_name,
                "type": "remote",
                "format": fmt,
                "url": url,
                "update_interval": f"{interval_sec}s",
            }
        )
        rule_set_tags.add(rp_name)

    # Convert rules
    route_rules: list[dict[str, Any]] = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"clash_mode": "direct", "outbound": "DIRECT"},
        {"clash_mode": "global", "outbound": main_selector},
        {"ip_is_private": True, "outbound": "DIRECT"},
    ]
    if allowlist_domains:
        route_rules.append({"domain_suffix": list(allowlist_domains), "outbound": "DIRECT"})

    final_outbound = main_selector
    # Group consecutive same-(match_key, target/reject) rules to keep config compact
    pending_key: str | None = None
    pending_target: str | None = None
    pending_is_reject = False
    pending_vals: list[str] = []

    def flush_pending() -> None:
        nonlocal pending_key, pending_target, pending_is_reject, pending_vals
        if not pending_vals or not pending_key:
            return
        if pending_is_reject:
            route_rules.append({pending_key: pending_vals, "action": "reject"})
        else:
            route_rules.append({pending_key: pending_vals, "outbound": pending_target})
        pending_key = None
        pending_target = None
        pending_is_reject = False
        pending_vals = []

    def add_grouped_rule(key: str, val: str, target: str) -> None:
        nonlocal pending_key, pending_target, pending_is_reject, pending_vals
        is_reject = target == "REJECT" or target in reject_groups
        if key == "rule_set" and is_reject:
            ad_rule_sets.append(val)
        if (
            pending_vals
            and pending_key == key
            and pending_is_reject == is_reject
            and pending_target == target
        ):
            if val not in pending_vals:
                pending_vals.append(val)
        else:
            flush_pending()
            pending_key = key
            pending_target = target
            pending_is_reject = is_reject
            pending_vals = [val]

    skipped_rules: Counter[str] = Counter()

    for r in rules:
        if not isinstance(r, str):
            continue
        parts = [x.strip() for x in r.split(",")]
        rtype = parts[0].upper()

        if rtype == "MATCH" and len(parts) >= 2:
            flush_pending()
            final_outbound = parts[1]
            continue

        if rtype == "RULE-SET" and len(parts) >= 3:
            add_grouped_rule("rule_set", parts[1], parts[2])
            continue

        if rtype == "GEOIP" and len(parts) >= 3:
            geo, target = parts[1].upper(), parts[2]
            if geo == "CN":
                ensure_rule_set("cn_ip")
                add_grouped_rule("rule_set", "cn_ip", target)
            elif geo in ("LAN", "PRIVATE"):
                flush_pending()
                route_rules.append({"ip_is_private": True, "outbound": target})
            else:
                skipped_rules[f"GEOIP,{geo}"] += 1
            continue

        if rtype == "GEOSITE" and len(parts) >= 3:
            site, target = parts[1].lower(), parts[2]
            if site == "cn":
                ensure_rule_set("cn_domain")
                add_grouped_rule("rule_set", "cn_domain", target)
            elif site == "private":
                ensure_rule_set("private_domain")
                add_grouped_rule("rule_set", "private_domain", target)
            else:
                skipped_rules[f"GEOSITE,{site}"] += 1
            continue

        if rtype == "DOMAIN" and len(parts) >= 3:
            add_grouped_rule("domain", parts[1], parts[2])
        elif rtype == "DOMAIN-SUFFIX" and len(parts) >= 3:
            add_grouped_rule("domain_suffix", parts[1], parts[2])
        elif rtype == "DOMAIN-KEYWORD" and len(parts) >= 3:
            add_grouped_rule("domain_keyword", parts[1], parts[2])
        elif rtype in ("IP-CIDR", "IP-CIDR6") and len(parts) >= 3:
            cidr, target = parts[1], parts[2]
            # Avoid hijacking fake-IP traffic (198.18.0.0/16) into DIRECT
            if enable_tun and cidr in FAKEIP_CONFLICT_CIDRS:
                continue
            add_grouped_rule("ip_cidr", cidr, target)
        else:
            skipped_rules[rtype or "(empty)"] += 1

    flush_pending()

    if skipped_rules:
        summary = ", ".join(f"{k}x{v}" for k, v in skipped_rules.most_common())
        print(f"WARNING: skipped unsupported Clash rules: {summary}", file=sys.stderr)

    # Always ensure private_domain and cn_domain rule_sets exist so domestic
    # domains resolve directly via 223.5.5.5 (with AAAA rejected) instead of
    # falling into fake-IP, even for inline-rule subscriptions without rule-providers.
    ensure_rule_set("private_domain")
    ensure_rule_set("cn_domain")

    listen_port = mixed_port if mixed_port is not None else int(data.get("mixed-port", 7890))
    tun_cfg = data.get("tun") or {}
    return build_hardened_config(
        outbounds=outbounds,
        route_rules=route_rules,
        rule_sets=rule_sets,
        final_outbound=final_outbound,
        main_selector=main_selector,
        ad_rule_sets=ad_rule_sets,
        enable_tun=enable_tun,
        listen_port=listen_port,
        auto_route=bool(tun_cfg.get("auto-route", True)),
        strict_route=bool(tun_cfg.get("strict-route", False)),
        api_listen=api_listen,
        api_secret=str(data.get("secret", "")),
        download_detour=download_detour,
        mobile=mobile,
        macos=macos,
        allowlist_domains=allowlist_domains,
        dns_direct_domains=dns_direct_domains,
        tun_stack=tun_stack,
    )


def build_hardened_config(
    *,
    outbounds: list[dict[str, Any]],
    route_rules: list[dict[str, Any]],
    rule_sets: list[dict[str, Any]],
    final_outbound: str,
    main_selector: str,
    ad_rule_sets: list[str],
    enable_tun: bool = True,
    listen_port: int = 7890,
    auto_route: bool = True,
    strict_route: bool = False,
    api_listen: str = "127.0.0.1:9090",
    api_secret: str = "",
    download_detour: str = "DIRECT",
    mobile: bool = False,
    macos: bool = False,
    allowlist_domains: list[str] | None = None,
    dns_direct_domains: list[str] | None = None,
    tun_stack: str | None = None,
) -> dict[str, Any]:
    inbounds: list[dict[str, Any]] = []
    if mobile:
        # SFA (Android) / SFI (iOS/iPadOS): single TUN inbound without deprecated
        # `stack` (1.15+ native sing-tun stack) and without `strict_route: true`
        # (which can cause `dial en0: i/o timeout` on iOS/iPadOS NetworkExtension).
        inbounds.append(
            {
                "type": "tun",
                "tag": "tun-in",
                "address": ["172.19.0.1/30", "fdfe:dcba:9876::1/126"],
                "auto_route": True,
            }
        )
    elif macos:
        # SFM (macOS): mixed-in + NetworkExtension TUN with platform.http_proxy,
        # no deprecated `stack`, no unsupported `strict_route`.
        # IMPORTANT: Do NOT set `route_exclude_address` on macOS SFM! Apple's
        # NEIPv4Settings.excludedRoutes pins excluded CIDRs directly to the physical
        # gateway (en0/en1), hijacking `100.64.0.0/10` away from Tailscale's utun.
        # Without excludedRoutes, macOS Longest Prefix Match lets Tailscale's /10
        # route win naturally over SFM's /1 default routes.
        inbounds.append(
            {
                "type": "mixed",
                "tag": "mixed-in",
                "listen": "127.0.0.1",
                "listen_port": listen_port,
            }
        )
        inbounds.append(
            {
                "type": "tun",
                "tag": "tun-in",
                "address": ["198.19.0.1/30", "fdfe:dcba:9876::1/126"],
                "auto_route": True,
                "platform": {
                    "http_proxy": {
                        "enabled": True,
                        "server": "127.0.0.1",
                        "server_port": listen_port,
                    }
                },
            }
        )
    else:
        inbounds.append(
            {
                "type": "mixed",
                "tag": "mixed-in",
                "listen": "127.0.0.1",
                "listen_port": listen_port,
            }
        )
        if enable_tun:
            tun_inbound: dict[str, Any] = {
                "type": "tun",
                "tag": "tun-in",
                "address": ["198.19.0.1/30", "fdfe:dcba:9876::1/126"],
                "route_exclude_address": ["100.64.0.0/10", "fd7a:115c:a1e0::/48", "172.16.0.0/12"],
                "auto_route": auto_route,
                "strict_route": strict_route,
            }
            if tun_stack:
                tun_inbound["stack"] = tun_stack
            inbounds.append(tun_inbound)

    # DNS (sing-box 1.12+ / 1.14+ / 1.15+ typed server format)
    # On mobile (SFA/SFI) and macOS (SFM), use `type: "local"` for dns_local so
    # default_domain_resolver and private/LAN domains use native VpnService / DHCP.
    is_apple_or_mobile = mobile or macos
    dns_local_server: dict[str, Any] = (
        {"tag": "dns_local", "type": "local"}
        if is_apple_or_mobile
        else {"tag": "dns_local", "type": "udp", "server": "223.5.5.5"}
    )
    dns_servers: list[dict[str, Any]] = [
        dns_local_server,
        {
            "tag": "dns_direct",
            "type": "https",
            "server": "223.5.5.5",
            "path": "/dns-query",
        },
        {
            "tag": "dns_remote",
            "type": "https",
            "server": "1.1.1.1",
            "path": "/dns-query",
            "detour": main_selector,
        },
    ]

    dns_rules: list[dict[str, Any]] = [
        {"clash_mode": "direct", "server": "dns_direct"},
    ]
    extra_direct_dns: list[str] = []
    for d in (dns_direct_domains or []) + (allowlist_domains or []):
        if d not in extra_direct_dns:
            extra_direct_dns.append(d)
    if extra_direct_dns:
        dns_rules.append({"domain_suffix": extra_direct_dns, "server": "dns_direct"})
    if ad_rule_sets:
        dns_rules.append({"rule_set": ad_rule_sets, "action": "reject"})
    dns_rules.append({"clash_mode": "global", "server": "dns_remote"})

    direct_dns_sets = ["private_domain", "cn_domain"]
    if is_apple_or_mobile:
        # Mobile/macOS: resolve private/LAN domains via device DHCP/local resolver,
        # and domestic domains via 223.5.5.5 DoH (keeping IPv6 AAAA intact).
        dns_rules.append({"rule_set": ["private_domain"], "server": "dns_local"})
        dns_rules.append({"rule_set": ["cn_domain"], "server": "dns_direct"})
    else:
        # Linux desktop host has no global IPv6; reject domestic AAAA so clients fall back to IPv4.
        dns_rules.append(
            {"query_type": ["AAAA"], "rule_set": direct_dns_sets, "action": "reject"}
        )
        dns_rules.append({"rule_set": direct_dns_sets, "server": "dns_direct"})

    use_fakeip = is_apple_or_mobile or enable_tun
    if use_fakeip:
        dns_servers.append(
            {
                "tag": "dns_fakeip",
                "type": "fakeip",
                "inet4_range": "198.18.0.0/16",
                "inet6_range": "2001:2::/48",
            }
        )
        dns_rules.append(
            {
                "query_type": ["A", "AAAA"],
                "server": "dns_fakeip",
                "rewrite_ttl": 1,
            }
        )

    # sing-box 1.14 rejects `detour` pointing at the built-in DIRECT outbound
    # ("detour to an empty direct outbound makes no sense"), so omit the detour
    # entirely when downloading directly.
    rule_set_detour = None if download_detour in (None, "", "DIRECT") else download_detour

    experimental: dict[str, Any] = {
        "cache_file": {
            "enabled": True,
            "store_fakeip": use_fakeip,
        },
        # Keep minimal clash_api for `clash_mode` (rule/global/direct) switching
        # without opening a legacy Clash HTTP controller or downloading Zashboard.
        "clash_api": {
            "default_mode": "rule",
        },
    }

    config: dict[str, Any] = {
        "log": {
            "level": "info",
            "timestamp": True,
        },
        "dns": {
            "servers": dns_servers,
            "rules": dns_rules,
            "final": "dns_remote",
        },
        "http_clients": [
            {
                "tag": "rule-set-direct",
                **({"detour": rule_set_detour} if rule_set_detour else {}),
            }
        ],
        "inbounds": inbounds,
        "outbounds": outbounds,
        "route": {
            "rules": route_rules,
            "rule_set": rule_sets,
            "final": final_outbound,
            "auto_detect_interface": True,
            "default_http_client": "rule-set-direct",
            # On mobile/macOS (SFA/SFI/SFM), use encrypted IP-based AliDNS DoH
            # (`dns_direct`) to resolve proxy server domains so router/ISP DNS
            # pollution or NetworkExtension `local` resolver empty results cannot
            # break node handshakes; keep `dns_local` (type=local) for private_domain.
            "default_domain_resolver": "dns_direct" if is_apple_or_mobile else "dns_local",
        },
        "experimental": experimental,
    }

    if not is_apple_or_mobile:
        # Desktop Linux: use sing-box 1.14+ native `services` API + official
        # SagerNet/sing-box-dashboard at http://<listen>:<port>/dashboard/
        api_host, _, api_port_str = api_listen.rpartition(":")
        api_host = api_host.strip("[]") or "127.0.0.1"
        api_port = int(api_port_str) if api_port_str.isdigit() else 9090
        api_service: dict[str, Any] = {
            "type": "api",
            "tag": "api-service",
            "listen": api_host,
            "listen_port": api_port,
            "dashboard": {
                "enabled": True,
                "download_url": "https://gh-proxy.com/https://github.com/SagerNet/sing-box-dashboard/archive/refs/heads/gh-pages.zip",
                "http_client": "rule-set-direct",
            },
        }
        if api_secret:
            api_service["secret"] = api_secret
        config["services"] = [api_service]

    return config


def detect_input_format(data: Any) -> str:
    if not isinstance(data, dict):
        raise ValueError("Unrecognized config format: top-level document must be a mapping/object")
    if isinstance(data.get("outbounds"), list) and "proxies" not in data and "proxy-groups" not in data:
        return "singbox"
    if any(k in data for k in ("proxies", "proxy-groups", "rules", "rule-providers")):
        return "clash"
    raise ValueError("Unrecognized config format: expected Clash YAML or sing-box JSON")


def normalize_singbox_config(
    data: dict[str, Any],
    enable_tun: bool = True,
    mixed_port: int | None = None,
    api_listen: str = "127.0.0.1:9090",
    download_detour: str = "DIRECT",
    mobile: bool = False,
    macos: bool = False,
    allowlist_domains: list[str] | None = None,
    dns_direct_domains: list[str] | None = None,
    tun_stack: str | None = None,
) -> dict[str, Any]:
    """Harden a native sing-box JSON subscription for this host (sing-box 1.14+, TUN/gVisor, IPv4-only CN DNS)."""
    raw_outbounds = list(data.get("outbounds") or [])
    block_tags: set[str] = set()
    dns_tags: set[str] = set()
    direct_tag: str | None = None

    for o in raw_outbounds:
        otype = o.get("type")
        tag = o.get("tag", "")
        if otype == "block":
            block_tags.add(tag)
        elif otype == "dns":
            dns_tags.add(tag)
        elif otype == "direct" and direct_tag is None:
            direct_tag = tag

    if direct_tag is None:
        direct_tag = "DIRECT"

    removed_tags = block_tags | dns_tags
    proxy_node_tags = {
        o.get("tag", "")
        for o in raw_outbounds
        if o.get("type") not in ("selector", "urltest", "direct", "block", "dns")
    }

    outbounds: list[dict[str, Any]] = []
    has_uppercase_direct = False
    selector_tags: list[str] = []

    for o in raw_outbounds:
        otype = o.get("type")
        tag = o.get("tag", "")
        if otype in ("block", "dns"):
            continue
        o_copy = dict(o)
        if otype == "direct" and tag == "DIRECT":
            has_uppercase_direct = True
        elif otype in ("selector", "urltest"):
            members = [m for m in (o_copy.get("outbounds") or []) if m not in removed_tags]
            if not members:
                members = [direct_tag]
            real_members = [m for m in members if not (m in proxy_node_tags and is_info_node(m))]
            info_members = [m for m in members if m in proxy_node_tags and is_info_node(m)]
            if otype == "urltest":
                o_copy["outbounds"] = real_members or members
            else:
                o_copy["outbounds"] = real_members + info_members
                selector_tags.append(tag)
            if o_copy.get("default") in removed_tags:
                o_copy.pop("default", None)
        outbounds.append(o_copy)

    # Always ensure uppercase `DIRECT` outbound exists so drop-ins like
    # 01-direct-allow.json never fail when upstream JSON uses lowercase `direct`.
    if not has_uppercase_direct:
        outbounds.append({"type": "direct", "tag": "DIRECT"})

    # If upstream sing-box JSON has proxy nodes but no selector group, synthesize
    # a default `Proxies` selector so SFA/SFI always shows a working Groups tab.
    if not selector_tags and proxy_node_tags:
        ordered_nodes = [
            o["tag"] for o in outbounds if o.get("tag") in proxy_node_tags and not is_info_node(o["tag"])
        ] + [
            o["tag"] for o in outbounds if o.get("tag") in proxy_node_tags and is_info_node(o["tag"])
        ]
        outbounds.insert(
            0,
            {
                "type": "selector",
                "tag": "Proxies",
                "outbounds": [*ordered_nodes, direct_tag],
            },
        )
        selector_tags.append("Proxies")

    main_selector = "🚀 选择节点"
    if main_selector not in selector_tags:
        main_selector = selector_tags[0] if selector_tags else (outbounds[0]["tag"] if outbounds else direct_tag)

    raw_route = data.get("route") or {}
    rule_sets: list[dict[str, Any]] = []
    rule_set_tags: set[str] = set()
    for rs in raw_route.get("rule_set") or []:
        rs_copy = dict(rs)
        # sing-box 1.14 deprecates rule_set.download_detour in favor of default_http_client
        rs_copy.pop("download_detour", None)
        rule_sets.append(rs_copy)
        if rs_copy.get("tag"):
            rule_set_tags.add(rs_copy["tag"])

    for tag in ("private_domain", "cn_domain"):
        if tag not in rule_set_tags:
            url, fmt = BUILTIN_RULE_SETS[tag]
            rule_sets.append(
                {
                    "tag": tag,
                    "type": "remote",
                    "format": fmt,
                    "url": url,
                    "update_interval": "86400s",
                }
            )
            rule_set_tags.add(tag)

    route_rules: list[dict[str, Any]] = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"clash_mode": "direct", "outbound": direct_tag},
        {"clash_mode": "global", "outbound": main_selector},
        {"ip_is_private": True, "outbound": direct_tag},
    ]
    if allowlist_domains:
        route_rules.append({"domain_suffix": list(allowlist_domains), "outbound": direct_tag})

    ad_rule_sets: list[str] = []
    for r in raw_route.get("rules") or []:
        if not isinstance(r, dict):
            continue
        r_copy = dict(r)
        # Drop rules superseded by our canonical prefix
        if r_copy.get("action") in ("sniff", "hijack-dns"):
            continue
        if r_copy.get("outbound") in dns_tags:
            continue
        if r_copy.get("clash_mode") in ("direct", "global"):
            continue
        if r_copy == {"ip_is_private": True, "outbound": direct_tag}:
            continue
        # Migrate legacy block outbound -> reject action
        if r_copy.get("outbound") in block_tags:
            r_copy.pop("outbound", None)
            r_copy["action"] = "reject"
        # Drop stale inbound tag references since we normalize inbounds
        r_copy.pop("inbound", None)
        # Avoid fake-IP CIDR conflict in TUN mode
        if enable_tun and "ip_cidr" in r_copy:
            cidrs = r_copy["ip_cidr"]
            if isinstance(cidrs, str):
                cidrs = [cidrs]
            filtered = [c for c in cidrs if c not in FAKEIP_CONFLICT_CIDRS]
            if not filtered:
                continue
            r_copy["ip_cidr"] = filtered
        if r_copy.get("action") == "reject" and r_copy.get("rule_set"):
            rs_val = r_copy["rule_set"]
            for s in ([rs_val] if isinstance(rs_val, str) else rs_val):
                if s not in ad_rule_sets:
                    ad_rule_sets.append(s)
        route_rules.append(r_copy)

    final_outbound = raw_route.get("final") or main_selector
    if final_outbound in removed_tags:
        final_outbound = main_selector

    listen_port = mixed_port if mixed_port is not None else 7890
    api_secret = str(((data.get("experimental") or {}).get("clash_api") or {}).get("secret", ""))

    return build_hardened_config(
        outbounds=outbounds,
        route_rules=route_rules,
        rule_sets=rule_sets,
        final_outbound=final_outbound,
        main_selector=main_selector,
        ad_rule_sets=ad_rule_sets,
        enable_tun=enable_tun,
        listen_port=listen_port,
        api_listen=api_listen,
        api_secret=api_secret,
        download_detour=download_detour,
        mobile=mobile,
        macos=macos,
        allowlist_domains=allowlist_domains,
        dns_direct_domains=dns_direct_domains,
        tun_stack=tun_stack,
    )


def convert_source_to_singbox(
    data: dict[str, Any],
    enable_tun: bool = True,
    mixed_port: int | None = None,
    api_listen: str = "127.0.0.1:9090",
    download_detour: str = "DIRECT",
    mobile: bool = False,
    macos: bool = False,
    allowlist_domains: list[str] | None = None,
    dns_direct_domains: list[str] | None = None,
    tun_stack: str | None = None,
) -> tuple[str, dict[str, Any]]:
    fmt = detect_input_format(data)
    if fmt == "singbox":
        return fmt, normalize_singbox_config(
            data,
            enable_tun=enable_tun,
            mixed_port=mixed_port,
            api_listen=api_listen,
            download_detour=download_detour,
            mobile=mobile,
            macos=macos,
            allowlist_domains=allowlist_domains,
            dns_direct_domains=dns_direct_domains,
            tun_stack=tun_stack,
        )
    return fmt, convert_clash_to_singbox(
        data,
        enable_tun=enable_tun,
        mixed_port=mixed_port,
        api_listen=api_listen,
        download_detour=download_detour,
        mobile=mobile,
        macos=macos,
        allowlist_domains=allowlist_domains,
        dns_direct_domains=dns_direct_domains,
        tun_stack=tun_stack,
    )


def load_source(source: str) -> dict[str, Any]:
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "clash-verge/v2.0.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
    else:
        raw = Path(source).read_text(encoding="utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return yaml.safe_load(raw)


load_yaml_source = load_source


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Auto-detect Clash YAML or sing-box JSON and output hardened sing-box 1.14+ config"
    )
    parser.add_argument("source", help="Path or URL to Clash YAML or sing-box JSON subscription")
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output sing-box JSON path (default: config.json, mobile-profiles/sing-box-mobile.json, or macos-profiles/sing-box-macos.json)",
    )
    parser.add_argument("--mobile", action="store_true", help="Generate single-file profile for SFA (Android) / SFI (iOS)")
    parser.add_argument("--macos", action="store_true", help="Generate single-file profile for SFM (macOS)")
    parser.add_argument("--no-tun", action="store_true", help="Disable TUN inbound (mixed proxy only)")
    parser.add_argument(
        "--tun-stack",
        choices=("none", "gvisor", "system", "mixed"),
        default=None,
        help="Override desktop TUN stack (default: auto — omitted on sing-box >=1.15, gvisor on <1.15)",
    )
    parser.add_argument("--port", type=int, default=None, help="Override mixed inbound port (default: from input or 7890)")
    parser.add_argument("--api", default="127.0.0.1:9090", help="Native sing-box API & official dashboard listen address (default: 127.0.0.1:9090)")
    args = parser.parse_args()

    if args.mobile and args.macos:
        parser.error("--mobile and --macos are mutually exclusive")

    script_dir = Path(__file__).resolve().parent
    allowlist_domains = (
        load_allowlist_domains(script_dir / "01-direct-allow.json")
        if (args.mobile or args.macos)
        else None
    )
    dns_direct_domains = (
        load_allowlist_domains(script_dir / "00-tailscale.json")
        if args.macos
        else None
    )
    desktop_tun_stack = (
        None if (args.mobile or args.macos) else resolve_desktop_tun_stack(args.tun_stack)
    )

    data = load_source(args.source)
    fmt, config = convert_source_to_singbox(
        data,
        enable_tun=not args.no_tun,
        mixed_port=args.port,
        api_listen=args.api,
        mobile=args.mobile,
        macos=args.macos,
        allowlist_domains=allowlist_domains,
        dns_direct_domains=dns_direct_domains,
        tun_stack=desktop_tun_stack,
    )

    if args.output is not None:
        out_path = Path(args.output)
    elif args.mobile:
        out_path = script_dir / "mobile-profiles" / "sing-box-mobile.json"
    elif args.macos:
        out_path = script_dir / "macos-profiles" / "sing-box-macos.json"
    else:
        out_path = Path("config.json")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    target_tag = "mobile SFA/SFI" if args.mobile else ("macOS SFM" if args.macos else "desktop")
    label = "sing-box JSON (hardened)" if fmt == "singbox" else "Clash YAML (converted)"
    print(f"[{label} -> {target_tag}] Wrote {out_path} ({len(config['outbounds'])} outbounds, {len(config['route']['rule_set'])} rule_sets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
