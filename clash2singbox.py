#!/usr/bin/env python3
"""Convert a Clash / Mihomo YAML subscription config to a sing-box 1.12+ / 1.14+ JSON config."""

import argparse
from collections import Counter
import json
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


def convert_clash_to_singbox(
    data: dict[str, Any],
    enable_tun: bool = True,
    mixed_port: int | None = None,
    api_listen: str = "127.0.0.1:9090",
    download_detour: str = "DIRECT",
) -> dict[str, Any]:
    proxies = data.get("proxies", [])
    proxy_groups = data.get("proxy-groups", [])
    rule_providers = data.get("rule-providers") or {}
    rules = data.get("rules", [])

    # Detect main selector tag for remote DNS detour & global mode
    main_selector = "🚀 选择节点"
    group_names_all = [g["name"] for g in proxy_groups]
    if main_selector not in group_names_all and group_names_all:
        main_selector = group_names_all[0]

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

    # Inbounds
    listen_port = mixed_port if mixed_port is not None else int(data.get("mixed-port", 7890))
    inbounds: list[dict[str, Any]] = [
        {
            "type": "mixed",
            "tag": "mixed-in",
            "listen": "127.0.0.1",
            "listen_port": listen_port,
        }
    ]
    if enable_tun:
        tun_cfg = data.get("tun") or {}
        inbounds.append(
            {
                "type": "tun",
                "tag": "tun-in",
                "address": ["198.19.0.1/30", "fdfe:dcba:9876::1/126"],
                "route_exclude_address": ["100.64.0.0/10", "fd7a:115c:a1e0::/48", "172.16.0.0/12"],
                "auto_route": bool(tun_cfg.get("auto-route", True)),
                "strict_route": bool(tun_cfg.get("strict-route", False)),
                "stack": "gvisor",
            }
        )

    # DNS (sing-box 1.12+ / 1.14+ typed server format)
    dns_servers: list[dict[str, Any]] = [
        {
            "tag": "dns_local",
            "type": "udp",
            "server": "223.5.5.5",
        },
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

    dns_rules: list[dict[str, Any]] = []
    dns_rules.append({"clash_mode": "direct", "server": "dns_direct"})
    if ad_rule_sets:
        dns_rules.append({"rule_set": ad_rule_sets, "action": "reject"})
    dns_rules.append({"clash_mode": "global", "server": "dns_remote"})

    # Always ensure private_domain and cn_domain rule_sets exist so domestic
    # domains resolve directly via 223.5.5.5 (with AAAA rejected) instead of
    # falling into fake-IP, even for inline-rule subscriptions without rule-providers.
    ensure_rule_set("private_domain")
    ensure_rule_set("cn_domain")
    direct_dns_sets = ["private_domain", "cn_domain"]
    dns_rules.append(
        {"query_type": ["AAAA"], "rule_set": direct_dns_sets, "action": "reject"}
    )
    dns_rules.append({"rule_set": direct_dns_sets, "server": "dns_direct"})

    if enable_tun:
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
            "default_domain_resolver": "dns_local",
        },
        "experimental": {
            "clash_api": {
                "external_controller": api_listen,
                "external_ui": "ui",
                "external_ui_download_url": "https://gh-proxy.com/https://github.com/Zephyruso/zashboard/releases/latest/download/dist.zip",
                **(
                    {"external_ui_download_detour": rule_set_detour}
                    if rule_set_detour
                    else {}
                ),
                "secret": data.get("secret", ""),
                "default_mode": "rule",
            },
            "cache_file": {
                "enabled": True,
                "store_fakeip": enable_tun,
            },
        },
    }

    return config


def load_yaml_source(source: str) -> dict[str, Any]:
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(source, headers={"User-Agent": "clash-verge/v2.0.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
        return yaml.safe_load(raw)
    with open(source, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert Clash YAML to sing-box 1.14+ JSON config")
    parser.add_argument("source", help="Path to Clash YAML file or subscription URL")
    parser.add_argument("-o", "--output", default="config.json", help="Output sing-box JSON path")
    parser.add_argument("--no-tun", action="store_true", help="Disable TUN inbound (mixed proxy only)")
    parser.add_argument("--port", type=int, default=None, help="Override mixed inbound port (default: from YAML or 7890)")
    parser.add_argument("--api", default="127.0.0.1:9090", help="Clash API listen address (default: 127.0.0.1:9090)")
    args = parser.parse_args()

    data = load_yaml_source(args.source)
    config = convert_clash_to_singbox(
        data,
        enable_tun=not args.no_tun,
        mixed_port=args.port,
        api_listen=args.api,
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} ({len(config['outbounds'])} outbounds, {len(config['route']['rule_set'])} rule_sets)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
