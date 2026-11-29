# 版本与资料追溯

## 当前目录

自 2026-11-29 起，`F:\CLASSES\SE` 同时是项目根目录和 Git 工作目录，远程仓库仍为 [NationalCenterU2026_SE_LAB](https://github.com/FluxionLight/NationalCenterU2026_SE_LAB)。目录按代码、测试、设计和文档组织，历史提交不改写。

## 需求来源

[需求说明](requirements.md)继续沿用 REQ 编号和 INT、REV、EXT 来源编号。原始访谈、补充沟通、首次生成及审查记录保存在[统一整理前的原始沟通文件](https://github.com/FluxionLight/NationalCenterU2026_SE_LAB/blob/dc582b768e56f5433feda1f31120529c6c94b758/chat.txt)，可按来源编号追溯。

资金核查来源 EXT-ALIPAY-01 至 07 见[接口核查](alipay-integration.md)及 `evidence/`。

## 历史基线

| 基线 | 完整提交编号 |
| --- | --- |
| `lab1-ai-draft` | `9b636e2425b6a03f89e00695db585b9e0c0f7a2d` |
| `lab1-final` | `439cb1cd201aeca085b562b7359208fcb59104e2` |
| 首轮实现 | `bd67da9f46d26f45d825a7d5a865e2574de0dbcc` |
| 本地测试与构建基线 | `79bb4cc664b10e1a6802c57fc5e221342d9f88ac` |
| 小荷包核查后、目录整理前 | `dc582b768e56f5433feda1f31120529c6c94b758` |

标签保持原有指向。查看历史时不需要移动标签或覆盖当前代码，例如：

```powershell
git show lab1-final:requirements.md
git show dc582b768e56f5433feda1f31120529c6c94b758:chat.txt
git log --all --oneline
```

## 本次清理

- 以最新实现作为唯一代码来源，代码及构建配置从原 `LAB3/code` 移到根目录。
- 以最新实现对应的六张 UML 作为唯一设计图来源，统一到 `docs/uml/`。
- 旧课程 PDF、旧提交 ZIP、安卓静态画板与重复实验目录从当前目录移除，原已提交版本仍可从 Git 历史找回。
- 临时脚本、下载工具、虚拟环境、中间截图、旧构建缓存及重复输出清除。
- 与记账项目无关的 C++ 代码风格练习按用户明确要求直接删除，不另外归档。

旧实验仓库的提交均已包含在统一仓库历史中，移除独立工作副本不会改写这些提交。当前架构以 `backend/shared_ledger/` 和 `frontend/` 为准，历史安卓方案不作为现行实现说明。

## 前后端目录拆分

按用户要求，前端页面、样式与脚本单独维护在 `frontend/`，后端服务、测试与性能工具集中在 `backend/`。根目录 `run.py` 和 `启动.cmd` 提供统一启动入口。打包配置在构建阶段加入前端资源，已安装版本和便携版本继续独立运行。原有 Git 提交和固定标签保持不变。

## 报告与审阅记录

报告以 Markdown 保存，AI 初稿对应 `02fc59e`。随后保留报告的人工修改，再根据代码已完成人工审阅的情况更新文档，并参考用户的笔记语风改写正文。
