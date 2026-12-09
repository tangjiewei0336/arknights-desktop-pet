# 动作脚本（.policy）

把脚本保存为 UTF-8 编码的 `.policy` 文件，在桌宠右键菜单选择「执行动作策略…」载入。策略调用的是完整动作，由桌宠处理接近、骨骼约束、等待动作完成和鼠标中断。

```python
attempt(high_five(), otherwise=nod(duration_s=0.6, intensity=0.55))
```

有可击掌的搭档时执行击掌。搭档缺席或站位不足时改为点头。

| 查阅 | 内容 |
| --- | --- |
| [文件格式](../format.md) | 文件限制、角色绑定、校验和执行结果。 |
| [控制流程](../flow.md) | 顺序执行、`attempt`、分支、有限循环和等待。 |
| [判断条件](../conditions.md) | 动作能否启动、掉落物状态，以及条件组合。 |
| [完整动作索引](../index.md#动作索引) | 六个动作的可用参数、启动要求和完成条件。 |

[双人互动示例](../../examples/interaction.policy) · [点头循环示例](../../examples/nod-loop.policy)
