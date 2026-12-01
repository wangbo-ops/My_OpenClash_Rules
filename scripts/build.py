#!/usr/bin/env python3
"""Generate personal OpenClash INI and Stash override templates. Stdlib only."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "Aethersailor/Custom_OpenClash_Rules"
SOURCE_PATH = "cfg/Custom_Clash.ini"
GROUP = "custom_proxy_group="
RULE = "ruleset="
ANCHORS = ["ruleset=🎯 全球直连,[]GEOSITE,private",
           "ruleset=🎯 全球直连,[]GEOIP,private,no-resolve"]
PAYPAL_RULE_ANCHORS = ["ruleset=🌎 国外媒体,[]GEOSITE,category-entertainment",
                       "ruleset=🛒 国外电商,[]GEOSITE,category-ecommerce"]
PAYPAL_GROUP_ANCHORS = ["Ⓜ️ 微软服务", "🎮 游戏平台"]
BUILTINS = {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE"}
FORBIDDEN_STASH_KEYS = {"http", "mitm", "url-rewrite", "script-providers", "script", "tiles"}


class BuildError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise BuildError(message)


def token(value):
    require(isinstance(value, str) and bool(value.strip()), "Empty/non-string setting")
    require(not any(c in value for c in "`\r\n"), "Invalid separator in setting")
    return value


def group_index(lines):
    result = {}
    for i, line in enumerate(lines):
        if line.startswith(GROUP):
            fields = line[len(GROUP):].split("`")
            require(len(fields) >= 3, "Malformed proxy group")
            name = fields[0]
            require(name not in result, f"Duplicate group: {name}")
            result[name] = (i, fields)
    return result


def to_select(fields):
    kind = fields[1]
    if kind == "select":
        require(not any(x.startswith(("http://", "https://")) for x in fields[2:]),
                f"Unexpected URL in select group: {fields[0]}")
        return list(fields)
    require(kind == "url-test", f"Unexpected upstream group type: {fields[0]} / {kind}")
    require(len(fields) >= 5 and fields[-2].startswith(("http://", "https://")),
            f"Unrecognized health-check layout: {fields[0]}")
    require(re.fullmatch(r"\d+(?:,\d*){0,2}", fields[-1]) is not None,
            f"Unrecognized health-check interval: {fields[0]}")
    return [fields[0], "select", *fields[2:-2]]


def set_default_choice(fields, default_name):
    """Put default_name first among choices of a select group."""
    require(fields[1] == "select", f"Default choice requires select group: {fields[0]}")
    if len(fields) > 2 and fields[-1].startswith(("http://", "https://")):
        choices, suffix = fields[2:-1], [fields[-1]]
    else:
        choices, suffix = fields[2:], []
    require(not any(x.startswith(("http://", "https://")) for x in choices),
            f"Unexpected URL in select group choices: {fields[0]}")
    target = "[]" + default_name
    require(target in choices, f"Missing default choice {default_name} in {fields[0]}")
    return [fields[0], "select", target, *[x for x in choices if x != target], *suffix]


def insertion_anchor(items, anchors):
    for anchor in anchors:
        require(items.count(anchor) == 1, f"Missing/duplicate placement anchor: {anchor}")
    index = items.index(anchors[0])
    require(items[index:index + 2] == anchors,
            f"Upstream placement changed; review required: {anchors}")
    return index


def validate_references(lines):
    groups = group_index(lines)
    edges = {}
    for name, (_, fields) in groups.items():
        refs = [v[2:] for v in fields[2:] if v.startswith("[]")]
        for ref in refs:
            require(ref in groups or ref in BUILTINS, f"Missing group reference: {name} -> {ref}")
        edges[name] = [v for v in refs if v in groups]
    visiting, done = set(), set()

    def visit(name):
        require(name not in visiting, f"Circular group reference: {name}")
        if name in done:
            return
        visiting.add(name)
        for ref in edges[name]:
            visit(ref)
        visiting.remove(name)
        done.add(name)

    for name in groups:
        visit(name)
    for line in lines:
        if line.startswith(RULE):
            target = line[len(RULE):].split(",", 1)[0]
            require(target in groups or target in BUILTINS, f"Missing rule target: {target}")


def generate(source, settings):
    require(source.endswith("\n"), "Upstream must end with a newline")
    require("\r" not in source, "Unexpected upstream line endings")
    lines = source.splitlines()
    require(lines.count("[custom]") == 1, "Expected exactly one [custom] section")
    sections = [line for line in lines if line.startswith("[")]
    require(sections == ["[custom]"], "Unexpected upstream sections")
    for flag in ["enable_rule_generator=true", "overwrite_original_rules=true"]:
        require(lines.count(flag) == 1, f"Missing/changed upstream flag: {flag}")
    groups = group_index(lines)
    wanted = settings["select_groups"]
    require(isinstance(wanted, list) and wanted, "select_groups must be a nonempty list")
    for name in wanted:
        token(name)
    require(len(set(wanted)) == len(wanted), "Duplicate select_groups setting")
    paypal = settings["paypal"]
    pay_name = token(paypal["name"])
    require("," not in pay_name, "Comma in custom group name")
    require(pay_name not in groups, f"Upstream now defines personal group {pay_name}; review required")
    choices = paypal["choices"]
    require(isinstance(choices, list) and choices, "PayPal requires choices")
    for name in choices:
        token(name)
    require(len(set(choices)) == len(choices), "Duplicate PayPal choices")
    require(type(paypal["include_all_nodes"]) is bool, "include_all_nodes must be boolean")
    default_choices = settings.get("default_choices", {})
    require(isinstance(default_choices, dict), "default_choices must be an object")
    for group_name, choice_name in default_choices.items():
        token(group_name)
        token(choice_name)
        require(group_name not in wanted and group_name != "🎯 全球直连",
                f"Cannot configure default_choice for regional/direct group: {group_name}")
        require(group_name in groups or group_name == pay_name,
                f"Unknown group in default_choices: {group_name}")
    require(not any(re.search(r",\[\]GEOSITE,paypal(?:,|$)", line, re.I)
                    for line in lines if line.startswith(RULE)),
            "Upstream now contains a PayPal GeoSite rule; review required")
    for anchor in ANCHORS:
        require(lines.count(anchor) == 1, f"Missing/duplicate rule anchor: {anchor}")
    require([line for line in lines if line.startswith(RULE)][:2] == ANCHORS,
            "Upstream private rule prefix changed; review required")
    insertion_anchor([line for line in lines if line.startswith(RULE)], PAYPAL_RULE_ANCHORS)
    insertion_anchor(list(groups), PAYPAL_GROUP_ANCHORS)

    replacements = {}
    expected_groups = {}
    for name in wanted:
        require(name in groups, f"Upstream group missing or renamed: {name}")
        index, fields = groups[name]
        modified = to_select(fields)
        if modified != fields:
            expected_groups[name] = modified
            replacements[index] = GROUP + "`".join(modified)

    for name, default_name in default_choices.items():
        if name == pay_name:
            continue
        index, fields = groups[name]
        modified = set_default_choice(fields, default_name)
        if modified != fields:
            expected_groups[name] = modified
            replacements[index] = GROUP + "`".join(modified)

    pay_fields = [pay_name, "select", *["[]" + v for v in choices]]
    if paypal["include_all_nodes"]:
        pay_fields.append(".*")
    if pay_name in default_choices:
        pay_fields = set_default_choice(pay_fields, default_choices[pay_name])
    pay_line = GROUP + "`".join(pay_fields)
    rule_line = RULE + pay_name + ",[]GEOSITE,paypal"
    insertions = {
        lines.index(PAYPAL_RULE_ANCHORS[0]): rule_line,
        groups[PAYPAL_GROUP_ANCHORS[0]][0]: pay_line,
    }
    output, origins = [], []
    for i, line in enumerate(lines):
        output.append(replacements.get(i, line))
        origins.append(i)
        if i in insertions:
            output.append(insertions[i])
            origins.append(None)

    # Check that every unowned source line survives in its original order.
    require([i for i in origins if i is not None] == list(range(len(lines))),
            "Unexpected upstream line removal/reordering")
    for result, origin in zip(output, origins):
        if origin is not None and origin not in replacements:
            require(result == lines[origin], "Unexpected change outside personal settings")
    final_groups = group_index(output)
    for name, fields in expected_groups.items():
        require(final_groups[name][1] == fields, f"Group customization failed: {name}")
    for name, default_name in default_choices.items():
        require(final_groups[name][1][2] == "[]" + default_name,
                f"Default choice verification failed: {name}")
    require(output.count(pay_line) == output.count(rule_line) == 1,
            "Personal group/rule count mismatch")
    for items, anchors, inserted in [
        ([line for line in output if line.startswith(RULE)], PAYPAL_RULE_ANCHORS, rule_line),
        (list(final_groups), PAYPAL_GROUP_ANCHORS, pay_name),
    ]:
        index = items.index(anchors[0])
        require(items[index:index + 3] == [anchors[0], inserted, anchors[1]],
                f"Personal placement mismatch: {inserted}")
    validate_references(output)
    header = ("; Generated personal derivative; edit custom/settings.json, not this file.\n"
              "; Upstream: https://github.com/" + UPSTREAM + "\n"
              "; Changes: PayPal rule/group, regional select groups, default group choices.\n"
              "; Template license: CC BY-SA 4.0; see LICENCE and NOTICE.md.\n")
    return header + "\n".join(output) + "\n"


def yaml_scalar(value):
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def to_re2_filter(pattern):
    """Rewrite known PCRE lookbehinds to RE2-safe equivalents and reject unsupported constructs."""
    result = pattern.replace("(?<!尼|-)日", "(?:^|[^尼-])日")
    require(not re.search(r"\(\?(?:<!|<=|!|=)", result),
            f"Unsupported RE2 lookaround in Stash filter: {pattern}")
    require(not re.search(r"(?<!\\)\\[1-9]", result),
            f"Unsupported RE2 backreference in Stash filter: {pattern}")
    re.compile(result)
    return result


def validate_stash_settings(settings, home_ssids_override=None):
    stash = settings["stash"]
    require(isinstance(stash, dict), "stash must be an object")
    stash_name = token(stash["name"])
    stash_desc = token(stash["desc"])
    stash_icon = stash.get("icon")
    if stash_icon is not None:
        stash_icon = token(stash_icon)
        require(stash_icon.startswith(("http://", "https://")),
                f"Invalid stash.icon URL: {stash_icon}")
    home_ssids = stash["home_ssids"] if home_ssids_override is None else home_ssids_override
    require(isinstance(home_ssids, list) and bool(home_ssids),
            "stash.home_ssids must be a nonempty list")
    validated_ssids = []
    for ssid in home_ssids:
        token(ssid)
        require(ssid not in {"default", "cellular"}, f"Reserved SSID name: {ssid}")
        require("${args." not in ssid, "Parameter references are not allowed in SSID keys")
        validated_ssids.append(ssid)
    require(len(set(validated_ssids)) == len(validated_ssids), "Duplicate home_ssids setting")
    dns = stash["dns"]
    require(isinstance(dns, dict), "stash.dns must be an object")
    fake_ip_range = token(dns["fake_ip_range"])
    require(re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}/\d{1,2}", fake_ip_range) is not None,
            f"Invalid fake_ip_range: {fake_ip_range}")
    addr, prefix = fake_ip_range.split("/")
    require(all(0 <= int(octet) <= 255 for octet in addr.split(".")) and 0 <= int(prefix) <= 32,
            f"Out-of-range fake_ip_range: {fake_ip_range}")
    dns_lists = {}
    for key in ("default_nameserver", "nameserver", "fake_ip_filter"):
        values = dns[key]
        require(isinstance(values, list) and values, f"stash.dns.{key} must be a nonempty list")
        dns_lists[key] = [token(item) for item in values]
    apns = stash.get("apns")
    apns_cfg = None
    if apns is not None:
        require(isinstance(apns, dict), "stash.apns must be an object")
        apns_name = token(apns["name"])
        require(apns_name not in BUILTINS, f"Reserved APNs group name: {apns_name}")
        apns_proxies_raw = apns["proxies"]
        require(isinstance(apns_proxies_raw, list) and bool(apns_proxies_raw),
                "stash.apns.proxies must be a nonempty list")
        apns_proxies = [token(proxy_name) for proxy_name in apns_proxies_raw]
        require(len(set(apns_proxies)) == len(apns_proxies), "Duplicate stash.apns.proxies entry")
        require(apns_name not in apns_proxies,
                f"stash.apns.proxies cannot reference itself: {apns_name}")
        apns_url = token(apns["url"])
        require(apns_url.startswith(("http://", "https://")), f"Invalid stash.apns.url: {apns_url}")
        apns_interval = apns["interval"]
        require(isinstance(apns_interval, int) and not isinstance(apns_interval, bool)
                and apns_interval > 0, "stash.apns.interval must be a positive integer")
        apns_rules_raw = apns["rules"]
        require(isinstance(apns_rules_raw, list) and bool(apns_rules_raw),
                "stash.apns.rules must be a nonempty list")
        apns_rules = []
        for raw_spec in apns_rules_raw:
            spec = token(raw_spec)
            parts = spec.split(",")
            rule_kind = parts[0]
            if rule_kind in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"}:
                require(len(parts) == 2 and bool(parts[1].strip()),
                        f"Invalid APNs domain rule: {spec}")
            elif rule_kind in {"IP-CIDR", "IP-CIDR6"}:
                require(len(parts) in {2, 3} and bool(parts[1].strip()),
                        f"Invalid APNs IP rule: {spec}")
                if len(parts) == 3:
                    require(parts[2] == "no-resolve", f"Unsupported APNs rule option: {spec}")
            else:
                raise BuildError(f"Unsupported APNs rule type: {spec}")
            apns_rules.append(spec)
        require(len(set(apns_rules)) == len(apns_rules), "Duplicate stash.apns.rules entry")
        apns_cfg = {
            "name": apns_name,
            "proxies": apns_proxies,
            "url": apns_url,
            "interval": apns_interval,
            "rules": apns_rules,
        }
    return {
        "name": stash_name,
        "desc": stash_desc,
        "icon": stash_icon,
        "home_ssids": validated_ssids,
        "fake_ip_range": fake_ip_range,
        "apns": apns_cfg,
        **dns_lists,
    }


def generate_stash(ini_output, settings, home_ssids_override=None):
    """Generate a Stash 5.0+ .stoverride file from the validated INI template."""
    stash_cfg = validate_stash_settings(settings, home_ssids_override=home_ssids_override)
    select_groups = set(settings["select_groups"])
    default_choices = settings.get("default_choices", {})
    ini_lines = ini_output.splitlines()
    ini_groups = group_index(ini_lines)

    rules = []
    rule_targets = []
    rule_providers = {}
    saw_final = False
    fmt_map = {".mrs": "mrs", ".yaml": "yaml", ".yml": "yaml", ".list": "text", ".txt": "text"}

    for line in ini_lines:
        if not line.startswith(RULE):
            continue
        require(not saw_final, "Rules found after FINAL")
        body = line[len(RULE):]
        require("," in body, f"Malformed rule: {line}")
        target, spec = body.split(",", 1)
        require(target in ini_groups or target in BUILTINS, f"Missing rule target: {target}")
        rule_targets.append(target)
        if spec == "[]FINAL":
            rules.append(f"MATCH,{target}")
            saw_final = True
        elif spec.startswith("[]GEOSITE,"):
            value = spec[len("[]GEOSITE,"):]
            require(bool(value) and "," not in value, f"Unsupported GEOSITE rule: {line}")
            rules.append(f"GEOSITE,{value},{target}")
        elif spec.startswith("[]GEOIP,"):
            parts = spec[len("[]GEOIP,"):].split(",")
            require(len(parts) in {1, 2} and bool(parts[0]), f"Unsupported GEOIP rule: {line}")
            if len(parts) == 2:
                require(parts[1] == "no-resolve", f"Unsupported GEOIP option: {line}")
                rules.append(f"GEOIP,{parts[0]},{target},no-resolve")
            else:
                rules.append(f"GEOIP,{parts[0]},{target}")
        elif spec.startswith(("clash-domain:", "clash-classic:")):
            kind, rest = spec.split(":", 1)
            behavior = "domain" if kind == "clash-domain" else "classical"
            require("," in rest, f"Missing interval in ruleset: {line}")
            url, interval_str = rest.rsplit(",", 1)
            require(url.startswith(("http://", "https://")), f"Invalid ruleset URL: {url}")
            require(re.fullmatch(r"[1-9]\d*", interval_str) is not None,
                    f"Invalid ruleset interval: {interval_str}")
            parsed_path = Path(urllib.parse.urlparse(url).path)
            ext = parsed_path.suffix.lower()
            require(ext in fmt_map, f"Unsupported ruleset format: {url}")
            provider_name = parsed_path.stem
            require(re.fullmatch(r"[A-Za-z0-9_.-]+", provider_name) is not None,
                    f"Invalid provider name: {provider_name}")
            provider_spec = {
                "type": "http",
                "behavior": behavior,
                "format": fmt_map[ext],
                "url": url,
                "interval": int(interval_str),
            }
            if provider_name in rule_providers:
                require(rule_providers[provider_name] == provider_spec,
                        f"Conflicting rule-provider name: {provider_name}")
            else:
                rule_providers[provider_name] = provider_spec
            rules.append(f"RULE-SET,{provider_name},{target}")
        else:
            raise BuildError(f"Unsupported ruleset syntax for Stash: {line}")

    require(saw_final, "Missing FINAL rule for Stash")
    routing_targets = {t for t in rule_targets if t not in BUILTINS and t != "🎯 全球直连"}

    stash_groups = []
    stash_group_map = {}

    for name, (_, fields) in ini_groups.items():
        kind = fields[1]
        require(kind in {"select", "url-test", "fallback", "load-balance"},
                f"Unsupported group type for Stash: {name} / {kind}")
        group_url = None
        interval = None
        tolerance = None
        if kind == "select":
            if len(fields) > 2 and fields[-1].startswith(("http://", "https://")):
                items, group_url = fields[2:-1], fields[-1]
            else:
                items = fields[2:]
            require(not any(x.startswith(("http://", "https://")) for x in items),
                    f"Unexpected URL in select group choices: {name}")
        else:
            require(len(fields) >= 5 and fields[-2].startswith(("http://", "https://")),
                    f"Unrecognized health-check layout: {name}")
            require(re.fullmatch(r"\d+(?:,\d*){0,2}", fields[-1]) is not None,
                    f"Unrecognized health-check interval: {name}")
            items = fields[2:-2]
            group_url = fields[-2]
            iv_parts = fields[-1].split(",")
            interval = int(iv_parts[0])
            if len(iv_parts) == 3 and iv_parts[2]:
                tolerance = int(iv_parts[2])

        proxies = []
        include_all = False
        filter_regex = None
        for item in items:
            if item.startswith("[]"):
                proxies.append(item[2:])
            elif item == ".*":
                include_all = True
            else:
                require(filter_regex is None, f"Multiple filter regexes in group: {name}")
                include_all = True
                filter_regex = to_re2_filter(item)

        if proxies and filter_regex is None:
            include_all = False

        needs_ssid_policy = (
            (name in default_choices or name in routing_targets)
            and name not in select_groups
            and name != "🎯 全球直连"
        )
        ssid_policy = None
        if needs_ssid_policy:
            require(kind == "select", f"Group needing ssid-policy must be select: {name}")
            require(bool(proxies), f"Group needing ssid-policy has no proxies: {name}")
            outside_target = default_choices.get(name, proxies[0])
            require(outside_target in proxies or outside_target in BUILTINS,
                    f"Invalid outside target {outside_target} for {name}")
            if "DIRECT" not in proxies:
                proxies.append("DIRECT")
            ssid_policy = {ssid: "DIRECT" for ssid in stash_cfg["home_ssids"]}
            ssid_policy["default"] = outside_target
            ssid_policy["cellular"] = outside_target

        entry = {
            "name": name,
            "type": kind,
            "proxies": proxies,
            "include_all": include_all,
            "filter": filter_regex,
            "url": group_url,
            "interval": interval,
            "tolerance": tolerance,
            "ssid_policy": ssid_policy,
        }
        stash_groups.append(entry)
        stash_group_map[name] = entry

    apns_formatted_rules = []
    if stash_cfg["apns"] is not None:
        apns_cfg = stash_cfg["apns"]
        apns_name = apns_cfg["name"]
        require(apns_name not in stash_group_map, f"Duplicate Stash group: {apns_name}")
        for proxy_name in apns_cfg["proxies"]:
            require(proxy_name in stash_group_map or proxy_name in BUILTINS,
                    f"Stash APNs proxy not found: {proxy_name}")
        require("🍎 苹果服务" in stash_group_map, "Missing Stash anchor group: 🍎 苹果服务")
        apns_entry = {
            "name": apns_name,
            "type": "fallback",
            "proxies": list(apns_cfg["proxies"]),
            "include_all": False,
            "filter": None,
            "url": apns_cfg["url"],
            "interval": apns_cfg["interval"],
            "tolerance": None,
            "ssid_policy": None,
        }
        apple_group_idx = next(i for i, g in enumerate(stash_groups) if g["name"] == "🍎 苹果服务")
        stash_groups.insert(apple_group_idx, apns_entry)
        stash_group_map[apns_name] = apns_entry

        for spec in apns_cfg["rules"]:
            parts = spec.split(",")
            if len(parts) == 2:
                apns_formatted_rules.append(f"{parts[0]},{parts[1]},{apns_name}")
            else:
                apns_formatted_rules.append(f"{parts[0]},{parts[1]},{apns_name},{parts[2]}")

        anchor_rule = "GEOIP,private,🎯 全球直连,no-resolve"
        require(rules.count(anchor_rule) == 1, f"Missing/duplicate Stash rule anchor: {anchor_rule}")
        insert_idx = rules.index(anchor_rule) + 1
        rules[insert_idx:insert_idx] = apns_formatted_rules

    lines_out = [
        "# Generated personal Stash 5.0+ override; edit custom/settings.json, not this file.",
        "# Upstream: https://github.com/" + UPSTREAM,
        "# Usage: Place this override at the TOP of Stash's Override list, ABOVE all ad-block overrides.",
        "# Template license: CC BY-SA 4.0; see LICENCE and NOTICE.md.",
        "",
        f"name: {yaml_scalar(stash_cfg['name'])}",
        f"desc: {yaml_scalar(stash_cfg['desc'])}",
        *([f"icon: {yaml_scalar(stash_cfg['icon'])}"] if stash_cfg["icon"] is not None else []),
        "mode: rule",
        "dns: #!replace",
        "  enable: true",
        "  enhanced-mode: fake-ip",
        f"  fake-ip-range: {yaml_scalar(stash_cfg['fake_ip_range'])}",
        "  default-nameserver:",
        *[f"    - {yaml_scalar(x)}" for x in stash_cfg["default_nameserver"]],
        "  nameserver:",
        *[f"    - {yaml_scalar(x)}" for x in stash_cfg["nameserver"]],
        "  fake-ip-filter:",
        *[f"    - {yaml_scalar(x)}" for x in stash_cfg["fake_ip_filter"]],
        "proxy-groups: #!replace",
    ]

    for grp in stash_groups:
        lines_out.append(f"  - name: {yaml_scalar(grp['name'])}")
        lines_out.append(f"    type: {grp['type']}")
        if grp["proxies"]:
            lines_out.append("    proxies:")
            for proxy_name in grp["proxies"]:
                lines_out.append(f"      - {yaml_scalar(proxy_name)}")
        if grp["include_all"]:
            lines_out.append("    include-all: true")
        if grp["filter"] is not None:
            lines_out.append(f"    filter: {yaml_scalar(grp['filter'])}")
        if grp["url"] is not None:
            lines_out.append(f"    url: {yaml_scalar(grp['url'])}")
        if grp["interval"] is not None:
            lines_out.append(f"    interval: {grp['interval']}")
        if grp["tolerance"] is not None:
            lines_out.append(f"    tolerance: {grp['tolerance']}")
        if grp["ssid_policy"] is not None:
            lines_out.append("    ssid-policy:")
            for policy_key, policy_val in grp["ssid_policy"].items():
                lines_out.append(f"      {yaml_scalar(policy_key)}: {yaml_scalar(policy_val)}")

    lines_out.append("rule-providers: #!replace")
    for prov_name, prov in rule_providers.items():
        lines_out.append(f"  {prov_name}:")
        lines_out.append(f"    type: {prov['type']}")
        lines_out.append(f"    behavior: {prov['behavior']}")
        lines_out.append(f"    format: {prov['format']}")
        lines_out.append(f"    url: {yaml_scalar(prov['url'])}")
        lines_out.append(f"    interval: {prov['interval']}")

    lines_out.append("rules: #!replace")
    for rule_entry in rules:
        lines_out.append(f"  - {yaml_scalar(rule_entry)}")

    result = "\n".join(lines_out) + "\n"

    # Fail-Closed post-generation verification for Stash override invariants.
    require("${args." not in result, "Parameter references are not allowed in Stash override")
    top_keys = []
    for line in lines_out:
        match = re.match(r"^([A-Za-z0-9_-]+):", line)
        if match:
            top_keys.append(match.group(1))
    require(not (set(top_keys) & FORBIDDEN_STASH_KEYS),
            f"Forbidden ad-block override keys present: {set(top_keys) & FORBIDDEN_STASH_KEYS}")
    expected_top_keys = ["name", "desc"]
    if stash_cfg["icon"] is not None:
        expected_top_keys.append("icon")
    expected_top_keys.extend(["mode", "dns", "proxy-groups", "rule-providers", "rules"])
    require(top_keys == expected_top_keys, f"Unexpected Stash top-level keys: {top_keys}")

    for rule_entry in rules:
        parts = rule_entry.split(",")
        kind = parts[0]
        target = parts[1] if kind == "MATCH" else parts[2]
        require(target in stash_group_map or target in BUILTINS,
                f"Stash rule references missing group: {rule_entry}")
        if kind == "RULE-SET":
            require(parts[1] in rule_providers,
                    f"Stash RULE-SET references missing provider: {rule_entry}")

    for grp in stash_groups:
        require(not (grp["proxies"] and grp["include_all"]),
                f"Stash group must not combine proxies and include-all: {grp['name']}")
        if grp["ssid_policy"] is not None:
            for policy_target in grp["ssid_policy"].values():
                require(policy_target in grp["proxies"] or policy_target in BUILTINS,
                        f"Stash ssid-policy target not in group proxies: {grp['name']} -> {policy_target}")
                require(policy_target in stash_group_map or policy_target in BUILTINS,
                        f"Stash ssid-policy references unknown group: {grp['name']} -> {policy_target}")

    direct_grp = stash_group_map.get("🎯 全球直连")
    require(direct_grp is not None and direct_grp["proxies"] == ["DIRECT"],
            "Stash direct group must contain only DIRECT in proxies")
    require(direct_grp["url"] is not None and direct_grp["ssid_policy"] is None,
            "Stash direct group must preserve url and have no ssid-policy")
    for name in [*select_groups, "♻️ 自动选择", "🎯 全球直连"]:
        if name in stash_group_map:
            require(stash_group_map[name]["ssid_policy"] is None,
                    f"Group must not have ssid-policy: {name}")
    expected_home_policy = {ssid: "DIRECT" for ssid in stash_cfg["home_ssids"]}
    for name, expected_default in default_choices.items():
        require(stash_group_map[name]["ssid_policy"] == {
            **expected_home_policy,
            "default": expected_default,
            "cellular": expected_default,
        }, f"Stash ssid-policy mismatch for {name}")
    for name in routing_targets:
        policy = stash_group_map[name]["ssid_policy"]
        require(policy is not None and all(policy.get(s) == "DIRECT" for s in stash_cfg["home_ssids"]),
                f"Routing target missing home Wi-Fi DIRECT policy: {name}")

    if stash_cfg["apns"] is not None:
        apns_name = stash_cfg["apns"]["name"]
        apns_grp = stash_group_map.get(apns_name)
        require(apns_grp is not None and apns_grp["type"] == "fallback"
                and apns_grp["ssid_policy"] is None,
                f"Invalid Stash APNs group invariants: {apns_name}")
        anchor_idx = rules.index("GEOIP,private,🎯 全球直连,no-resolve")
        direct_idx = (rules.index("RULE-SET,Custom_Direct_Domain,🎯 全球直连")
                      if "RULE-SET,Custom_Direct_Domain,🎯 全球直连" in rules else len(rules))
        apple_rule_idx = (rules.index("GEOSITE,apple,🍎 苹果服务")
                          if "GEOSITE,apple,🍎 苹果服务" in rules else len(rules))
        for formatted_rule in apns_formatted_rules:
            r_idx = rules.index(formatted_rule)
            require(anchor_idx < r_idx < direct_idx and r_idx < apple_rule_idx,
                    f"APNs rule out of order: {formatted_rule}")

    return result


def parse_home_ssids(raw):
    ssids = [s.strip() for s in raw.split(",") if s.strip()]
    require(bool(ssids), "STASH_HOME_SSIDS must contain at least one SSID")
    return ssids


def publish_gist(content, gist_id, gist_token, filename="Custom_Stash.stoverride",
                 opener=urllib.request.urlopen):
    require(re.fullmatch(r"[0-9a-f]{20,64}", gist_id) is not None, "Invalid Gist ID format")
    require(isinstance(gist_token, str) and bool(gist_token.strip()), "Missing Gist token")
    url = "https://api.github.com/gists/" + gist_id

    def gist_request(method, body=None):
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + gist_token,
            "User-Agent": "My-OpenClash-Rules",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        for attempt in range(3):
            try:
                with opener(request, timeout=30) as response:
                    raw = response.read(2_000_001)
                    require(len(raw) <= 2_000_000, "Gist response exceeds expected size")
                    return json.loads(raw)
            except urllib.error.HTTPError as error:
                if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise BuildError(f"Gist API request failed (HTTP {error.code})") from None
            except (urllib.error.URLError, TimeoutError):
                if attempt == 2:
                    raise BuildError("Gist API request failed due to network error") from None
            time.sleep(2 ** attempt)

    data = gist_request("GET")
    existing = (data.get("files") or {}).get(filename)
    if isinstance(existing, dict) and not existing.get("truncated") and existing.get("content") == content:
        print("Secret Gist already up to date; no update needed.")
        return False
    payload = json.dumps({"files": {filename: {"content": content}}}, ensure_ascii=False).encode("utf-8")
    gist_request("PATCH", body=payload)
    print(f"Updated Secret Gist: {filename}")
    return True


def api_get(path):
    request = urllib.request.Request("https://api.github.com/repos/" + UPSTREAM + "/" + path,
                                     headers={"Accept": "application/vnd.github+json",
                                              "User-Agent": "My-OpenClash-Rules"})
    github_token = os.environ.get("GITHUB_TOKEN")
    if github_token:
        request.add_header("Authorization", "Bearer " + github_token)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read(2_000_001)
                require(len(raw) <= 2_000_000, "Upstream response exceeds expected size")
                return json.loads(raw)
        except urllib.error.HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def fetch_source():
    commit = api_get("commits/main")
    sha = commit["sha"]
    require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None, "Invalid upstream commit SHA")
    content = api_get("contents/" + SOURCE_PATH + "?ref=" + sha)
    require(content.get("encoding") == "base64", "Unexpected upstream content encoding")
    raw = base64.b64decode(content["content"])
    blob_sha = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    require(blob_sha == content["sha"], "Upstream blob integrity mismatch")
    return raw.decode("utf-8"), sha


def atomic_write(path, text):
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run(source, sha, settings_path, output_root):
    require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None, "Invalid upstream SHA")
    settings_text = settings_path.read_text(encoding="utf-8")
    settings = json.loads(settings_text)
    result = generate(source, settings)  # Nothing written before all checks pass.
    stash_result = generate_stash(result, settings)
    metadata = {
        "repository": UPSTREAM,
        "commit": sha,
        "source_path": SOURCE_PATH,
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "settings_sha256": hashlib.sha256(settings_text.encode()).hexdigest(),
        "output_sha256": hashlib.sha256(result.encode()).hexdigest(),
        "stash_output_sha256": hashlib.sha256(stash_result.encode()).hexdigest(),
    }
    atomic_write(output_root / "vendor/Custom_Clash.ini", source)
    atomic_write(output_root / "cfg/Custom_Clash.ini", result)
    atomic_write(output_root / "cfg/Custom_Stash.stoverride", stash_result)
    atomic_write(output_root / "upstream-version.json",
                 json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    print(f"Validated templates: {len(group_index(result.splitlines()))} groups; upstream {sha}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Offline upstream snapshot")
    parser.add_argument("--upstream-sha", help="Commit SHA matching --source")
    parser.add_argument("--settings", type=Path, default=ROOT / "custom/settings.json")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    parser.add_argument("--publish-gist", action="store_true",
                        help="Publish private Stash override to Secret Gist using env secrets")
    args = parser.parse_args()
    require(bool(args.source) == bool(args.upstream_sha),
            "--source and --upstream-sha must be used together")
    if args.publish_gist:
        ssids_raw = os.environ.get("STASH_HOME_SSIDS", "").strip()
        gist_id = os.environ.get("GIST_ID", "").strip()
        gist_token = os.environ.get("GIST_TOKEN", "").strip()
        if not any([ssids_raw, gist_id, gist_token]):
            print("Gist secrets not configured; skipping private Stash Gist publish.")
            return
        require(all([ssids_raw, gist_id, gist_token]),
                "Incomplete Gist configuration; set STASH_HOME_SSIDS, GIST_ID, and GIST_TOKEN together")
        if args.source:
            source = args.source.read_bytes().decode("utf-8")
        else:
            source, _ = fetch_source()
        settings = json.loads(args.settings.read_text(encoding="utf-8"))
        ini_result = generate(source, settings)
        stash_result = generate_stash(ini_result, settings,
                                      home_ssids_override=parse_home_ssids(ssids_raw))
        publish_gist(stash_result, gist_id, gist_token)
        return
    if args.source:
        source, sha = args.source.read_bytes().decode("utf-8"), args.upstream_sha
    else:
        source, sha = fetch_source()
    run(source, sha, args.settings, args.output_root)


if __name__ == "__main__":
    try:
        main()
    except (BuildError, KeyError, TypeError, ValueError, OSError) as error:
        print(f"Build failed; no publication: {error}", file=sys.stderr)
        sys.exit(1)
