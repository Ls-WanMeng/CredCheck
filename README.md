# credcheck

一条命令查完各家 AI / 云平台的余额，不用挨个登控制台。

纯标准库实现（`dependencies = []`，只靠 `urllib` 发请求），没有第三方依赖，装完就能用。

## 能干什么

- 一次运行把几家的余额并排打出来：余额、赠金 / 充值拆分、本月消费、卡券、资源包，接口给什么就列什么
- 没配过凭据的平台，第一次跑会自动引导：输凭据 → 在线验证 → 存本地
- 支持多选：`credcheck start` 空格打勾、回车一次性查完
- 支持 `--json`，方便喂给脚本或面板

支持的平台：

| 平台 | 命令里的名字 | 需要什么凭据 | 去哪申请 |
| --- | --- | --- | --- |
| 千问 / 阿里云 | `qwen` | 阿里云 AccessKey（RAM 用户，`bss:*` 只读权限） | https://ram.console.aliyun.com/manage/ak |
| DeepSeek | `deepseek` | 开放平台 API Key | https://platform.deepseek.com/api_keys |
| Kimi（Moonshot） | `kimi` | 开放平台 API Key | https://platform.moonshot.cn/console/api-keys |
| 硅基流动 | `siliconflow` | API Key | https://cloud.siliconflow.cn/account/ak |
| 阶跃星辰 | `stepfun` | API Key | https://platform.stepfun.com/interface-key |
| MiniMax | `minimax` | 按量 Admin Key、订阅 Key（都可不填，填了哪个就查哪个） | https://platform.minimaxi.com/user-center/basic-information |
| OpenRouter | `openrouter` | Management API Key | https://openrouter.ai/settings/keys |
| Novita AI | `novita` | API Key | https://novita.ai/settings/key-management |
| 中国电信 · 天翼AI开放平台 | `teleai` | 控制台登录后的整条 cookie（浏览器 F12 复制） | https://console.teleai.com.cn |

几个容易踩的坑：

- `qwen` 要的是阿里云 AccessKey，不是百炼控制台那个 `sk-` 开头的 API Key
- `openrouter` 要 Management Key，不是平时调用模型用的 `sk-or-...`
- `kimi` 国内站和国际站的 Key 不通用，`siliconflow` 的 `.cn` / `.com` 同理
- `minimax` 按量余额和套餐余量是两套接口、两把钥匙，可以只填一个

## 安装

要求：Python ≥ 3.12（推荐 3.13 及以上），外加 curl；别的都交给脚本。低于 3.13 时装的时候会问一句版本不匹配要不要继续。

Linux / macOS / Termux，以及 Windows 的 Git Bash，一条命令：

```sh
curl -LsSf https://raw.githubusercontent.com/Ls-WanMeng/CredCheck/main/install.sh | sh
```

`install.sh` 就在仓库根目录，它自己去 GitHub Release 里挑安装包：**优先 `.whl`，没有 wheel 才退回 `.tar.gz`**。装的时候按 `uv tool` → `pipx` → `pip --user` 的顺序挑第一个能用的，全程不用 sudo——配置写在包目录里，装进只读的系统目录会写不进去。

已经 clone 过就直接 `sh install.sh`；想装指定的包，`sh install.sh <路径或链接>` 也可以（这时不去查 Release）。

Windows PowerShell 里没有 `sh`，两条路：用 Git Bash 跑上面那条；或者自己下 Release 里的 `.whl`，然后 `pip install credcheck-0.1.0-py3-none-any.whl`。

装完验证一下：

```bash
credcheck --help
```

升级、卸载：

```bash
credcheck update                # 查最新版，有就重装（内部跑的就是 install.sh）
curl -LsSf https://raw.githubusercontent.com/Ls-WanMeng/CredCheck/main/install.sh | sh   # 也可以直接重跑安装脚本
pip uninstall credcheck         # 卸载
uv tool uninstall credcheck     # 用 uv tool 装的用这条卸
```

