import copy
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build", ROOT / "scripts/build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def parse_stash_groups(stash_text):
    """Parse proxy-groups from the deterministic Stash override output using stdlib only."""
    lines = stash_text.splitlines()
    start = lines.index("proxy-groups: #!replace") + 1
    groups = {}
    current = None
    section = None
    for line in lines[start:]:
        if line and not line.startswith(" "):
            break
        if line.startswith("  - name: "):
            name = json.loads(line[len("  - name: "):])
            current = {"name": name, "proxies": []}
            groups[name] = current
            section = None
        elif line.startswith("    type: "):
            current["type"] = line[len("    type: "):]
            section = None
        elif line == "    proxies:":
            section = "proxies"
        elif line == "    ssid-policy:":
            current["ssid-policy"] = {}
            section = "ssid-policy"
        elif line.startswith("    include-all: "):
            current["include-all"] = line.endswith("true")
            section = None
        elif line.startswith("    filter: "):
            current["filter"] = json.loads(line[len("    filter: "):])
            section = None
        elif line.startswith("    url: "):
            current["url"] = json.loads(line[len("    url: "):])
            section = None
        elif line.startswith("    interval: "):
            current["interval"] = int(line[len("    interval: "):])
            section = None
        elif line.startswith("    tolerance: "):
            current["tolerance"] = int(line[len("    tolerance: "):])
            section = None
        elif section == "proxies" and line.startswith("      - "):
            current["proxies"].append(json.loads(line[len("      - "):]))
        elif section == "ssid-policy" and line.startswith("      "):
            k, v = line.strip().split(": ", 1)
            current["ssid-policy"][json.loads(k)] = json.loads(v)
    return groups


