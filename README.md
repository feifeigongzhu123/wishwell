# WishWell · 我的愿望册

> 用昵称和密码打开一本愿望册；今天唯一的愿望会变成一盏灯，漂在夜空下的池面里。

WishWell 面向初高中学生与家长：没有注册页、没有登录页。昵称和密码都是必填项：昵称是愿望册的名字，密码用来保护它。换手机/清浏览器数据后，用同一组「昵称 + 密码」打开。

- 前端：原生 HTML / CSS / JS，零外部资源，移动端优先
- 后端：FastAPI + SQLite
- 加密：愿望正文 AES-GCM 加密后落库
- 审核：敏感词/绕过写法自动拦截，高风险内容标记待审，后台人工复核与删除


---

## 功能

- **昵称即愿望册**：在主页输入昵称打开已有愿望册；没有则创建
- **昵称 + 密码必填**：创建和打开都需要；换设备/清数据用同一组昵称密码打开
- **每日一愿**：每本愿望册每天一次；换昵称/换书是另一本愿望册
- **跨设备**：换手机用「昵称 + 密码」重新打开同一本愿望册
- **加密存储**：愿望正文不进数据库明文；密钥不提交到仓库
- **实时星空**：Canvas 星野、银河、极光帘幕、月球光晕、远山、水面反射、流星与萤火
- **四幕演出**：光球起飞 → 夜空亮字 → 流星坠落 → 落水点灯，配涟漪、爆闪、烟花、流星雨
- **快捷愿望**：4 个专属愿望与专属特效；先填入，再点「许 愿」确认
- **今日标记**：今天许下的灯持续扩散光环
- **我的愿望册**：历史愿望、搜索、连续天数、最长连续、累计数量
- **愿望明信片**：愿望 + 日期 + 昵称生成 1080×1440 PNG，可保存/分享
- **内容安全**：归一化匹配（空格、标点、全半角、零宽、形近字、火星文、拆字、重复字），拦截 + 标记 + 违规累计封禁
- **审核后台**：愿望审核、待审筛选、搜索、删除、封禁/解封、重置今日机会、删除愿望册、操作日志
- **响应式 / 无障碍**：安全区、减少动态效果、键盘焦点、Esc 关闭、焦点陷阱

---

## 目录结构

```text
wishwell/
├─ backend/
│  ├─ app.py           FastAPI 路由与静态页面
│  ├─ db.py            SQLite 数据层
│  ├─ security.py      AES-GCM、设备令牌
│  ├─ moderation.py    内容安全规则
│  └─ test_api.py      API 测试
├─ frontend/
│  ├─ index.html       许愿池 / 我的愿望册
│  └─ admin.html       审核后台
├─ data/               运行后生成：数据库、密钥、后台令牌（已忽略）
├─ requirements.txt
├─ requirements-dev.txt
├─ start.bat            Windows 一键启动
├─ start.sh             macOS / Linux 一键启动
├─ Dockerfile
├─ docker-compose.yml
├─ push_github.py      无 git 环境下通过 GitHub API 推送
└─ README.md
```

---

## 快速开始

### Windows

双击 `start.bat`。首次运行会自动安装依赖，然后打开：

- 前端：<http://127.0.0.1:8000/>
- 后台：<http://127.0.0.1:8000/admin>

### macOS / Linux

```bash
bash start.sh
```

或者手动：

```bash
pip install -r requirements.txt
cd backend
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

### 完全免费（PythonAnywhere）

适合小规模试用。免费版有 512MB 磁盘、100 CPU 秒/天、1 个 web worker；FastAPI/ASGI 在 PythonAnywhere 属于实验性支持。

1. 注册 <https://www.pythonanywhere.com/>，打开 **Bash console**。
2. 运行：

```bash
git clone https://github.com/feifeigongzhu123/wishwell.git ~/wishwell
bash ~/wishwell/deploy/pythonanywhere_setup.sh
```

3. 脚本会克隆仓库、创建虚拟环境、安装依赖并创建站点。完成后访问：

- 许愿池：`https://你的用户名.pythonanywhere.com/`
- 后台：`https://你的用户名.pythonanywhere.com/admin`
- 管理令牌：`cat ~/wishwell-data/admin-token.txt`

