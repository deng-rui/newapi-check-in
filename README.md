# AnyRouter 多账号自动签到

通过 GitHub Actions 或本地 Python 定时执行 AnyRouter、AgentRouter 和兼容 NewAPI/OneAPI 站点的签到。

## 支持的认证方式

AnyRouter 推荐使用长期访问令牌 `token`。`api_user` 对 `token` 和密码登录不是必需字段。

| 配置 | 用途 | 是否需要 `api_user` |
| --- | --- | --- |
| `token` | 面板「访问令牌」生成的令牌，发送为 `Authorization: Bearer` | 否 |
| `cookies.new_api_refresh` | NewAPI 刷新 Cookie，先换取短期 Bearer 再签到 | 否 |
| `cookies.Bearer` 或 `cookies.authorization` | 已有的 Bearer 令牌，支持裸令牌或带 `Bearer ` 前缀 | 否，可用于额外账号核验 |
| `email` + `password` | 在浏览器中登录并完成官网签到 | 否 |
| 普通 `cookies` | 兼容旧版或自定义 Provider | 通常是 |

`new_api_refresh` 推荐放在 `cookies` 中。旧配置中的顶层 `new_api_refresh` 仍会读取，便于平滑迁移。

### 访问令牌配置

```json
[
  {"name": "AN-R-1", "token": "面板的访问令牌"}
]
```

同一账号通常只需要一种认证方式。`api_user` 现在是可选的；如果要额外核对账号 ID，可以填写：

```json
[
  {
    "name": "AN-R-1",
    "cookies": {"new_api_refresh": "短期refresh"},
    "api_user": "账号 ID"
  },
  {
    "name": "AN-R-2",
    "token": "面板的访问令牌"
  }
]
```

`api_user` 不参与密码登录；没有用于令牌校验时可以不读、不填。

## GitHub Actions

1. Fork 本仓库并打开 **Settings → Environments**。
2. 创建名为 `production` 的 Environment。
3. 添加名为 `ANYROUTER_ACCOUNTS` 的 Secret，值为上面的 JSON 数组。
4. 在 **Actions** 中手动运行「AnyRouter 自动签到」验证配置。

脚本每 6 小时运行一次。失败、首次运行或余额变化时才发送通知。

## 账号字段

- `name`：通知和日志中的显示名称。
- `provider`：服务商名称，默认 `anyrouter`。
- `token`：长期访问令牌。脚本仍会先获取 AnyRouter 的 WAF Cookie，再访问签到接口。
- `cookies`：Cookie 对象或 `name=value; name2=value2` 字符串。
- `cookies.new_api_refresh`：刷新会话 Cookie。它只发送到 `/api/user/auth/refresh`，可省略 `api_user`。
- `cookies.Bearer` / `cookies.authorization`：Bearer 令牌。
- `api_user`：旧版 Cookie 或刷新令牌的账号 ID。访问令牌登录可省略。
- `email`、`password`：官网密码登录。密码登录失败时不会回退到旧 Cookie。
- `github_session`、`linuxdo_session`：AgentRouter 的 OAuth 会话。

## 签到流程

AnyRouter 内置使用 `/api/user/checkin`：

1. 校验用户资料和账号身份。
2. 调用 `GET /api/user/checkin` 读取今日状态。
3. 已签到则跳过写请求。
4. 未签到才调用 `POST /api/user/checkin`。
5. 写请求结果不明确时只复查一次，无法确认就报告失败。

接口返回 HTML、重定向、401、403 或验证页时，脚本保留失败阶段并停止提交，避免把验证页当成签到成功。

## 自定义 Provider

`PROVIDERS` 是可选 JSON。内置 `anyrouter` 和 `agentrouter` 已配置好；自定义站点默认仍使用旧版 `/api/user/sign_in`，也可自定义接口路径：

```json
{
  "customrouter": {
    "domain": "https://custom.example.com",
    "sign_in_path": "/api/user/sign_in",
    "user_info_path": "/api/user/self",
    "api_user_key": "new-api-user",
    "bypass_method": "waf_cookies",
    "waf_cookie_names": ["acw_tc"]
  }
}
```

## 通知和代理

通知可用以下 Environment Secret 配置：

- 邮件：`EMAIL_USER`、`EMAIL_PASS`、`EMAIL_TO`，可选 `EMAIL_SENDER`、`CUSTOM_SMTP_SERVER`
- 钉钉、飞书、企业微信：`DINGDING_WEBHOOK`、`FEISHU_WEBHOOK`、`WEIXIN_WEBHOOK`
- PushPlus、Server 酱：`PUSHPLUS_TOKEN`、`SERVERPUSHKEY`
- Telegram：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`
- Gotify：`GOTIFY_URL`、`GOTIFY_TOKEN`，可选 `GOTIFY_PRIORITY`
- Bark：`BARK_KEY`，可选 `BARK_SERVER`

AgentRouter 默认启用代理。GitHub Actions 可设置 `PROXY_SUBSCRIPTION_URL`；本地可设置 `CHECKIN_PROXY_URL`。

## 本地运行

```bash
uv sync --dev
uv run python -m cloakbrowser install
uv run checkin.py
```

`.env` 示例：

```dotenv
ANYROUTER_ACCOUNTS=[{"name":"AN-R-1","cookies":{"new_api_refresh":"refresh"}}]
# PROVIDERS={"agentrouter":{"use_proxy":true}}
# CHECKIN_PROXY_URL=http://127.0.0.1:7890
```

## 调试与测试

```bash
DEBUG_MODE=true uv run checkin.py
uv run pytest tests/
uv run ruff check .
uv run mypy .
```

调试模式会保存脱敏截图和接口错误预览。不要把真实令牌、Cookie 或密码提交到仓库。

## 故障排除

- **401**：访问令牌需要重新生成；刷新 Cookie 或 Bearer 重新登录获取；确认令牌属于目标账号。
- **403**：检查访问令牌是否有个人资料读取、钱包读取和钱包编辑权限。
- **HTML/验证页**：先在官网完成验证，或检查代理和站点域名。
- **今日已签到**：这是成功结果，脚本不会重复提交。
- **找不到配置**：确认 `ANYROUTER_ACCOUNTS` 是 JSON 数组，并且 Secret 没有额外 Markdown 或代码围栏。

## 免责声明

本项目仅用于学习和研究。使用前请遵守相关网站的服务条款，并自行保护账号凭据。
