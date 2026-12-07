# AI Ticket 智能工单系统

[下载演示视频（MP4，约 156 MiB）](https://github.com/un0122/ai-ticket/releases/download/v1.0.0/AI-Ticket-demo.mp4) · [查看发行版与源码下载](https://github.com/un0122/ai-ticket/releases/tag/v1.0.0)

中文客户服务页与管理工作台。模型通过 OpenAI 兼容的 Chat Completions 接口自行决定是否查订单或支付记录。系统只使用虚构数据，两个业务工具均为只读。

## 启动

解压源码，在含 `compose.yaml` 的目录打开终端。需要已运行的 Docker 和 Compose v2 或以上版本。首次构建需能拉取 Python 基础镜像和依赖。

1. Windows PowerShell 执行 `Copy-Item .env.example .env`。macOS / Linux 执行 `cp .env.example .env`。
2. 在本机编辑 `.env`，将自己的密钥填入 `MODEL_API_KEY`。本次实测使用阿里云百炼北京公共接口和 `qwen4-max`。
3. 执行 `docker compose up --build`。后台运行可加 `-d`。修改模型配置后执行 `docker compose up -d` 让容器读取新值。

| 入口 | 地址 | 用途 |
|---|---|---|
| 客户服务中心 | http://localhost:8000/ | 提交问题、复制回执编号、用编号及原邮箱查询 |
| 管理工作台 | http://localhost:8000/admin | 查看分析、工具和通知记录，修改负责人、状态和公开回复 |
| 后端 API 交互文档 | http://localhost:8000/docs | 查看接口字段和响应 |
| 模拟飞书收件箱 | http://localhost:9000/messages | 查看实际收到的文本与时间 |

演示按题意开放管理页，默认端口只绑定本机回环地址。网页和 API 从同一个 FastAPI 服务提供；Mock 运行在独立容器，以 HTTP 接收消息。

## 后端配置

| 变量 | 调试值或用途 |
|---|---|
| `MODEL_BASE_URL` | `https://dashscope.aliyuncs.com/compatible-mode/v1`。程序拼接 `/chat/completions` |
| `MODEL_NAME` | `qwen4-max`。其他服务需指定已启用、支持工具调用的模型名 |
| `MODEL_API_KEY` | 在本机 `.env` 中填写。Compose 仅将其传给 web 后端 |
| `FEISHU_WEBHOOK_URL` | 默认 `http://mock:9000/webhook`。可改为自己的飞书文本机器人 webhook |
| `WEB_PORT` | 默认 8000。自行修改时同步调整访问地址和端到端测试的 `TEST_WEB_URL` |

使用宿主机模型时，容器中的 `127.0.0.1` 指向容器自身。Docker Desktop 可使用 `http://host.docker.internal:11434/v1` 访问允许容器连接的 Ollama 服务。实际联调和验收使用上表的百炼配置。源码包不含 `.env`，镜像构建也会排除该文件。

## 操作与数据

- **提交**　输入姓名、邮箱和问题。订单号可单独填写，也可写在描述中。回执编号立即可用。客户端阻止进行中的重复点击，服务端按本次操作 UUID 去重，相同内容的新提交会新建工单。
- **查询**　切到“查询进度”，输入编号和提交邮箱。客户响应仅含编号、原问题、时间、处理状态和公开回复。管理端的 AI 建议不会出现在客户响应中。
- **处理**　管理页自动刷新。每次分析会保存状态、结果和工具调用。模型不可达时仍能查到原工单，恢复连接后点击“重新分析”。管理人员可修改负责人、状态和公开回复。相同部门重新分析时会保留已指定的负责人。
- **分配**　技术问题交给技术组林澈，支付与退款交给售后组沈宁，其他交给客服组陈禾。SQLite 启动时预置 A1001（已发货，一笔成功支付 ¥199）和 A1002（待发货，两笔成功支付各 ¥299）。A9999 查询返回“订单不存在”。
- **保存**　工单、历次分析、工具调用、公开回复和通知尝试保存于命名卷 `tickets` 中的 SQLite 数据库。正常 `docker compose down` 再 `docker compose up -d` 会继续使用原数据卷。Mock 收件箱随 Mock 进程重新启动而清空。

## 通知和故障演示

只有高优先级工单会触发通知。发送前通过 SQLite 写事务登记本次尝试。接收端成功确认后，重新分析和重复请求均不会再次发送。明确失败可人工重试。后端配置 6 秒 HTTP 超时；超时或无法确认送达时记录“结果未知”，保留消息内容，管理员核对收件箱后才能确认重发。服务重启时，未完成的发送也转为“结果未知”。

在 PowerShell 切换接收端模式：

```powershell
Invoke-RestMethod http://localhost:9000/mode -Method Post -ContentType application/json -Body '{"mode":"fail"}'
Invoke-RestMethod http://localhost:9000/messages
```

| 模式 | Mock 的行为 | 预期结果 |
|---|---|---|
| `ok` | 保存后返回 HTTP 200 和 `code: 0` | 成功，之后不重发 |
| `fail` | 返回 HTTP 500，收件箱不增加 | 记录失败原因，切回 ok 后可重试 |
| `timeout` | 先保存，再等待 30 秒返回 | 后端先显示“结果未知”，收件箱增加一条，无自动重发 |

发送协议为 `POST /webhook`，正文形如 `{"msg_type":"text","content":{"text":"..."}}`。每条文本含工单号、摘要、优先级、部门和负责人。

## 自动化测试

在项目目录运行。第一条在独立临时数据库中执行，无需真实模型；第二条在当前 Compose 项目执行五组真实验收，使用模型额度，并切换 Mock 模式、模拟模型断线、重建容器。请在演示实例运行。宿主机 Python 3.10+ 即可执行验收脚本，无需安装 Python 依赖。

```sh
docker compose exec -T web python -m unittest discover -s tests -v
python tests/acceptance.py
```

| 验证范围 | 本机实测结果 |
|---|---|
| 10 个回归测试 | 全部通过。覆盖成功去重、失败重试、未知结果确认、并发通知竞争、提交去重、邮箱查询、进程重启中断、业务工具数据、未提供订单号时阻止查询并继续分析、分析错误 |
| 场景 1：采购咨询 | 客服组、低，无紧急通知 |
| 场景 2：扣款对照 | A1002 实查两笔支付后判高并新增一条消息；A1001 实查一笔支付后判中并建议人工核实 |
| 场景 3：模型断线 | 不可达地址下仍保存工单和错误。恢复后重新分析，实际调用 query_order，客服组、中 |
| 场景 4：通知异常 | 成功后重析不增消息；500 后人工重试增加一条；延时模式先收件，后端记未知，超过 30 秒仍未重发 |
| 场景 5：重启 | 处理状态、公开回复、负责人、工具和通知记录保留；正确邮箱可查询，错误邮箱返回 404 |

## 实现与开发记录

Python / FastAPI、原生 HTML/CSS/JavaScript、SQLite、Docker Compose。入口为 `app.py`，工具及持久化在 `storage.py`，模型交互在 `model.py`，通知与分析任务在 `workflow.py`，独立模拟服务在 `mock.py`。后台任务与 SQLite 恢复逻辑按本题单进程运行方式设计。

使用 Codex 辅助编写、测试和录制演示，使用真实百炼 Qwen 进行工单分析。早期独立验证发现单笔支付也可能被判为高优先级。调整了证据规则，并在后端发现缺少重复支付证据时让模型依据查询结果重新作答。又根据联调结果补充了先核对流水再建议退款处理的要求。高优先级与部门来自模型输出和工具证据，自动路由只映射部门及模拟负责人。

浏览器联调还发现，快速切换工单时，下一张工单返回前仍可看到上一张的编辑表单。已改为切换时先清除旧表单，待目标工单加载完成后再允许编辑，并用人为延迟的详情响应复测通过。录像采用真实客户页和管理页，最终通过客户查询核对同一编号的公开回复。

首次实现、测试和录制用时约 23 分钟，后续 Material 3 界面调整、浏览器复测及重新录制约 10 分钟（Codex 辅助的实际经过时间，不含此前单独完成的 Docker 安装和 Qwen 连通性排查）。界面采用原生 HTML/CSS 实现，本地提供 Material Symbols Rounded 图标子集与对应的 Apache 2.0 许可证。已检查 360、768 和 1344 像素宽度下的客户页和管理页。可选真实飞书机器人未联调，演示与验收使用独立 HTTP Mock。

此前演示曾使用 qwen-plus。交付配置已切换到 qwen4-max，使用北京地域的普通百炼 API Key，并以独立 Compose 项目重新执行五组真实验收。切换时发现模型偶尔会为普通咨询请求未提供的订单号。现在后端会拒绝该次查询，并把原因反馈给模型继续分析。