如果提示 ASGI 不可用，把报错发我，改用 WSGI 适配。

### Docker

```bash
docker compose up -d --build
docker compose exec wishwell cat /data/admin-token.txt   # 第一次查看后台令牌
```

数据会保存在宿主机的 `./data`。**请同时备份 `wishwell.db` 和 `secret.key`。**

---

## 使用流程

1. 打开首页，在主页输入**昵称 + 密码**（都必填）。
2. 点底部的「许 愿」；还没有打开愿望册时，会先自动打开/创建；已有昵称会验证密码。
3. 写下愿望；快捷愿望会先填入，确认后再送出。
4. 每天每本愿望册一次；换昵称/换书是另一本愿望册。
5. 换手机时，用同一个昵称（+ 密码）重新打开即可。
6. 「我的愿望册」查看历史、搜索、连续天数；只有自己可见。

> **昵称占用**：昵称在首次成功许愿时绑定到当前愿望册；清理浏览器数据后，旧昵称仍被旧愿望册占用，需要管理员在后台删除那本愿望册才能释放。
>
> **隐私边界**：昵称 + 密码才能打开愿望册；忘记密码且没有备份，无法打开，只能后台删除。

---

## 审核后台

访问 `/admin`，输入管理令牌。令牌来源：

1. 环境变量 `WISHWELL_ADMIN_TOKEN`；
2. 否则首次启动自动生成到 `data/admin-token.txt`，启动日志会提示文件位置。

后台可以：

- 查看全部愿望（服务器端解密展示）与待审标记
- 按关键词搜索愿望、昵称或本机编号
- 删除单条愿望（不可恢复）
- 封禁 / 解封整本愿望册
- 重置这本愿望册今天的许愿机会
- 删除整本愿望册（同时删除其全部愿望和登录状态）
- 查看管理员操作与内容审核日志

**审核后台能看到解密后的愿望。** 这是人工复核所必需的，请在部署前向使用者说明。

---

## 内容安全

提交时在服务端执行，前端无法绕过：

1. **硬性拦截**：侮辱、色情、暴力威胁、歧视、非法组织等明确违规内容；
2. **标记待审**：自我伤害、联系方式、网址、身份证号、金钱信息、违法话题等高风险内容；
3. **归一化**：全半角、大小写、零宽字符、西里尔/希腊形近字、变音符号、火星文、`f u c k` / `傻*逼` / `傻傻逼逼` 等拆分与重复写法；
4. **累计封禁**：违规拦截累计超过 3 次（第 4 次）自动封禁整本愿望册，管理员可解封；
5. **人工复核**：被标记的愿望仍会发布，但进入后台「待审查」，管理员可删除。

这不是语义审核，无法做到 100% 准确。真正的兜底是后台人工审查与删除。

---

## 配置项

| 环境变量 | 说明 | 默认 |
| --- | --- | --- |
| `WISHWELL_DATA` | 数据目录（密钥、后台令牌） | `../data` |
| `WISHWELL_DB` | SQLite 路径 | `../data/wishwell.db` |
| `WISHWELL_SECRET` | base64 编码的 32 字节 AES 密钥 | 自动生成 `data/secret.key` |
| `WISHWELL_ADMIN_TOKEN` | 后台令牌 | 自动生成 `data/admin-token.txt` |
| `WISHWELL_ORIGINS` | CORS 允许来源，逗号分隔 | `*` |
| `PORT` | `start.bat` / `start.sh` / `python app.py` 使用 | `8000` |

生成密钥示例：