`credcheck update` 会下载仓库根目录的 `install.sh` 并执行，把最新的安装包交给它；本机没有 `sh`（比如原生 PowerShell）或者脚本取不到时，退回 `pip` / `uv pip` 直接装。仓库地址写在 `src/credcheck/update.py` 顶上的 `REPO` 常量里，没填时它只提示一句「还没填仓库地址」，不影响查余额。

## 怎么用

```bash
credcheck                 # 查上次查过的平台；第一次没记录就查所有已配好的
credcheck all             # 所有已配好凭据的平台（同 -a）
credcheck deepseek        # 只查一个
credcheck start           # 多选清单：空格选中/取消，↑↓ 移动，回车开查，q 退出
credcheck --json          # JSON 输出
credcheck update          # 查有没有新版，有就就地重装
credcheck deepseek --reset  # 忘掉这个平台存过的凭据，重新录入
```

第一次跑某个平台会走引导：问凭据 → 在线验证 → 问一句备注（比如「学生号」，可留空）→ 问要不要存。验证不过会给出大概是哪儿的问题（Key 无效、RAM 缺权限、额度用完、国内站/国际站用错之类），连续三次不过就退出，不会写脏数据。

配置管理：

```bash
credcheck config --edit        # 用 VISUAL/EDITOR 打开 accounts.yaml，存完回车会打印一遍现状核对
credcheck config               # 看参数说明
credcheck config --import 备份.yaml    # 逐平台校验后合并进 accounts.yaml
credcheck config --export D:\备份目录   # 把 accounts.yaml 原样导出一份
```

`--edit` 在 Windows 上找不到终端编辑器时，会直接用系统关联的程序打开文件。

## 自己编译

需要 hatch（`pipx install hatch`，或者 `pip install --user hatch`），在项目根目录：

```bash
hatch build     # 产物在 dist/：credcheck-0.1.0.tar.gz / credcheck-0.1.0-py3-none-any.whl
```

不想打包，改完源码直接跑：

```bash
pip install -e .    # 可编辑安装，之后改代码立刻生效
credcheck --help
```

装本地这份产物验证：

```bash
pip install --force-reinstall dist/credcheck-0.1.0-py3-none-any.whl
```

打包时不会带上本地的 `CredCheck-config/`（`pyproject.toml` 里 `tool.hatch.build.exclude` 排掉了），所以别把凭据打进安装包。

## 发 Release

`hatch build` 出来的两个都传上去：`credcheck-0.1.0-py3-none-any.whl` 和 `credcheck-0.1.0.tar.gz`。**优先 wheel**，脚本装的就是它；`.tar.gz` 是源码包，只在没有 wheel 时才拿去现场构建。资产名不用背，`install.sh` 和 `credcheck update` 都按扩展名从 API 里挑，多传几个别的附件也不影响。

顺带两件事：

- 仓库根目录的 `install.sh` 必须在，一键安装和 `credcheck update` 都靠它；它得是 LF 换行，在 Windows 上改别存成 CRLF
- 发版前确认 `src/credcheck/update.py` 里的 `REPO` 和仓库实际地址一致

## 配置文件

配置跟着包走，放在包目录下的 `CredCheck-config/`，具体路径 `credcheck --help` 最后一行会打印出来：

- `accounts.yaml` —— 各平台凭据，权限 600，录入凭据时自动生成
- `messages.yaml` —— 所有界面文案，想改措辞直接改，删掉就恢复内置默认
- `state.yaml` —— 上次查了哪些平台

这三个文件打包时都不带，换台机器首次运行会自己重建。也可以手动编辑 `accounts.yaml`，格式就是 `平台名:` 下面挂 `key: value`。

## 注意

凭据只写在自己机器的 `accounts.yaml` 里，查询时直接发给对应平台的官方接口，不经第三方。但那份文件（以及 `--export` 出来的备份）别提交到仓库、别发给别人。
