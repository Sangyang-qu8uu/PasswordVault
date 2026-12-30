# PasswordVault

本地 Windows 密码管理器，基于 [KDBX](https://keepass.info/) 加密存储，浏览器界面浅色风格，仅监听 `127.0.0.1`。

- **作者**：Sangy
- **版本**：1.0.0
- **许可证**：MIT（见 [LICENSE](LICENSE)）
- **定位**：本机个人使用；**普通使用者无需懂开发即可安装使用**，同时以 GitHub 项目持续维护，并为将来的插件形态预留清晰的模块边界

---

## 给使用者（不懂开发也能用）

只需要两步：

1. 解压后双击 **`install_windows.bat`**，按提示等它显示「安装完成」（首次会自动准备运行环境，约 1 分钟；提示缺少 Python 时按窗口指引安装即可）。
2. 按 **`Ctrl+Alt+P`**（若被占用会自动换键，以托盘提示为准）或双击桌面 **PasswordVault** 图标，输入自己设定的主密码即可开始使用。

安装后开机自动在后台运行，不必再打开任何脚本。右键屏幕右下角托盘图标可以「打开密码库 / 立即锁定 / 使用说明 / 退出」。

**完整教程、备份恢复、换电脑、报错处理请看：[使用说明.md](使用说明.md)**

| 文件 | 什么时候用 |
|---|---|
| `install_windows.bat` | 第一次安装，或换电脑 / 更新版本后重新配置 |
| `start_windows.bat` | 只是临时启动一次，不设置开机自启 |
| `uninstall_windows.bat` | 卸载快捷方式（**不删密码库和备份**） |
| `使用说明.md` | 日常操作、主密码、备份恢复与常见问题 |

> 密码库文件在 `data\passwords.kdbx`，每次修改前的自动备份在 `backup\`，两者都只存在本机，不会随 GitHub 代码上传。

---

## 功能

- 主密码解锁 / 创建 KDBX 数据库，30 分钟无活动自动锁定
- 记录的新增、编辑、删除、分类管理、搜索、复制账号与密码
- 批量导入 `.xlsx` / `.csv` / `.txt`（最多 500 条，按「网站名称 + 登录账号」去重，预览后确认导入）
- 一键下载 Excel 导入模板
- 每次修改前自动备份数据库到 `backup/`
- Windows 托盘常驻、开机自启、全局热键 `Ctrl+Alt+P` 唤起独立窗口（被占用时自动回退 `Ctrl+Alt+V` / `Ctrl+Shift+P`）
- 写操作 CSRF + Origin 校验，HttpOnly Cookie，安全响应头

---

## 给开发者 / 维护者

### 项目结构

拆分遵循「够用就好」原则：核心能力按职责分 6 个模块，不引入 Web 框架和多余抽象层。

```text
PasswordVault/
├── main.py                  # 启动入口（默认托盘常驻，--open 打开窗口，--console 纯控制台）
├── install_windows.bat      # 一键安装：自动检测 Python、建环境、装依赖、创建快捷方式
├── start_windows.bat        # 一键启动（不安装开机自启）
├── uninstall_windows.bat    # 卸载快捷方式
├── 使用说明.md              # 面向普通使用者的操作与常见问题
├── pyproject.toml           # 项目元数据（作者 Sangy）与依赖声明
├── requirements.txt         # Windows 本地快速安装依赖
├── README.md                # 项目说明
├── SECURITY.md              # 安全边界与提交前检查
├── LICENSE                  # MIT，Copyright (c) 2026 Sangy
├── .gitignore               # 忽略密码库、备份、明文导入文件、虚拟环境等
├── .github/workflows/       # release.yml：打 tag 自动测试、校验、打包并发布 Release
├── vault/                   # 核心包（将来插件化可直接复用）
│   ├── __init__.py          # 作者与版本信息
│   ├── config.py            # 路径、端口、超时等配置（支持环境变量覆盖）
│   ├── storage.py           # KDBX 读写、备份、条目与分类操作
│   ├── session.py           # 内存会话、Cookie / CSRF / Origin 校验、自动锁定
│   ├── importer.py          # xlsx / csv / txt 解析、去重、Excel 模板生成
│   ├── server.py            # 本机 HTTP 服务与 API 路由（传输适配层）
│   ├── tray.py              # Windows 托盘常驻、全局热键与 Edge 独立窗口唤起
│   └── web/                 # index.html 前端页面与 vault.ico 图标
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
| 桌面层 | `vault/tray.py` | 托盘图标、开机常驻入口、Win32 全局热键与 Edge 独立窗口唤起 |
| 界面层 | `vault/web/index.html` | 静态页面，无外部 CDN 依赖 |

### 本地开发与测试

需要 Python 3.10+（当前开发环境为 Python 3.13）。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py --console

# 运行测试（使用系统临时目录，不读写真实密码库与备份）
python -m unittest discover -s tests -v
```

Git 初始化示例：

```powershell
git init
git add .
git status          # 确认没有 .kdbx / backup / .venv / 明文导入文件
git commit -m "Initial commit"
```

### 环境变量（可选）

用于测试或嵌入其他宿主程序，默认无需设置：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PASSWORDVAULT_DATA_DIR` | `./data` | 密码库所在目录 |
| `PASSWORDVAULT_BACKUP_DIR` | `./backup` | 自动备份目录 |
| `PASSWORDVAULT_HOST` | `127.0.0.1` | 监听地址，建议保持回环地址 |
| `PASSWORDVAULT_PORT` | `8765` | 监听端口 |

### 发布新版本（GitHub Releases）

采用「源码 + 一键脚本」发布，不做 EXE 打包（避免未签名 EXE 触发 SmartScreen / 杀软误报，也免维护构建链）。`.github/workflows/release.yml` 已把发布流程自动化：

1. 同步版本号：`pyproject.toml`、`vault/__init__.py`、`README.md`。
2. 运行 `python -m unittest discover -s tests -v`，确认全部通过。
3. 提交并打标签推送：
   ```powershell
   git tag vX.Y.Z
   git push origin main --tags
   ```
4. 工作流在 Windows Runner 上自动完成：安装依赖并跑测试 → **敏感文件闸门**（发现 `data/`、`backup/`、`*.kdbx`、`*.csv`、`*.xlsx` 被跟踪即终止）→ 仅用 `git ls-files` 打包 `PasswordVault-vX.Y.Z-win64.zip` → 生成 `SHA256SUMS.txt` → 创建 GitHub Release 并附上压缩包与校验值、自动生成更新日志。

也可在 GitHub 的 Actions 页面手动触发「发布版本」并填写版本标签（如 `v1.0.0`），用于构建验证或补发 Release。使用者升级时只需解压覆盖程序文件、保留 `data` 与 `backup`，再重跑一次 `install_windows.bat`。

---

## 安全提示

1. 本项目仅绑定 `127.0.0.1`，不要改成 `0.0.0.0` 或暴露到公网。
2. 主密码丢失通常无法恢复 KDBX 内容；请使用独立、强且可记住的主密码。
3. 首次导入真实密码前，先用虚构数据测试并完成一次备份恢复演练。
4. `.gitignore` 已排除 `data/`、`backup/`、`*.kdbx` 及常见明文导入文件，提交前请仍用 `git status` 复核。
5. 托盘常驻只表示服务在后台等待主密码，**解锁状态仍会在 30 分钟后自动锁定**，主密码不落盘。
6. 更多细节见 [SECURITY.md](SECURITY.md)。

## 后续插件化思路

当前保持「本地独立运行」形态，不做提前抽象。由于 `vault/storage.py` 与 `vault/session.py` 不依赖 HTTP，未来做插件时可按下列路径演进，无需重写核心逻辑：

- 浏览器扩展场景：把 `vault/server.py` 替换为 Chrome/Edge Native Messaging 宿主，直接调用 `VaultStore` / `SessionManager`。
- 桌面插件 / 宿主集成场景：通过 `vault/server.py` 的本机 API 或包接口提供解锁与读取能力，宿主负责调用与鉴权。
- 扩展前需补齐：宿主授权边界、剪贴板自动清理、插件权限声明与更细粒度的访问控制。

## 维护约定

- 保持标准库 + `pykeepass` + `openpyxl` + `pystray`/`Pillow` 的最小依赖，不引入重量级框架。
- 涉及密码库读写的改动必须配套测试，并确认不会覆盖或破坏已有 KDBX。
- 面向使用者的 bat 脚本与说明文档保持全中文，出错时给出可执行的下一步提示，不闪退。
- 版本号与作者信息在 `pyproject.toml`、`vault/__init__.py` 和 `README.md` 保持一致。