```bash
python -c "import base64,secrets;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

---

## 数据、加密与备份

- 愿望正文以 `AES-GCM` 加密，AAD 绑定 `愿望册ID + 愿望ID`，数据库只保存密文。
- 设备令牌由浏览器持有，数据库只保存令牌的 SHA-256 哈希。
- 密码必填，用 PBKDF2 加盐哈希保存；没有邮箱和账号体系。
- 清理浏览器数据/换手机可用「昵称 + 密码」重新打开。
- 密钥文件 `data/secret.key` 与后台令牌 `data/admin-token.txt` 已加入 `.gitignore`，不会提交。
- **备份**：定期备份整个 `data/` 目录。丢失 `secret.key` 后，历史愿望无法解密。
- **泄露**：`secret.key` 或 `admin-token.txt` 泄露等同于管理员权限，请立即轮换并评估风险。
- 删除愿望是硬删除；删除愿望册会级联删除其全部愿望、每日标记和会话。
- 删除当天愿望**不会**重置该昵称的每日机会；如确需重许，请管理员点「重置今日」。

---

## API 摘要

公开：

- `POST /api/open` 按昵称 + 密码打开或创建愿望册
- `GET /api/meta` 愿望册 / 愿望公开计数

需要 `Authorization: Bearer <token>`：

- `GET /api/state` 本机愿望册、全部昵称的愿望、今日与下一次刷新时间
- `POST /api/wishes` 提交愿望（服务端按愿望册+设备+日期限一愿；内容审核、加密）

需要 `X-Admin-Token`：

- `GET /api/admin/overview`
- `GET /api/admin/wishes?q=&flagged=&limit=&offset=`
- `DELETE /api/admin/wishes/{id}`
- `GET /api/admin/users`
- `POST /api/admin/users/{id}/ban`
- `POST /api/admin/users/{id}/reset-day`
- `DELETE /api/admin/users/{id}` 删除整本愿望册
- `GET /api/admin/events`

---

## 测试

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

测试覆盖：自动会话、昵称必填、切昵称不能绕过每日一次、设备隔离、密文落库、敏感词拆分绕过、累计封禁、标记待审、后台删除/重置/封禁、删除愿望册后令牌失效。

前端建议再用浏览器手动验证：

- 空昵称无法打开
- 昵称 A 许愿 → 同设备换昵称 B 仍显示「今日已许愿」
- 新设备用昵称 A 打开，能看到愿望但仍锁定
- 密码愿望册：不填/填错打不开，正确密码可打开
- 刷新后昵称与愿望保留
- 移动端 390×844
- 后台登录、待审筛选、删除、封禁、重置今日、删除愿望册

---

## GitHub 维护

本机没有 git 也可以推送：

```bash
set GH_TOKEN=ghp_xxx
python push_github.py wishwell public
```

或在项目根目录放 `.gh_token` 文件。脚本通过 GitHub REST API 创建/更新仓库，只提交源码，不包含 `data/`。

> GitHub Pages 只能托管静态页面，无法运行 FastAPI 后端。请把前端和后端部署在同一台服务器 / 同一容器。

---

## 生产部署建议

1. 使用 HTTPS（Nginx / Caddy 反向代理到 `127.0.0.1:8000`），否则设备令牌会明文传输。
2. 设置固定的 `WISHWELL_SECRET` 与 `WISHWELL_ADMIN_TOKEN`，并备份 `data/`。
3. 只对外暴露反向代理端口，SQLite 不需要公网。
4. 在隐私说明中告知使用者：愿望加密存储、服务端仅按本机返回、管理员可因审核需要解密查看。
5. 面向未成年人时，请勿收集真实姓名、电话、住址等个人信息；产品内已提示。

---

## 已知限制

- 密码是唯一凭证；忘记密码且没有备份，无法打开愿望册，只能后台删除。
- 每日一次按愿望册计算；换昵称/换书是另一本愿望册。
- 内容过滤基于规则，不能理解语境；负责任的运营仍需要人工审查。
- 管理员拥有解密能力，这是审核功能的前提，不是端到端加密。
- 昵称首次成功许愿后全局占用；清理浏览器数据不会自动释放，需要管理员删除旧愿望册。

---

愿所有心愿，都被温柔以待。✦
