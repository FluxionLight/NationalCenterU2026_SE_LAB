# UML 设计图

本目录只维护与当前程序对应的一套设计图，PNG 与同名 PlantUML 源文件配对。

| 名称 | 类型 | 源文件 |
| --- | --- | --- |
| 类图 | 结构图 | `class-diagram.puml` |
| 组件图 | 结构图 | `component-diagram.puml` |
| 记录状态图 | 行为图 | `entry-state.puml` |
| 已结算记录单次授权更正 | 序列图 | `correction-sequence.puml` |
| 邀请生成与接受 | 序列图 | `invitation-sequence.puml` |
| 成员退出与管理员接任 | 序列图 | `member-exit-sequence.puml` |

在项目根目录执行：

```powershell
python tools/render_uml.py C:/tools/plantuml.jar
```

需要 Java 和从 [PlantUML 官方发布页](https://github.com/plantuml/plantuml/releases)取得的 JAR，某些图的布局还需要本机 Graphviz。下载工具不存入仓库。资金适配器的虚线表示接入规划，当前实现尚未调用支付宝资金接口。