def parse_stash_rules(stash_text):
    lines = stash_text.splitlines()
    start = lines.index("rules: #!replace") + 1
    rules = []
    for line in lines[start:]:
        if line and not line.startswith(" "):
            break
        if line.startswith("  - "):
            rules.append(json.loads(line[len("  - "):]))
    return rules


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / "tests/fixtures/standard.ini").read_text(encoding="utf-8")
        self.settings = json.loads((ROOT / "custom/settings.json").read_text(encoding="utf-8"))

    def output(self, source=None, settings=None):
        return build.generate(self.source if source is None else source,
                              self.settings if settings is None else settings)

    def stash_output(self, source=None, settings=None):
        cfg = self.settings if settings is None else settings
        ini = self.output(source=source, settings=cfg)
        return build.generate_stash(ini, cfg)

    def test_personal_policy_and_rule_priority(self):
        output = self.output()
        groups = build.group_index(output.splitlines())
        for name in self.settings["select_groups"]:
            self.assertEqual(groups[name][1][1], "select")
            self.assertFalse(any(x.startswith("https://") for x in groups[name][1]))
        for name, default_name in self.settings["default_choices"].items():
            with self.subTest(group=name):
                self.assertEqual(groups[name][1][2], "[]" + default_name)
        pay = groups[self.settings["paypal"]["name"]][1]
        self.assertEqual(pay[2], "[]🇺🇸 美国节点")
        self.assertEqual(pay[-1], ".*")
        self.assertNotIn("🏠 家宽节点", groups)
        rules = [x for x in output.splitlines() if x.startswith("ruleset=")]
        index = rules.index("ruleset=💳 PayPal,[]GEOSITE,paypal")
        self.assertEqual(rules[index - 1:index + 2], [
            "ruleset=🌎 国外媒体,[]GEOSITE,category-entertainment",
            "ruleset=💳 PayPal,[]GEOSITE,paypal",
            "ruleset=🛒 国外电商,[]GEOSITE,category-ecommerce",
        ])
        names = list(groups)
        index = names.index("💳 PayPal")
        self.assertEqual(names[index - 1:index + 2], ["Ⓜ️ 微软服务", "💳 PayPal", "🎮 游戏平台"])

    def placement_pairs(self):
        lines = self.source.splitlines()
        return [
            ["ruleset=🌎 国外媒体,[]GEOSITE,category-entertainment",
             "ruleset=🛒 国外电商,[]GEOSITE,category-ecommerce"],
            [next(x for x in lines if x.startswith(build.GROUP + name + "`"))
             for name in ["Ⓜ️ 微软服务", "🎮 游戏平台"]],
        ]

    def test_missing_placement_anchors_stop_build(self):
        for pair in self.placement_pairs():
            for line in pair:
                with self.subTest(anchor=line), self.assertRaises(build.BuildError):
                    self.output(self.source.replace(line + "\n", ""))

    def test_reversed_placement_anchors_stop_build(self):
        for before, after in self.placement_pairs():
            with self.subTest(anchor=before), self.assertRaises(build.BuildError):
                self.output(self.source.replace(before + "\n" + after, after + "\n" + before))

    def test_new_entry_between_placement_anchors_requires_review(self):
        for before, after in self.placement_pairs():
            addition = ("ruleset=🎯 全球直连,[]GEOSITE,example" if before.startswith(build.RULE)
                        else "custom_proxy_group=新分组`select`[]DIRECT")
            with self.subTest(anchor=before), self.assertRaises(build.BuildError):
                self.output(self.source.replace(before + "\n" + after,
                                                before + "\n" + addition + "\n" + after))

    def test_comments_between_placement_anchors_survive(self):
        for before, after in self.placement_pairs():
            with self.subTest(anchor=before):
                output = self.output(self.source.replace(before + "\n" + after,
                                                         before + "\n; placement comment\n\n" + after))
                following = after.split("`")[0] if after.startswith(build.GROUP) else after
                self.assertIn("; placement comment\n\n" + following, output)

    def test_upstream_regex_improvements_survive(self):
        changed = self.source.replace("波特兰|", "新增美国城市|波特兰|", 1)
        fields = build.group_index(self.output(changed).splitlines())["🇺🇸 美国节点"][1]
        self.assertEqual(fields[1], "select")
        self.assertIn("新增美国城市|波特兰|", fields[2])

    def test_upstream_new_rule_and_group_survive(self):
        addition = "ruleset=新服务,[]GEOSITE,example\ncustom_proxy_group=新服务`select`[]🚀 手动选择\n"
        source = self.source.replace(";设置节点分组标志位", addition + ";设置节点分组标志位")
        output = self.output(source)
        self.assertIn(addition.splitlines()[0], output.splitlines())
        self.assertIn(addition.splitlines()[1], output.splitlines())
        self.assertLess(output.index(addition.splitlines()[0]), output.index(addition.splitlines()[1]))

    def test_unmodified_groups_and_rules_are_unchanged(self):
        before = build.group_index(self.source.splitlines())
        after = build.group_index(self.output().splitlines())
        selected = set(self.settings["select_groups"])
        defaults = self.settings["default_choices"]
        for name, (_, fields) in before.items():
            with self.subTest(group=name):
                if name in selected:
                    self.assertEqual(after[name][1], [name, "select", *fields[2:-2]])
                elif name in defaults:
                    target = "[]" + defaults[name]
                    self.assertEqual(after[name][1][2], target)
                    self.assertEqual(after[name][1][:2], fields[:2])
                    self.assertEqual(set(after[name][1][2:]), set(fields[2:]))
                    self.assertEqual(len(after[name][1]), len(fields))
                else:
                    self.assertEqual(after[name][1], fields)
        expected_rules = [x for x in self.source.splitlines() if x.startswith(build.RULE)]
        actual_rules = [x for x in self.output().splitlines() if x.startswith(build.RULE)
                        and x != "ruleset=💳 PayPal,[]GEOSITE,paypal"]
        self.assertEqual(actual_rules, expected_rules)

    def test_invalid_default_choice_stops_build(self):
        settings = copy.deepcopy(self.settings)
        settings["default_choices"]["不存在的组"] = "🇺🇸 美国节点"
        with self.assertRaises(build.BuildError):
            self.output(settings=settings)

        settings = copy.deepcopy(self.settings)
        settings["default_choices"]["🔀 非标端口"] = "🇺🇸 美国节点"
        with self.assertRaises(build.BuildError):
            self.output(settings=settings)

        settings = copy.deepcopy(self.settings)
        settings["default_choices"]["🇺🇸 美国节点"] = "DIRECT"
        with self.assertRaises(build.BuildError):
            self.output(settings=settings)

    def test_invalid_health_check_layout_stops_build(self):
        line = next(x for x in self.source.splitlines() if x.startswith("custom_proxy_group=🇺🇸 美国节点`"))
        for malformed in [line.rsplit("`", 1)[0], line.replace("300,,50", "invalid"),
                          line.replace("`url-test`", "`unknown`")]:
            with self.subTest(line=malformed), self.assertRaises(build.BuildError):
                self.output(self.source.replace(line, malformed))

    def test_new_country_group_is_unchanged(self):
        addition = "custom_proxy_group=🇩🇪 德国节点`url-test`德国`https://example.com/test`300\n"
        output = self.output(self.source + addition)
        self.assertIn(addition.strip(), output.splitlines())

    def test_missing_or_renamed_group_stops_build(self):
        with self.assertRaises(build.BuildError):
            self.output(self.source.replace("🇺🇸 美国节点", "🇺🇸 美国地区"))

    def test_duplicate_group_stops_build(self):
        with self.assertRaises(build.BuildError):
            self.output(self.source + "custom_proxy_group=🇺🇸 美国节点`select`.*\n")

    def test_new_upstream_personal_group_requires_review(self):
        with self.assertRaises(build.BuildError):
            self.output(self.source + "custom_proxy_group=💳 PayPal`select`.*\n")

    def test_new_upstream_paypal_rule_requires_review(self):
        with self.assertRaises(build.BuildError):
            self.output(self.source + "ruleset=🎯 全球直连,[]GEOSITE,paypal\n")

    def test_missing_choice_stops_build(self):
        settings = copy.deepcopy(self.settings)
        settings["paypal"]["choices"].append("不存在的组")
        with self.assertRaises(build.BuildError):
            self.output(settings=settings)

    def test_changed_upstream_priority_stops_build(self):
        with self.assertRaises(build.BuildError):
            self.output(self.source.replace(build.ANCHORS[0],
                                            "ruleset=🎯 全球直连,[]GEOSITE,cn\n" + build.ANCHORS[0]))

    def test_cycle_stops_build(self):
        settings = copy.deepcopy(self.settings)
        settings["paypal"]["choices"].append(settings["paypal"]["name"])
        with self.assertRaises(build.BuildError):
            self.output(settings=settings)

    def test_unknown_group_type_stops_build(self):
        source = self.source.replace("custom_proxy_group=🇺🇸 美国节点`url-test`",
                                     "custom_proxy_group=🇺🇸 美国节点`smart`")
        with self.assertRaises(build.BuildError):
            self.output(source)

    def test_already_select_upstream_is_supported(self):
        line = next(x for x in self.source.splitlines()
                    if x.startswith("custom_proxy_group=🇺🇸 美国节点`"))
        fields = line[len(build.GROUP):].split("`")
        replacement = build.GROUP + "`".join([fields[0], "select", *fields[2:-2]])
        self.assertIn(replacement, self.output(self.source.replace(line, replacement)))

    def test_stash_override_structure_and_ssid_policy(self):
        stash_text = self.stash_output()
        self.assertNotIn("arguments-version", stash_text)
        self.assertNotIn("${args.", stash_text)
        for required_line in [
            f'icon: "{self.settings["stash"]["icon"]}"',
            "mode: rule",
            "dns: #!replace",
            '  fake-ip-range: "198.19.0.1/16"',
            '    - "system"',
            "proxy-groups: #!replace",
            "rule-providers: #!replace",
            "rules: #!replace",
        ]:
            self.assertIn(required_line, stash_text.splitlines())

        groups = parse_stash_groups(stash_text)
        self.assertEqual(len(groups), 37)
        for name, default_name in self.settings["default_choices"].items():
            with self.subTest(group=name):
                grp = groups[name]
                self.assertIn("DIRECT", grp["proxies"])
                self.assertEqual(grp["ssid-policy"], {
                    "Home_WiFi": "DIRECT",
                    "default": default_name,
                    "cellular": default_name,
                })
        for name in [*self.settings["select_groups"], "♻️ 自动选择", "🎯 全球直连"]:
            with self.subTest(excluded=name):
                self.assertNotIn("ssid-policy", groups[name])

        rules = parse_stash_rules(stash_text)
        self.assertEqual(rules[0], "GEOSITE,private,🎯 全球直连")
        self.assertEqual(rules[-1], "MATCH,🐟 漏网之鱼")
        self.assertIn("GEOSITE,paypal,💳 PayPal", rules)
        self.assertIn("GEOIP,telegram,💬 即时通讯,no-resolve", rules)
        self.assertIn("RULE-SET,Custom_Direct_Domain,🎯 全球直连", rules)
        self.assertIn("RULE-SET,Custom_Port_Direct,🔀 非标端口", rules)

    def test_stash_groups_never_combine_proxies_and_include_all(self):
        groups = parse_stash_groups(self.stash_output())
        for name, grp in groups.items():
            with self.subTest(group=name):
                self.assertFalse(bool(grp["proxies"]) and grp.get("include-all", False))
        for name in self.settings["default_choices"]:
            with self.subTest(routing_group=name):
                self.assertFalse(groups[name].get("include-all", False))
                self.assertIn("DIRECT", groups[name]["proxies"])
        self.assertEqual(groups["🚀 手动选择"]["proxies"], [
            "🇺🇸 美国节点", "♻️ 自动选择", "🇭🇰 香港节点", "🇯🇵 日本节点",
            "🇸🇬 新加坡节点", "🇼🇸 台湾节点", "🇰🇷 韩国节点", "DIRECT",
        ])
        for name in [*self.settings["select_groups"], "♻️ 自动选择"]:
            with self.subTest(node_pool=name):
                self.assertTrue(groups[name].get("include-all", False))
                self.assertEqual(groups[name]["proxies"], [])

    def test_stash_direct_group_preserves_health_check_url(self):
        fixture_groups = parse_stash_groups(self.stash_output())
        direct = fixture_groups["🎯 全球直连"]
        self.assertEqual(direct["proxies"], ["DIRECT"])
        self.assertEqual(direct["url"], "http://wifi.vivo.com.cn/generate_204")
        self.assertNotIn("ssid-policy", direct)

        vendor_source = (ROOT / "vendor/Custom_Clash.ini").read_text(encoding="utf-8")
        vendor_groups = parse_stash_groups(self.stash_output(source=vendor_source))
        self.assertEqual(vendor_groups["🎯 全球直连"]["proxies"], ["DIRECT"])
        self.assertEqual(vendor_groups["🎯 全球直连"]["url"], "https://www.gstatic.com/generate_204")

    def test_stash_japan_regex_re2_compatible(self):
        groups = parse_stash_groups(self.stash_output())
        jp_filter = groups["🇯🇵 日本节点"]["filter"]
        self.assertNotIn("(?<!", jp_filter)
        self.assertIn("(?:^|[^尼-])日", jp_filter)
        pattern = re.compile(jp_filter)
        for should_match in ["日本 01", "中日 01", "日 01", "JP 01"]:
            self.assertIsNotNone(pattern.search(should_match), should_match)
        for should_not_match in ["尼日利亚 01", "IPLC-日 01"]:
            self.assertIsNone(pattern.search(should_not_match), should_not_match)

        bad_source = self.source.replace("(?<!尼|-)日", "(?<!排除)日")
        with self.assertRaises(build.BuildError):
            self.stash_output(source=bad_source)

    def test_stash_override_has_no_adblock_conflicting_keys(self):
        stash_text = self.stash_output()
        top_keys = {
            line.split(":", 1)[0]
            for line in stash_text.splitlines()
            if line and not line.startswith(("#", " ")) and ":" in line
        }
        self.assertTrue(top_keys.isdisjoint(build.FORBIDDEN_STASH_KEYS))

    def test_stash_upstream_new_rule_and_group_survive(self):
        new_rule = "ruleset=新服务,[]GEOSITE,example\n"
        new_group = "custom_proxy_group=新服务`select`[]🚀 手动选择\n"
        source = (self.source
                  .replace("ruleset=🚀 手动选择,[]GEOSITE,gfw\n",
                           new_rule + "ruleset=🚀 手动选择,[]GEOSITE,gfw\n")
                  .replace(";设置节点分组标志位", ";设置节点分组标志位\n" + new_group.rstrip()))
        stash_text = self.stash_output(source=source)
        groups = parse_stash_groups(stash_text)
        self.assertEqual(groups["新服务"]["proxies"], ["🚀 手动选择", "DIRECT"])
        self.assertEqual(groups["新服务"]["ssid-policy"], {
            "Home_WiFi": "DIRECT",
            "default": "🚀 手动选择",
            "cellular": "🚀 手动选择",
        })
        self.assertIn("GEOSITE,example,新服务", parse_stash_rules(stash_text))

    def test_stash_home_ssids_override_and_validation(self):
        ini = self.output()
        stash_text = build.generate_stash(ini, self.settings,
                                          home_ssids_override=["Home_2G", "Home_5G"])
        groups = parse_stash_groups(stash_text)
        self.assertEqual(groups["🚀 手动选择"]["ssid-policy"], {
            "Home_2G": "DIRECT",
            "Home_5G": "DIRECT",
            "default": "🇺🇸 美国节点",
            "cellular": "🇺🇸 美国节点",
        })
        self.assertEqual(build.parse_home_ssids("WiFi_A, WiFi_B "), ["WiFi_A", "WiFi_B"])
        with self.assertRaises(build.BuildError):
            build.parse_home_ssids("  , ")
        for bad_ssids in [["default"], ["cellular"], ["WiFi", "WiFi"], ["${args.home_ssid}"]]:
            with self.subTest(bad_ssids=bad_ssids), self.assertRaises(build.BuildError):
                build.generate_stash(ini, self.settings, home_ssids_override=bad_ssids)

    def test_stash_apns_fallback_group_and_rules(self):
        ini = self.output()
        self.assertNotIn("📲 苹果推送", ini)
        self.assertNotIn("push.apple.com", ini)

        stash_text = build.generate_stash(ini, self.settings,
                                          home_ssids_override=["Home_2G", "Home_5G"])
        groups = parse_stash_groups(stash_text)
        self.assertIn("📲 苹果推送", groups)
        apns = groups["📲 苹果推送"]
        self.assertEqual(apns["type"], "fallback")
        self.assertEqual(apns["proxies"], [
            "🇺🇸 美国节点", "🇸🇬 新加坡节点", "🇯🇵 日本节点",
            "🇼🇸 台湾节点", "🇭🇰 香港节点", "🇰🇷 韩国节点", "DIRECT",
        ])
        self.assertEqual(apns["url"], "http://captive.apple.com/hotspot-detect.html")
        self.assertEqual(apns["interval"], 180)
        self.assertFalse(apns.get("include-all", False))
        self.assertNotIn("ssid-policy", apns)

        rules = parse_stash_rules(stash_text)
        expected_apns_rules = [
            "DOMAIN-SUFFIX,push.apple.com,📲 苹果推送",
            "IP-CIDR,17.249.0.0/16,📲 苹果推送,no-resolve",
            "IP-CIDR,17.252.0.0/16,📲 苹果推送,no-resolve",
            "IP-CIDR,17.57.144.0/22,📲 苹果推送,no-resolve",
            "IP-CIDR,17.188.128.0/18,📲 苹果推送,no-resolve",
            "IP-CIDR,17.188.20.0/23,📲 苹果推送,no-resolve",
            "IP-CIDR6,2620:149:a44::/48,📲 苹果推送,no-resolve",
            "IP-CIDR6,2403:300:a42::/48,📲 苹果推送,no-resolve",
            "IP-CIDR6,2403:300:a51::/48,📲 苹果推送,no-resolve",
            "IP-CIDR6,2a01:b740:a42::/48,📲 苹果推送,no-resolve",
        ]
        geoip_private_idx = rules.index("GEOIP,private,🎯 全球直连,no-resolve")
        self.assertEqual(rules[geoip_private_idx + 1:geoip_private_idx + 11], expected_apns_rules)
        direct_idx = rules.index("RULE-SET,Custom_Direct_Domain,🎯 全球直连")
        apple_idx = rules.index("GEOSITE,apple,🍎 苹果服务")
        self.assertLess(geoip_private_idx + 10, direct_idx)
        self.assertLess(geoip_private_idx + 10, apple_idx)

        without_apns = copy.deepcopy(self.settings)
        del without_apns["stash"]["apns"]
        self.assertEqual(len(parse_stash_groups(self.stash_output(settings=without_apns))), 36)

        bad_cases = [
            lambda s: s["stash"]["apns"]["proxies"].append("不存在的组"),
            lambda s: s["stash"]["apns"].update({"name": "🍎 苹果服务"}),
            lambda s: s["stash"]["apns"].update({"url": "ftp://example.com"}),
            lambda s: s["stash"]["apns"].update({"interval": 0}),
            lambda s: s["stash"]["apns"].update({"interval": True}),
            lambda s: s["stash"]["apns"]["rules"].append("MATCH,invalid"),
        ]
        for mutate in bad_cases:
            bad_settings = copy.deepcopy(self.settings)
            mutate(bad_settings)
            with self.assertRaises(build.BuildError):
                self.stash_output(settings=bad_settings)

    def test_stash_icon_optional_and_validated(self):
        settings = copy.deepcopy(self.settings)
        del settings["stash"]["icon"]
        stash_text = self.stash_output(settings=settings)
        self.assertFalse(any(line.startswith("icon:") for line in stash_text.splitlines()))

        settings["stash"]["icon"] = "not-a-url"
        with self.assertRaises(build.BuildError):
            self.stash_output(settings=settings)

    def test_publish_gist_skips_unchanged_and_updates_changed(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = json.dumps(payload).encode("utf-8")

            def read(self, limit=-1):
                return self.payload[:limit] if limit >= 0 else self.payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        calls = []

        def make_opener(existing_content):
            def fake_opener(request, timeout=30):
                calls.append((request.get_method(), request.full_url,
                              request.data.decode("utf-8") if request.data else None))
                if request.get_method() == "GET":
                    return FakeResponse({
                        "files": {
                            "Custom_Stash.stoverride": {
                                "truncated": False,
                                "content": existing_content,
                            }
                        }
                    })
                return FakeResponse({"id": "a" * 32})

            return fake_opener

        gist_id = "a" * 32
        self.assertFalse(build.publish_gist("new-content", gist_id, "tok",
                                            opener=make_opener("new-content")))
        self.assertEqual([c[0] for c in calls], ["GET"])

        calls.clear()
        self.assertTrue(build.publish_gist("new-content", gist_id, "tok",
                                           opener=make_opener("old-content")))
        self.assertEqual([c[0] for c in calls], ["GET", "PATCH"])
        self.assertEqual(json.loads(calls[1][2]),
                         {"files": {"Custom_Stash.stoverride": {"content": "new-content"}}})

    def test_vendor_snapshot_builds_cleanly(self):
        vendor_source = (ROOT / "vendor/Custom_Clash.ini").read_text(encoding="utf-8")
        ini = build.generate(vendor_source, self.settings)
        stash = build.generate_stash(ini, self.settings)
        self.assertEqual(len(build.group_index(ini.splitlines())), 36)
        self.assertEqual(len(parse_stash_groups(stash)), 37)

    def test_failure_preserves_previous_published_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build.run(self.source, "a" * 40, ROOT / "custom/settings.json", root)
            before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertIn("cfg/Custom_Stash.stoverride", before)
            metadata = json.loads(before["upstream-version.json"])
            self.assertIn("stash_output_sha256", metadata)
            with self.assertRaises(build.BuildError):
                build.run(self.source.replace("🇺🇸 美国节点", "新美国组"), "b" * 40,
                          ROOT / "custom/settings.json", root)
            after = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)

    def test_repeat_build_has_no_churn(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build.run(self.source, "a" * 40, ROOT / "custom/settings.json", root)
            before = {str(p): p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}
            build.run(self.source, "a" * 40, ROOT / "custom/settings.json", root)
            after = {str(p): p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
