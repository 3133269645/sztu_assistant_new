# Milvus 数据迁移与备份操作手册

> 适用范围：本项目（sztu_assistant_new）部署的 Milvus standalone 三件套（etcd + minio + standalone），数据全部 bind mount 到 `./volumes/` 下。
>
> 配套文件：[`milvus-compose.yml`](./milvus-compose.yml)（已根据当前正在运行的容器配置反向还原）。

---

## 1. 当前部署情况速查

| 服务 | 容器名 | 镜像 | 数据目录 | 端口 |
|------|--------|------|---------|------|
| Milvus | `milvus-standalone` | `milvusdb/milvus:v2.6.14` | `./volumes/milvus` | 19530 (gRPC), 9091 (健康检查) |
| etcd | `milvus-etcd` | `quay.io/coreos/etcd:v3.5.25` | `./volumes/etcd` | 内部 2379 |
| MinIO | `milvus-minio` | `minio/minio:RELEASE.2024-12-18` | `./volumes/minio` | 9000 (API), 9001 (Console) |
| Attu (可视化) | `milvus-attu` | `zilliz/attu:v3.0.0-beta.1` | 无 | 3000 |

- **Compose 项目名**：`sztu_assistant_new`
- **Docker 网络**：`milvus`（bridge）
- **MinIO 默认账号**：`minioadmin / minioadmin`

> ⚠️ **不要**再去碰 `docker-compose.yml`（那是早先安装 Attu 时被覆盖过的简化版，**已无法正确启动当前的三件套**）。
> 现在已备份为 `docker-compose.yml.attu.bak`，仅作历史留存。
> **所有 Milvus 操作请只使用 `milvus-compose.yml`**。

---

## 2. 启动 / 停止 / 状态

```powershell
# 启动（首次或重启）
docker compose -f milvus-compose.yml up -d

# 查看状态
docker compose -f milvus-compose.yml ps

# 跟随日志
docker compose -f milvus-compose.yml logs -f standalone

# 停止（不删数据）
docker compose -f milvus-compose.yml stop

# 完全停掉（不会删 ./volumes/）
docker compose -f milvus-compose.yml down

# 完全停掉并删除数据（⚠️ 危险，会清空 ./volumes/ 内的所有 Milvus 数据）
# 不要随便用！这条不写在文档里，留个心眼
```

---

## 3. 备份（建议每次大量写入后或换电脑前执行）

### 3.1 标准流程（最安全，需要短暂停服）

```powershell
# 1) 停服（保证 etcd / minio 不在写盘）
docker compose -f milvus-compose.yml stop

# 2) 打包 volumes/ + milvus-compose.yml
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
Compress-Archive -Path volumes,milvus-compose.yml -DestinationPath "milvus-backup_$stamp.zip"

# 3) 重启
docker compose -f milvus-compose.yml up -d

# 4) 把 milvus-backup_*.zip 拷到云盘 / 移动硬盘
```

### 3.2 快速流程（不停服，**有 1% 概率出现备份不一致**，仅适合"大不了重做一遍"的场景）

```powershell
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
Compress-Archive -Path volumes,milvus-compose.yml -DestinationPath "milvus-backup_$stamp.zip"
```

> 推荐生产/重要数据用 3.1；个人开发本地玩玩用 3.2 即可。

---

## 4. 在新电脑上恢复

> 前置条件：新电脑已装好 Docker Desktop（Windows / macOS / Linux 通用）。

```powershell
# 1) 选个目录，比如 D:\milvus
cd D:\milvus

# 2) 把备份 zip 解压到这里，确保得到下面的结构：
#    D:\milvus\
#    ├── milvus-compose.yml
#    └── volumes\
#        ├── etcd\
#        ├── milvus\
#        └── minio\

# 3) 启动
docker compose -f milvus-compose.yml up -d

# 4) 等 30~90 秒（standalone 有 90s 启动期），然后验证
docker compose -f milvus-compose.yml ps
# 三个容器应该都显示 (healthy)

# 5) 浏览器访问 Attu 验证数据
# http://localhost:3000  (账号无、连接地址 milvus-standalone:19530)
```

> ⚠️ **新机器一定要拉同版本镜像**（`milvusdb/milvus:v2.6.14`），不要改成 `:latest`。
> 跨大版本（如 2.6 → 2.7）建议改用方案 B（milvus-backup 工具），而不是直接拷数据卷。

---

## 5. 改动当前部署的注意事项

### 5.1 升级 Milvus 版本

1. **先备份**（第 3 节）。
2. 修改 `milvus-compose.yml` 里 `standalone.image` 的 tag。
3. `docker compose -f milvus-compose.yml pull && docker compose -f milvus-compose.yml up -d`。
4. **首次启动会做数据 schema 迁移，启动时间会变长（几分钟），观察日志**。
5. 如果起不来，`docker compose -f milvus-compose.yml down` → 把备份的 `volumes/` 还原回来 → 改回旧版本 tag → 重启。

### 5.2 添加新服务（如再装一个工具）

**在 `milvus-compose.yml` 里加 service**，不要再去改 `docker-compose.yml`。
（前车之鉴：上次就是因为在 `docker-compose.yml` 里加了 attu，导致整个三件套配置被覆盖丢失。）

---

## 6. 紧急排错

### Milvus 起不来 / unhealthy
```powershell
docker compose -f milvus-compose.yml logs standalone --tail 100
```
常见原因：
- etcd / minio 没起来 → 看它们的日志：`logs etcd` / `logs minio`
- `volumes/` 权限问题（Windows 一般不会有）→ 删掉 `volumes/etcd/member/snap.db.broken`（如果存在）
- 端口 19530 / 9000 / 9091 / 3000 被占用 → 改 `milvus-compose.yml` 里的 ports

### 想从零重来（**会清空所有数据，请确认已备份！**）
```powershell
docker compose -f milvus-compose.yml down
Remove-Item volumes -Recurse -Force
docker compose -f milvus-compose.yml up -d
```

---

## 7. 文件清单（迁移最小集）

需要复制到新机器的文件/目录：

```
✅ 必须
  milvus-compose.yml         <- 配置文件（本次抢救出来的）
  volumes/                   <- 全部数据（约 138 MB）

⚠️ 可选
  MILVUS_MIGRATION.md        <- 本手册
  docker-compose.yml.attu.bak <- 旧的 attu 版本备份，可不带

❌ 千万别带
  docker-compose.yml         <- 这个是错的简化版，会覆盖正确配置
```

> 强烈建议：把 `milvus-compose.yml` 和本手册一起 `git commit`，永远不要丢。
