# My OpenClash Rules

个人自用的 OpenClash 订阅转换模板与 Stash 5.0+ 远程覆写模板，仅按自己的需求维护，不提供对外使用支持。仓库保持公开是为了方便订阅转换服务与客户端直接读取。

## 模板地址

- **OpenClash 订阅转换模板**：

```text
https://raw.githubusercontent.com/wangbo-ops/My_OpenClash_Rules/main/cfg/Custom_Clash.ini
```

- **Stash 5.0+ 远程覆写模板**：

```text
https://raw.githubusercontent.com/wangbo-ops/My_OpenClash_Rules/main/cfg/Custom_Stash.stoverride
```

## iPhone Stash 5.0+ 使用说明

1. 在 Stash 中导入机场提供的**原生 Clash / Stash 订阅配置**（仅用于提供节点列表）。
2. 在「覆写」中添加上方的 `Custom_Stash.stoverride`，并把它**拖到覆写列表最顶部（第 1 位）**。
3. 各类去广告覆写脚本（MitM / HTTP Rewrite / Script / Reject 规则）全部放在它的**下方**，可正常叠加生效。
4. 在 `My OpenClash Rules (Stash)` 覆写参数表单中填写你家的 Wi-Fi 名称（仅保存在本地设备，每天远程自动更新时不会丢失）：
   - **连接家庭 Wi-Fi**：所有分流策略组自动切为 `DIRECT`（交给家里软路由 OpenClash 处理，不触发双层代理），去广告覆写依然正常生效，DNS 错开为 `198.19.0.1/16` + `system`。
   - **离开家庭 Wi-Fi**：自动按各组默认地区与地区组内已选节点进行代理分流。

## 自动更新

- 每天北京时间 **05:30** 检查上游并更新，通过校验后发布两份模板。
- 个人设置：[custom/settings.json](custom/settings.json)。
- 运行记录：[Actions](https://github.com/wangbo-ops/My_OpenClash_Rules/actions)。

基于 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) 定制，沿用 CC BY-SA 4.0。来源及修改说明见 [NOTICE.md](NOTICE.md)，许可见 [LICENCE](LICENCE)。
