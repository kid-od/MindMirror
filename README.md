# MindMirror

MindMirror 是一个面向心理学、哲学阅读与个人反思场景的 AI RAG 工作台。前端产品名为 **PsycheArchive**，后端和 API 保留 **MindMirror** 名称。

它把公共知识库、用户私密随笔、混合检索、流式对话、引用追踪和长期洞察整合在同一个应用中。

> AI 输出仅用于自我探索和学习，不构成临床诊断、心理治疗或专业建议。

## 主要能力

- **公共知识库**：管理员上传 PDF、Word、Excel、Markdown 等资料并建立向量索引。
- **私密随笔**：用户保存个人反思，正文与检索范围按账号隔离。
- **混合 RAG**：结合 dense embedding、BM25 sparse retrieval、RRF 和可选 rerank。
- **陪伴式对话**：通过 SSE 流式输出回答，并同步展示检索阶段与引用片段。
- **会话档案**：持久化会话标题、消息、绑定随笔和 RAG trace。
- **洞察与时间线**：聚合随笔、会话和知识库活动，呈现长期主题变化。
- **基础安全**：JWT 鉴权、角色权限、上传校验、用户级检索过滤和 Markdown 净化。

## 架构

```mermaid
flowchart LR
    User["用户 / 管理员"] --> UI["PsycheArchive · Vue 3"]
    UI --> API["MindMirror · FastAPI"]
    API --> Auth["JWT 与角色权限"]
    API --> Upload["文档 / 随笔处理"]
    API --> Agent["LangChain Agent"]

    Upload --> Parser["解析与分层切块"]
    Parser --> PG["PostgreSQL"]
    Parser --> Milvus["Milvus 混合索引"]

    Agent --> Graph["LangGraph RAG"]
    Graph --> Milvus
    Graph --> PG
    Graph --> Rerank["可选 Rerank"]
    Agent --> LLM["OpenAI-compatible LLM"]
    Agent --> Redis["Redis 缓存"]
```

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3 CDN、原生 CSS、Marked、DOMPurify、Highlight.js |
| API | FastAPI、Pydantic、SQLAlchemy、JWT |
| AI 编排 | LangChain、LangGraph、OpenAI-compatible Chat Completions |
| 检索 | Milvus、BAAI/bge-m3、BM25、RRF、可选 rerank |
| 数据 | PostgreSQL、Redis、本地文件存储 |
| 运行 | Python 3.12、uv、Docker Compose、Uvicorn |

## 目录结构

```text
MindMirror/
├── backend/
│   ├── app.py               # FastAPI 应用、CORS 与静态前端挂载
│   ├── routes/              # 认证、聊天、文档、随笔和活动路由
│   ├── agent.py             # Agent、会话存储与流式输出
│   ├── rag_pipeline.py      # LangGraph RAG 编排
│   ├── rag_utils.py         # 检索、扩展、auto-merging 与 rerank
│   ├── document_loader.py   # 文档解析与分层切块
│   ├── milvus_client.py     # Milvus 索引与混合检索
│   └── models.py            # SQLAlchemy 数据模型
├── frontend/
│   ├── index.html           # Vue 单页应用
│   ├── script.js            # 状态、API、SSE 与交互逻辑
│   └── style.css            # Night Archive 视觉系统与响应式布局
├── docker-compose.yml       # PostgreSQL、Redis、Milvus、MinIO、etcd、Attu
├── pyproject.toml           # Python 项目与依赖
├── uv.lock                  # 锁定依赖版本
└── .env.example             # 环境变量模板
```

## 快速开始

### 1. 准备环境

