# 底层动画（Python）

这一组接口由桌宠源码调用，作用于当前帧的骨架、角色位置或接触约束。它们的参数里会出现具体骨架侧别、Qt 坐标和帧间隔。供 `.policy` 脚本使用的完整动作见[动作脚本](../policy/index.md)。

| 分类 | 函数 | 操作范围 |
| --- | --- | --- |
| [骨骼姿势](pose.md) | [`rotate_joint`](pose.md#rotate_joint)、[`rotate_leg`](pose.md#rotate_leg)、[`aim_hand`](pose.md#aim_hand)、[`crouch`](pose.md#crouch) | 一条局部骨骼链，或骨盆与两条腿。 |
| [步态与帧更新](motion.md) | [`walk`](motion.md#walk)、[`walk_phase`](motion.md#walk_phase)、[`set_walk_phase`](motion.md#set_walk_phase)、[`step`](motion.md#step)、[`support`](motion.md#support) | Spine 基础姿势、步态相位和落地支撑。 |
| [锚点与接触](contacts.md) | [`world_anchor`](contacts.md#world_anchor)、[`reach_hand`](contacts.md#reach_hand)、[`Attachment.solve`](contacts.md#attachment-solve) | 锚点坐标、单臂 IK 和跟随方的接触位移。 |

## 一帧内如何组合

现有动作通常先采样 Spine 基础姿势，再应用局部修正，根据支撑和锚点更新桌面位置，最后绘制。动作时长、收势、通道冲突和中断由调用方管理。下蹲会写骨盆和两腿，下蹲后的锚点位置应重新读取。

[Python 策略执行](../python.md) · [状态机与帧更新顺序](../../状态机.md)
