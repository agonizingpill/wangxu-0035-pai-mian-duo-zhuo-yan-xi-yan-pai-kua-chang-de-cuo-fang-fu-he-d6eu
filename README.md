# 排面 · 多桌筵席宴牌跨场地错放复核

东园宴务组每天为青玉厅和松宴厅准备多桌活动。两厅会沿用 A-01 座码，纸质座次稿经常修订，移牌后旧巡查表容易被误用。本服务保存每版座次、按实物编号录厅和座码，用历史离线布置公告辅助筛查错厅，按当前两厅巡查签开放。演示使用虚构称谓和座次。

| 角色 | 业务权限 |
|---|---|
| admin | 激活座次修订和签开厅 |
| operator | 录临牌、实际摆位、异动及厅巡查，提交复核 |
| viewer | 读布局、当前待办和开放单 |

## 当班操作

1. 16:00 值班查 `DY-EVENING` 的厅桌布局。青玉厅和松宴厅各有 `A-01`。
2. 16:10 管理员导入座次稿第一版，青玉厅为迎宾主桌，松宴厅为志愿后勤。
3. 16:15 登记两块实物宴牌，在松宴厅发现迎宾主桌牌也放到了 A-01。
4. 16:20 提交历史公告文本复核，模型建议青玉厅，实际巡查以座次稿为据。
5. 16:23 更正牌位后，两厅分别完成第一版的巡查。
6. 16:25 收到第二版座次，迎宾牌换到青玉厅 A-02。第一版巡查失效。
7. 16:30 重新摆牌并提交双方厅巡查，签开放。开厅单保存两张巡单和对应摆位指纹。

初始化预置两个厅、复用的座号和八条历史公告。宴席稿与实物操作由 API 录入。

## 运行

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

地址用 `docker compose port gateway 80` 查，访问 `GET /health` 和 `GET /openapi.json`。 `POST /auth/login` 收 `username`、`password`；后续请求带 Bearer Token。默认账号 `admin`、`operator`、`viewer`，密码分别为 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

- `GET /banquets/DY-EVENING` 查看厅布置、巡查及开放状态。
- `POST /banquets/DY-EVENING/roster-editions` 录座次稿并携带其期望原版本。
- 值班员走 `/banquets/{code}/placards`、`/placards/{code}/sightings` 和 `/placards/{code}/hall-reviews` 写牌和提交文本复核；`GET /placards/{code}/hall-reviews` 可同步读取当前复核结果。
- 晚到的公告补录走 `POST /banquets/{code}/announcement-batches`（按批次把两厅公告整体复印 N 份，批次引用幂等）；`GET /banquets/{code}/announcements?kind=original|copy` 按原件/复印件分别回查，`GET /banquets/{code}/announcement-checkback?text=...` 返回与牌文同文的原件与复印件清单。
- `GET /banquets/{code}/floor` 对比现状与当前稿，`POST /banquets/{code}/halls/{hall}/sweeps` 各自巡查，管理员用 `/banquets/{code}/opening` 签发。

| 组件 | 用途 |
|---|---|
| Python 3.12 / FastAPI | 宴务、权限和开放接口 |
| scikit-learn | 字符 n-gram TF-IDF、ComplementNB |
| PostgreSQL | 坐席、版本、实物、巡单与签发 |
| Redis | worker 心跳 |
| Nginx | HTTP 网关 |
| Docker Compose | 服务隔离及健康检查 |

`.env.example` 提供端口、数据库、JWT 和种子控制。初次可设置 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`，关闭样例用 `SEED_DEMO=false`。本机安装 `backend/requirements.txt`，配置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID`，运行 `uvicorn main:app` 和独立 `python -m core.queue_worker`。

## 模型和实现

将各厅历史布置公告及当前称谓向量化，使用字符 2 至 4 gram 和次线性词频的 TF-IDF。ComplementNB 按其他类别的特征计数估计类别倾向，返回各厅候选分数及训练摘要。每厅三条有效样例是最低要求。无已知词或头名分数低于 0.58 只保留候选列表。开放看实物位置与座次稿，并核对每厅当前巡查指纹。

晚到的补录公告会把同一批两厅公告整体复印多份（例如 37 套共 296 条复印件），与原件同表保存并以 `record_kind`、`batch_ref`、`source_reference`、`copy_index` 标识来源（迁移 `040_announcement_supplement.sql`）。复核训练只取 `record_kind='original'` 的记录，并按 `(厅, 公告文本)` 折叠同文重复：复印件只进入原件/复印件分别回查，份数再多也不参与拟合、不推高候选分值；同一批次重试按确定性引用与 `(batch_ref, source_reference, copy_index)` 唯一约束幂等，不重复计入复印件，分值与有效原件数保持不变。牌文只有一份同文原件时，同文回查给出 `onsite_decision` 建议项（现场定厅名），复印件仅列作复印件回查。补录后复核只扫描少量原件并走索引回查，实测在数毫秒至约 0.2 秒（含任务轮询）内可读，满足 1.2 秒要求。

`backend/domain/` 含宴席、座次、实物宴牌、巡查和开厅模块。 `backend/migrations/` 定义实体和复合外键，`backend/core/` 提供基础设施。当前牌位状态 `CardStatus` 见 `domain/contracts.py` 与 `domain/floor_state.py`。MIT License，见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                    FastAPI 应用、业务处理和后台任务
│   ├── main.py                 应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile              构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt        Python 依赖清单
│   ├── core/                   运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py           读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py      登录和身份查询接口
│   │   ├── jobs.py             后台任务入队与状态查询
│   │   └── queue_worker.py     从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                 宴席场地、改版座次、宴牌错位筛查和开场签认
│   │   ├── routes.py           业务 API 的路由入口
│   │   ├── roster_editions.py  登记带版本的纸质座次清单
│   │   ├── hall_text_model.py  基于历史布置文字辅助筛查错厅（原件去重后训练）
│   │   ├── announcement_records.py  晚到补录批次导入与原件/复印件同文回查
│   │   ├── announcement_routes.py   补录批次与公告回查 API
│   │   ├── corridor_reviews.py 宴牌文本复核计算与任务结果组装
│   │   ├── hall_sweeps.py      保存宴会厅的现场巡查记录
│   │   ├── door_opening.py     核对巡查状态并签发开放记录
│   │   ├── tasks.py            为 worker 注册本项目的异步任务
│   │   └── seed.py             准备业务演示数据
│   ├── migrations/             按编号执行的 PostgreSQL 迁移，覆盖厅桌布局、座次宴牌、开场记录和公告复印件来源
│   │   ├── 001_core.sql        创建账号、审计事件和任务队列表
│   │   └── 040_announcement_supplement.sql  公告原件/复印件来源、补录批次与幂等约束
│   └── scripts/                演示环境初始化命令
│       └── seed_demo.py        初始化演示账号并导入业务样例
├── gateway/                    Nginx 网关配置
│   └── default.conf            转发 HTTP 请求到 API，并限制登录频率
├── .env.example                本地启动所需的环境变量示例
└── docker-compose.yml          编排网关、API、worker、PostgreSQL 与 Redis
```
