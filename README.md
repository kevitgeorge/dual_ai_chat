"""
项目说明
========

Dual AI Chat · Intel macOS (x86_64) 桌面应用
DeepSeek × MiniMax 双 AI 并行/接力对话，流式输出，多轮上下文，历史持久化。

目录结构
--------
dual_ai_chat/
├── README.md
├── .gitignore
├── .github/
│   └── workflows/
│       └── build-macos.yml      GitHub Actions 云端编译（macOS-13 x86_64）
├── requirements.txt            依赖说明（实际零外部依赖）
├── build_macos.sh              在 Intel Mac 上一键本地编译为 .app
├── src/
│   ├── main.py                 入口
│   └── dual_ai_chat/
│       ├── __init__.py
│       ├── config.py           配置（~/.dual_ai_config.json，权限 0600）
│       ├── api_client.py       OpenAI 兼容协议 + SSE 流式
│       ├── history.py          SQLite 历史持久化
│       └── gui.py              Tkinter GUI
└── tests/
    └── smoke_test.py           不需要 GUI 的冒烟测试

──────────────────────────────────────────────────────
方式 A · GitHub Actions 云端编译（推荐 · 无需本地环境）
──────────────────────────────────────────────────────
1. 在 GitHub 网页新建仓库 kevitgeorge/dual_ai_chat
2. 把本目录所有文件 push 上去：
     git init && git add . && git commit -m "init"
     git branch -M main
     git remote add origin git@github.com:kevitgeorge/dual_ai_chat.git
     git push -u origin main
3. 打开 GitHub → Actions → "Build macOS App" → Run workflow
4. 等 ~5 分钟，下载 artifact:  DualAIChat-app
   解压得到 DualAIChat.app，拖进 Applications 即可
5. （可选）打 tag 自动发 Release：
     git tag v1.0.0 && git push --tags
   .app 会自动附在 Release 页面下载

──────────────────────────────────────────────────────
方式 B · 本地编译
──────────────────────────────────────────────────────
1) 准备 Python（任选其一）
   a) python.org 官方安装包（自带 Tcl/Tk，稳定 SSL）
   b) Homebrew:    brew install python-tk@3.11

2) 启动
   cd dual_ai_chat/src
   python3 main.py

3) 打包 .app
   cd dual_ai_chat
   ./build_macos.sh
   # 产物:  dist/DualAIChat.app，双击即可运行

4) 跑冒烟测试
   cd dual_ai_chat/src
   python3 ../tests/smoke_test.py

API 配置（首次进「设置」填）
---------------------------
  AI A · DeepSeek
    Base URL:  https://api.deepseek.com/v1
    API Key:   sk-...
    Model:     deepseek-chat
  AI B · MiniMax
    Base URL:  https://api.MiniMax.chat/v1
    API Key:   eyJ...
    Model:     MiniMax-Text-01

配置保存在 ~/.dual_ai_config.json，权限 0600。
历史保存在 ~/Library/Application Support/DualAIChat/history.db。

功能一览
--------
顶栏按钮：
  - 模式切换：并行 / 接力 A→B
  - 设置：填 API Key、Base URL、模型名、System Prompt、温度、Max Tokens
  - 历史：浏览/查看/删除/导出历史会话
  - 新会话：开新对话（旧的仍在历史里）
  - 清空面板：仅清屏，不删历史
  - 导出 MD：把当前会话导出为 .md
  - 测试连接：分别 ping 两个 API

多轮上下文：
  - 并行模式：两个 AI 各自维护独立历史，多轮叠加
  - 接力模式：AI A 用并行上下文；AI B 独立评估上下文（看 [原问题, A的回答]）

流式输出：边生成边显示，UI 不卡
可随时按「停止」中断

安全
----
- API Key 仅本地存储，文件权限 0600
- HTTPS，系统证书验证
- 不会上传任何遥测
"""
