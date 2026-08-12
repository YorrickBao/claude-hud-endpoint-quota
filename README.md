# claude-hud-endpoint-quota

给 [claude-hud](https://github.com/jarrodwatts/claude-hud) 的状态栏加一行 **「端点 + 额度」**:在 claude-hud 渲染的状态行上方,显示当前 `ANTHROPIC_BASE_URL` 的端点地址,以及对应服务商的额度 / 余额。

按端点 host 自动分流,支持:

| 服务商 | 匹配端点 | 显示内容 |
|---|---|---|
| 智谱 AI | `z.ai` / `*.z.ai` / `bigmodel.cn` / `*.bigmodel.cn` | 各额度维度占用百分比(5h / 1w / mcp 等) |
| DeepSeek | `api.deepseek.com` | 账户余额(¥ / $) |
| [kiro-api](https://github.com/YorrickBao/kiro-anthropic) | `127.0.0.1:17890` / `localhost:17890` | 账号池已用 / 总额(+ 超额封顶) |

端点不匹配以上任意一种时,只显示端点、不显示额度(不报错)。

## 前置

- **[claude-hud](https://github.com/jarrodwatts/claude-hud) 插件** —— 本项目是它的扩展;claude-hud 自身的依赖见其文档。
- **python3**

## 配置服务商凭证

在启动 `claude` 的 shell 环境里 export 对应变量(凭证只读自环境变量,仅用于请求对应服务商官方 API,不发往任何第三方):

```sh
# 智谱(z.ai 国际版 / open.bigmodel.cn 国内版,API 与 token 通用)
export ANTHROPIC_BASE_URL=https://api.z.ai/v1
export ANTHROPIC_AUTH_TOKEN=<你的 z.ai token>

# DeepSeek
export ANTHROPIC_BASE_URL=https://api.deepseek.com
export ANTHROPIC_AUTH_TOKEN=<你的 deepseek key>

# kiro-api(本地代理,默认端口 17890)— https://github.com/YorrickBao/kiro-anthropic
export ANTHROPIC_BASE_URL=http://127.0.0.1:17890
export ANTHROPIC_AUTH_TOKEN=<kiro api key>
export ANTHROPIC_MODEL=<模型名>          # kiro-api 额度查询需要
```

## 安装

**方式一:克隆仓库**

```sh
git clone https://github.com/YorrickBao/claude-hud-endpoint-quota.git
cd claude-hud-endpoint-quota
./install.sh
```

**方式二:一行命令**

```sh
curl -fsSL https://github.com/YorrickBao/claude-hud-endpoint-quota/raw/main/install.sh | bash
```

安装会:

- 把脚本放到 `~/.claude/claude-hud-endpoint-quota/`
- 备份 `~/.claude/settings.json` 为 `settings.json.bak-<时间戳>`
- 把 `statusLine.command` 指向新装的 `hud-launcher.sh`(原值保存为 `.prev-statusline.json`,供卸载还原)

> 重启 Claude Code 后生效。

## 卸载

```sh
~/.claude/claude-hud-endpoint-quota/uninstall.sh
```

还原 `statusLine` 到安装前状态(改前再备份一次),并删除安装目录。

## 工作原理

`hud-launcher.sh` 作为 Claude Code 的 statusLine 命令,先按 `ANTHROPIC_BASE_URL` 的 host 分流调用对应 `*-quota.py` 取额度,打印「端点 + 额度」一行,再 `exec` 到 claude-hud 渲染其余状态行 —— 端点因此不会和 claude-hud 重复打印。

额度脚本均为纯 Python 标准库实现(无第三方依赖),带本地缓存(智谱 / DeepSeek 5 分钟、kiro 60 秒)与文件锁,失败静默降级,绝不阻塞或拖慢状态栏。

## 信任

- 所有脚本可审计,单文件、无第三方依赖。
- 凭证只读自环境变量,仅请求对应服务商官方 API。
- 不收集、不上报任何数据。
