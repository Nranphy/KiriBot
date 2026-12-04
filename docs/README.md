# KiriBot 文档导航

Manager、WebUI 和官方模板作为同一个 KiriBot 项目维护，项目共通文档放在本目录，模板专属文档放在对应模板根部的 `docs/` 下。本文是开发者和 Agent 的阅读入口，按文档职责区分现行规则、系统现状、未来需求和决策理由。

| 目录 | 回答的问题 | 阅读入口 |
| --- | --- | --- |
| `standards/` | 开发中长期遵守什么规则？ | [长期规范](standards/README.md) |
| `architecture/` | 系统当前如何工作？ | [当前架构](architecture/README.md) |
| `requirements/` | 准备实现什么，怎样验收？ | [需求索引](requirements/README.md) |
| `decisions/` | 为什么选择这个方案，有什么代价？ | [决策索引](decisions/README.md) |

开始开发时先读[文档约定](standards/documentation.md)和[开发规范](standards/development.md)，再读[项目背景](architecture/project-overview.md)及本次修改涉及的架构文档；修改 Python 时还需读 [Python 代码风格](standards/python-style.md)。实现功能时查阅相关需求，调整重要设计时查阅相关决策及其状态。

需求已确认不代表功能已实现；决策已接受不代表方案已落地。当前实现以架构文档及代码核对，历史记录通过链接追溯。

模板文档入口：[NoneBot2](../templates/nonebot2/docs/README.md)。
