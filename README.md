# 资源商城（resource-mall）

资源（虚拟商品）上架、下单、支付确认、券码折扣、签名直出下载与下载配额的管理与用户前台。
后端 FastAPI + PostgreSQL 16 + Redis 7，前端 React（Vite）。

## 版本基线（实测）

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | **3.13** | `E:\Users\60277\AppData\Local\Programs\Python\Python313\python.exe`（系统默认 3.8.5 已 EOL，**禁用**） |
| Node | v24.22.1 | 全局 |
| Docker | 28.0.4 + Compose 2.34 | 跑 PG/Redis 容器 |
| PostgreSQL | 16 | 容器 `mall_db`，端口 5432 |
| Redis | 7 | 容器 `mall_redis`，宿主机端口 **16379**（本机 6379 被 `redis-server.exe` 占用） |

## 一键启动（5 步）

```powershell
# 1. 后端环境（首次；必须 3.13）
E:\Users\60277\AppData\Local\Programs\Python\Python313\python.exe -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# 2. 前端依赖（首次）
cd web; npm install; cd ..

# 3. 基础设施（首次或容器未起）
docker compose up -d

# 4. 数据库迁移
alembic upgrade head

# 5. 管理员种子（首次；密码经 stdin 传入）
echo "<管理员密码>" | python -m app.seed_admin --username admin --email admin@local
```

启动前后端：

```powershell
uvicorn app.main:app --reload     # 后端 :8001（本机 8000/5173 被其他项目容器常驻占用，2026-12-14 起改 8001/5174）
cd web; npm run dev                # 前端 :5174（proxy 转发到 8001）
```

验收：`GET http://127.0.0.1:8001/health` 返回 db/redis 双 OK（任一 fail 即 503，见 08 §7）。

## 环境变量

复制 `.env.example` 为 `.env` 并填入真实值（`.env` 不入库）。随机值生成：

```powershell
python -c "import secrets;print(secrets.token_hex(16))"
```

| 变量 | 说明 | 示例/默认 |
|---|---|---|
| `DB_PASSWORD` | PG 密码（compose 注入容器） | `<token_hex(16)>` |
| `REDIS_PASSWORD` | Redis 密码（compose 注入容器） | `<token_hex(16)>` |
| `DB_DSN` | 后端连 PG | `postgresql+psycopg://mall:<DB_PASSWORD>@127.0.0.1:5432/mall` |
| `REDIS_DSN` | 后端连 Redis（含密码与宿主机映射端口） | `redis://:<REDIS_PASSWORD>@127.0.0.1:16379/0` |
| `JWT_SECRET` | JWT 签名密钥 | `<token_hex(32)>` |
| `JWT_ACCESS_MINUTES` | access token 有效期（分钟） | `15` |
| `JWT_REFRESH_DAYS` | refresh token 有效期（天） | `7` |
| `SECRET_FILE` | 下载签名 HMAC 密钥 | `<token_hex(32)>` |
| `UPLOAD_ROOT` | 上传目录 | `uploads` |
| `DOWNLOAD_ROOT` | 下载目录 | `downloads` |
| `MAX_RESOURCE_MB` | 单文件大小上限（MB） | `2048` |
| `CORS_ORIGINS` | 允许跨域来源（逗号分隔） | `http://127.0.0.1:5174` |
| `ORDER_EXPIRE_MINUTES` | 订单待支付过期（分钟） | `30` |
| `DOWNLOAD_QUOTA` | 下载配额（次） | `50` |
| `DOWNLOAD_WINDOW_DAYS` | 下载配额窗口（天） | `7` |
| `APP_ENV` | 运行环境 | `dev` |
| `RL_LOGIN_IP_PER_MIN` | 登录限流：每 IP 每分钟 | `5` |
| `RL_ORDER_IP_PER_MIN` | 下单限流：每 IP 每分钟 | `10` |
| `RL_DOWNLOAD_USER_PER_MIN` | 下载限流：每用户每分钟 | `20` |
| `RL_WRITE_IP_PER_MIN` | 其他写接口限流：每 IP 每分钟 | `60` |
| `RL_WINDOW_SECONDS` | 限流滑动窗口（秒） | `60` |

Redis 不可用时的降级策略（05 §5）：登录/下单限流落库兜底（兜底也挂则放行+告警），下载限流直接 503 不放行。

## 测试与构建门槛

```powershell
# 后端单测（需 PG/Redis 容器在跑；独立库 mall_test）
venv\Scripts\python -m pytest -q

# 前端构建
cd web; npm run build
```

## 运维

| 操作 | 命令 |
|---|---|
| 启/停容器 | `docker compose up -d` / `docker compose down`（`-v` 连数据一起删） |
| 进 PG | `docker compose exec db psql -U mall -d mall` |
| 备份 | `./backup.sh`（pg_dump -Fc 到 `backups/pg/`，保留最近 14 份） |
| 恢复 | `pg_restore -d mall -c backups/pg/mall-*.dump`（先停应用） |
| 清 Redis | `docker compose exec redis redis-cli -a $REDIS_PASSWORD FLUSHDB`（慎用） |

## 常见问题

- 端口 5432/6379 被占 → 改 compose 宿主机映射端口并同步 `.env`（实测 6379 被系统 redis-server.exe 占用，Redis 已映射 `127.0.0.1:16379:6379`）。
- 端口 8000/5173 被占 → 本机 pomodoro 项目容器常驻占用，本项目后端/前端已改为 **8001/5174**（`web/vite.config.ts` proxy target 与 `.env` CORS 同步）。
- Docker Hub 直拉不通 → 镜像源前缀：`docker pull docker.m.daocloud.io/library/postgres:16` 后 `docker tag` 为 `postgres:16`（`redis:7` 同理）。
- `pip install` 报 psycopg 编译错 → 用 `psycopg[binary]`（requirements 已锁）。
- 前端 proxy 502 → 后端未起或端口错（`web/vite.config.ts` proxy target 8000）。

详细环境说明见 [docs/specs/08-环境搭建与运行.md](docs/specs/08-环境搭建与运行.md)。
