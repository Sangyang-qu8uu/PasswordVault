# PasswordVault

本地 Windows 密码管理器，基于 [KDBX](https://keepass.info/) 加密存储，浏览器界面浅色风格，仅监听 `127.0.0.1`。

- **作者**：Sangy
- **版本**：2.1.0
- **许可证**：MIT（见 [LICENSE](LICENSE)）
- **定位**：本机个人使用，便于后续以 GitHub 项目持续维护，并为将来的插件形态预留清晰的模块边界

## 功能

- 主密码解锁 / 创建 KDBX 数据库，30 分钟无活动自动锁定
- 记录的新增、编辑、删除、分类管理、搜索、复制账号与密码
- 批量导入 `.xlsx` / `.csv` / `.txt`（最多 500 条，按「网站名称 + 登录账号」去重，预览后确认导入）
- 一键下载 Excel 导入模板
- 每次修改前自动备份数据库到 `backup/`
- 写操作 CSRF + Origin 校验，HttpOnly Cookie，安全响应头

## 快速开始（Windows）

需要 Python 3.10+（当前开发环境为 Python 3.13）。

```powershell
cd D:\PasswordVault
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

浏览器打开 <http://127.0.0.1:8765>，首次解锁时输入主密码会创建 `data\passwords.kdbx`。按 `Ctrl+C` 停止服务。

> 如果已存在旧的 `.venv`，只需激活后执行 `python -m pip install -r requirements.txt`（注意：`openpyxl` 是使用 Excel 导入/模板功能所必需的依赖）。

## 项目结构

拆分遵循「够用就好」原则：核心能力按职责分 5 个模块，不引入 Web 框架和多余抽象层。

```text
PasswordVault/
├── main.py                  # 启动入口（python main.py）
├── pyproject.toml           # 项目元数据（作者 Sangy）与依赖声明
├── requirements.txt         # Windows 本地快速安装依赖
├── README.md                # 项目说明
├── SECURITY.md              # 安全边界与提交前检查
├── LICENSE                  # MIT，Copyright (c) 2026 Sangy
├── .gitignore               # 忽略密码库、备份、明文导入文件、虚拟环境等
├── vault/                   # 核心包（将来插件化可直接复用）
│   ├── __init__.py          # 作者与版本信息
│   ├── config.py            # 路径、端口、超时等配置（支持环境变量覆盖）
│   ├── storage.py           # KDBX 读写、备份、条目与分类操作
│   ├── session.py           # 内存会话、Cookie / CSRF / Origin 校验、自动锁定
│   ├── importer.py          # xlsx / csv / txt 解析、去重、Excel 模板生成
│   ├── server.py            # 本机 HTTP 服务与 API 路由（传输适配层）
│   └── web/index.html       # 前端页面与交互脚本
├── tests/                   # 冒烟与单元测试（使用临时目录，不触碰真实密码库）
├── data/                    # 本地密码库（.gitignore，绝不提交）
└── backup/                  # 修改前自动备份（.gitignore，绝不提交）
```

### 分层说明

| 层 | 文件 | 职责 |
|---|---|---|
| 存储层 | `vault/storage.py` | 只处理 KDBX 加解密、备份与记录增删改查，不依赖 HTTP |
| 会话层 | `vault/session.py` | 只处理内存会话、令牌、空闲超时与认证校验 |
| 导入层 | `vault/importer.py` | 纯函数式解析与模板生成 |
| 传输层 | `vault/server.py` | 标准库 `http.server`，把上述能力暴露为本机 API |
| 界面层 | `vault/web/index.html` | 静态页面，无外部 CDN 依赖 |

## 环境变量（可选）

用于测试或嵌入其他宿主程序，默认无需设置：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PASSWORDVAULT_DATA_DIR` | `./data` | 密码库所在目录 |
| `PASSWORDVAULT_BACKUP_DIR` | `./backup` | 自动备份目录 |
| `PASSWORDVAULT_HOST` | `127.0.0.1` | 监听地址，建议保持回环地址 |
| `PASSWORDVAULT_PORT` | `8765` | 监听端口 |

## 本地开发

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests -v
```

运行测试会使用系统临时目录作为数据与备份目录，不会读写真实的 `data/passwords.kdbx` 或 `backup/`。

Git 初始化示例：

```powershell
git init
git add .
git status          # 确认没有 .kdbx / backup / .venv 等敏感文件
git commit -m "Initial commit"
```

## 安全提示

1. 本项目仅绑定 `127.0.0.1`，不要改成 `0.0.0.0` 或暴露到公网。
2. 主密码丢失通常无法恢复 KDBX 内容；请使用独立、强且可记住的主密码。
3. 首次导入真实密码前，先用虚构数据测试并完成一次备份恢复演练。
4. `.gitignore` 已排除 `data/`、`backup/`、`*.kdbx` 及常见明文导入文件，提交前请仍用 `git status` 复核。
5. 更多细节见 [SECURITY.md](SECURITY.md)。

## 后续插件化思路

当前保持「本地独立运行」形态，不做提前抽象。由于 `vault/storage.py` 与 `vault/session.py` 不依赖 HTTP，未来做插件时可按下列路径演进，无需重写核心逻辑：

- 浏览器扩展场景：把 `vault/server.py` 替换为 Chrome/Edge Native Messaging 宿主，直接调用 `VaultStore` / `SessionManager`。
- 桌面插件 / 宿主集成场景：通过 `vault/server.py` 的本机 API 或包接口提供解锁与读取能力，宿主负责调用与鉴权。
- 扩展前需补齐：宿主授权边界、剪贴板自动清理、插件权限声明与更细粒度的访问控制。

## 维护约定

- 保持标准库 + `pykeepass` + `openpyxl` 的最小依赖，不引入重量级框架。
- 涉及密码库读写的改动必须配套测试，并确认不会覆盖或破坏已有 KDBX。
- 版本号与作者信息在 `pyproject.toml`、`vault/__init__.py` 和 `README.md` 保持一致。
