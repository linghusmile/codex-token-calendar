# Codex 用量日历

一款适用于 Linux 桌面的本地 Codex 用量日历。按天查看 token 总量、缓存命中率和分时用量，支持托盘与后台自动统计。

![月历界面，全部为模拟数据](demo.png)

## 快速开始

使用 Python 3.14、PySide6（Qt Widgets、Qt SVG）、systemd 用户服务和 XDG 桌面工具。安装脚本使用系统 Python。先在项目根目录运行测试和安装脚本，无需管理员权限。

```bash
/usr/bin/python3 -B -m unittest -v
bash install.sh
```

在 Ubuntu 应用菜单搜索 **Codex 用量日历**，也可以双击桌面图标或在顶栏托盘菜单中打开。关闭日历窗口或退出托盘后，独立的统计服务仍会运行。登录后自动启动，离线期间生成的日志会在下次启动时补读。

- 顶部依次显示今天的用量、正在查看的月份总量和活跃天数。小柱图分别按小时、按日显示变化。
- 日期的底色反映当月非零用量的排名。圆点标出今天，边框标出选中日期。浅灰表示没有用量记录，淡色日期表示未来。
- 点击日期可查看输入、缓存命中、输出、推理、会话数和小时分布。悬停在日期或柱形上可查看精确数值。
- 点击月份标题跳转，或用左右按钮翻月。键盘支持方向键、Page Up、Page Down、Home（今天）、Ctrl+R（同步）和 Ctrl+W（关闭）。

## 统计范围

每 15 秒扫描本机 Codex 目录下的 sessions 和 archived_sessions，支持 JSONL 和 Zstandard 压缩的 JSONL。默认目录为 ~/.codex，如果用户服务环境中设置了 CODEX_HOME，则使用该位置。按每条用量事件的北京时间归入对应日期和小时。首次运行读取历史记录，之后增量读取。不会上传信息，也不监听网络端口。

总量取自 token_count 的 total_tokens，包含缓存输入和推理输出。分支会话的第一条记录使用 last_token_usage，后续按累计增量计算，跳过累计量不变的事件。日历没有计入其他设备上未同步到本机的用量，不能据此推算费用或剩余额度。

## 隐私

预览图由 `python3 -B demo.py` 使用固定的模拟数据生成。测试使用临时目录，无需个人账号或真实会话。仓库仅收录源码、说明、图标和模拟预览。

统计程序只需要会话日志，无需登录、提供密钥或读取账号配置。按文件名生成 SHA-256 摘要用于去重，本机索引保存摘要、文件状态、读取位置、时间、计数及分时合计，不保存原始文件名、账号名、账号 ID、工作目录或对话内容。摘要可用于关联同一份日志，实际用量也能反映活动时间，请勿分享个人用量索引、原始日志或真实截图。

日志被清理后，已统计的历史会保留。若需彻底重建，先停止服务，把 ~/.local/share/codex-token-calendar/usage.json 移到备份位置，再启动服务。已删除的原始日志无法重建。

## 管理

已在 Ubuntu 26.04、Python 3.14、PySide6 6.10 上测试。

```bash
# 查看状态或手动同步
systemctl --user status codex-token-calendar.service
systemctl --user reload-or-restart codex-token-calendar.service

# 停止并关闭统计服务自启
systemctl --user disable --now codex-token-calendar.service

# 恢复统计服务和自启
systemctl --user enable --now codex-token-calendar.service
```

若需停用托盘自启，可在“启动应用程序”中关闭 Codex 用量日历。再次从应用菜单打开，或主动点击同步时，日历会尝试启动已停止的服务。

源代码与已安装程序彼此独立。修改代码后，在本目录运行以下命令。更新界面后从托盘选择退出，再从应用菜单打开。

```bash
/usr/bin/python3 -B -m unittest -v
bash install.sh
```

安装脚本将程序放在 ~/.local/lib/codex-token-calendar，应用入口放在 ~/.local/share/applications，托盘自启入口放在 ~/.config/autostart，服务配置放在 ~/.config/systemd/user。卸载时先禁用服务并退出托盘，再移除这些目录下的同名程序、桌面入口和服务文件，执行 systemctl --user daemon-reload。按需保留用量索引。