- Python `3.12+`
- [uv](https://docs.astral.sh/uv/)
- Docker 与 Docker Compose
- OpenAI Chat Completions 兼容的模型服务

### 2. 安装依赖

```bash
uv sync
```

### 3. 配置环境变量

```bash
cp .env.example .env
```

DeepSeek 官方接口示例：

```dotenv
MODEL_API_KEY=replace-with-your-new-key
MODEL=deepseek-v4-pro
GRADE_MODEL=deepseek-v4-flash
BASE_URL=https://api.deepseek.com
```

MindMirror 当前使用 OpenAI-compatible Chat Completions 客户端，因此 `BASE_URL` 必须填写 API 基址，不要追加 `/anthropic` 或 `/chat/completions`。

`MODEL_API_KEY` 为推荐变量名，同时兼容 `DEEPSEEK_API_KEY` 和旧的 `ARK_API_KEY`。无论使用哪种名称，密钥、模型 ID 和 API 地址必须来自同一个服务商。

首次运行前还应修改 `.env` 中的 `JWT_SECRET_KEY` 和 `ADMIN_INVITE_CODE`。不要提交真实密钥。

### 4. 启动基础服务

```bash
docker compose up -d
docker compose ps
```

确认 `postgres`、`redis` 和 `standalone` 已正常运行后再启动应用。

### 5. 启动 MindMirror

```bash
uv run python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

也可以使用项目现有虚拟环境：

```bash
.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

| 地址 | 用途 |
| --- | --- |
| `http://127.0.0.1:8000/` | PsycheArchive 前端 |
| `http://127.0.0.1:8000/docs` | OpenAPI 文档 |
| `http://127.0.0.1:8080/` | Attu 向量库管理界面 |

首次触发检索时会下载本地 embedding 模型，启动时间可能比后续运行更长。

## 常用命令

### 查看服务状态

```bash
docker compose ps
```

### 查看基础服务日志

```bash
docker compose logs -f postgres redis standalone
```

### 关闭项目

先在 Uvicorn 终端按 `Ctrl+C`，等待应用完成关闭，再执行：

```bash
docker compose down
```

该命令会关闭容器和网络，但保留 `volumes/` 中的数据。除非确定要清空所有数据库和向量数据，否则不要添加 `-v`。

如果找不到原来的 Uvicorn 终端：

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

确认 PID 属于 MindMirror 后执行 `kill PID`，再运行 `docker compose down`。

## 关键环境变量

完整配置见 [`.env.example`](.env.example)。

| 变量 | 说明 |
| --- | --- |
| `MODEL_API_KEY` | 模型服务密钥；兼容 `DEEPSEEK_API_KEY`、`ARK_API_KEY` |
| `MODEL` | 主对话模型的精确 ID |
| `GRADE_MODEL` | RAG 相关性评分模型 |
| `BASE_URL` | OpenAI-compatible API 基址 |
| `EMBEDDING_MODEL` | 本地 embedding 模型，默认 `BAAI/bge-m3` |
| `RERANK_MODEL` | 可选 rerank 模型；失败时自动降级 |
| `DATABASE_URL` | PostgreSQL 连接地址 |
| `REDIS_URL` | Redis 连接地址 |
| `MILVUS_HOST` / `MILVUS_PORT` | Milvus 地址与端口 |
| `JWT_SECRET_KEY` | JWT 签名密钥，生产环境必须替换 |
| `ADMIN_INVITE_CODE` | 管理员注册邀请码 |
| `CORS_ORIGINS` | 允许访问 API 的前端源，多个值用逗号分隔 |
| `MAX_UPLOAD_SIZE_MB` | 单个上传文件大小上限，默认 `50` MB |

## 使用流程

1. 注册普通用户，或使用管理员邀请码注册管理员。
2. 管理员上传公共知识资料并等待索引完成。
3. 用户上传私密随笔或 Markdown 日志。
4. 在“陪伴式回看”中提问，或从指定随笔发起分析。
5. 查看回答引用、RAG trace、会话历史、洞察与时间线。

## 故障排查

### 后端启动时数据库连接失败

确认基础服务已经启动：

```bash
docker compose up -d
docker compose ps
```

### 对话返回 404

检查以下三项：

- `BASE_URL` 是 API 基址，不包含 `/anthropic` 或 `/chat/completions`。
- `MODEL` 是服务商提供的精确模型 ID，不包含 `[1m]` 等终端格式字符。
- API Key、模型和地址属于同一个服务商。

### `8000` 端口被占用

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

结束旧进程，或将 Uvicorn 的 `--port` 改为其他端口。

## 安全说明

- `.env`、`data/` 和 `volumes/` 默认不会提交到 Git。
- 私密随笔检索通过 `owner_id`、`visibility` 和 `document_domain` 过滤。
- Markdown 输出使用 DOMPurify 清理后再渲染。
- 生产部署必须替换默认 JWT 密钥、管理员邀请码和数据库密码。
- 曾经暴露或提交过的 API Key 必须在服务商控制台撤销，删除文件不能清除 Git 历史。

## License

本项目基于 [LICENSE](LICENSE) 中的条款发布。
