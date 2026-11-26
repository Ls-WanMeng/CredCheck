# credcheck

终端查看各平台 AI 账号余额，只用标准库，构建走 hatch。

## 跑起来

本机已装 hatch，在第一层目录里：

    hatch run credcheck            # 查上次查过的平台
    hatch run credcheck all        # 查所有已导入的平台（同 -a）
    hatch run credcheck start      # 多选清单，空格选中、回车开查
    hatch run credcheck config --edit

不用 hatch 也行，装了就能直接调：

    hatch build
    pip install dist/credcheck-0.1.0-py3-none-any.whl
    credcheck --help

## 支持的平台

qwen、deepseek、kimi、siliconflow、stepfun、minimax、openrouter、novita

## 配置文件

运行时在包的 CredCheck-config/ 目录里生成，全是 yaml：

- accounts.yaml —— 各平台凭据
- messages.yaml —— 界面文案
- state.yaml —— 上次查过哪些平台

打包时这三个都不带（见 pyproject.toml 的 tool.hatch.build），装到新机器首次运行会自己重建。
