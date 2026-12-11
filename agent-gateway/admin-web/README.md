# Agent Gateway Admin

Agent Gateway 的 Vue 3 管理控制台，包含运行总览、Agent 对话、Trace 链路、评测中心、工具服务、RAG 知识库和安全配置视图。当前权限模型只有一个 `super_admin`，不包含多用户 RBAC。

## 本地启动

后端默认监听 `http://127.0.0.1:8080`。在项目根目录的 `.env` 中可选配置管理令牌：

```env
ADMIN_API_TOKEN=your-secure-token
```

然后启动前端：

```powershell
cd admin-web
Copy-Item .env.example .env
npm install
npm run dev
```

浏览器访问 `http://127.0.0.1:5173`。开发服务器会将管理 API 代理到 `ADMIN_GATEWAY_TARGET`。

## 生产构建

```powershell
npm run build
```

构建产物位于 `admin-web/dist`。若前端和 Gateway 分开部署，通过 `VITE_API_BASE_URL` 配置 Gateway 的公开地址，并在网关层同步配置 CORS。

管理令牌只存放在浏览器 `sessionStorage` 中；后端的系统配置接口不会返回令牌、API Key 或数据库密码明文。

后台的「Agent 对话」通过受保护的 `/admin/agent/chat` 调用现有 Agent 主链路，并固定使用超级管理员身份。对话消息保存在当前浏览器会话中，每次 Agent 回复都可以跳转到对应 Trace。
