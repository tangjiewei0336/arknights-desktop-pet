# 底层动画（Python）

这一组接口由桌宠源码调用，作用于当前帧的骨架、角色位置或接触约束。它们的参数里会出现具体骨架侧别、Qt 坐标和帧间隔。供 `.policy` 脚本使用的完整动作见[动作脚本](../policy/index.md)。

| 分类 | 函数 | 操作范围 |
| --- | --- | --- |
| [骨骼姿势](pose.md) | [`rotate_joint`](pose.md#rotate_joint)、[`rotate_leg`](pose.md#rotate_leg)、[`aim_hand`](pose.md#aim_hand)、[`crouch`](pose.md#crouch) | 一条局部骨骼链，或骨盆与两条腿。 |
| [步态与帧更新](motion.md) | [`walk`](motion.md#walk)、[`walk_phase`](motion.md#walk_phase)、[`set_walk_phase`](motion.md#set_walk_phase)、[`step_grounded`](motion.md#step_grounded)、[`step`](motion.md#step)、[`support`](motion.md#support) | Spine 基础姿势、步态相位和落地支撑。 |
| [锚点与接触](contacts.md) | [`world_anchor`](contacts.md#world_anchor)、[抓点与命中](contacts.md#grip-points)、[`reach_hand`](contacts.md#reach_hand)、[`Attachment.solve`](contacts.md#attachment-solve) | 锚点坐标、单臂 IK 和跟随方的接触位移。 |

## 参数单位与坐标 { #coordinates }

| 参数 | 单位或坐标系 | 用法 |
| --- | --- | --- |
| `dt`、`duration`、`arrival_duration` | 秒 | `dt` 是本帧增量。`duration` 是整段手势的时长。 |
| `phase`、`turn`、`weight` | 无量纲 | 相位与混合权重通常使用 `0` 到 `1`。舞蹈的 `beats` 以拍计，可以跨越多个周期。 |
| `degrees`、`thigh`、`shin`、`shoe` | 度 | 局部旋转 API 的正值为骨骼画面中的顺时针。 |
| `angle`、`tilt` | 弧度 | 桌面的倾角转成骨骼局部倾角通常用 `pet.angle * pet.facing`。 |
| `side` | 骨骼侧索引 | 范围为 `0` 或 `1`。手侧取自 `ROSTER[rig.name].hand_sides`，镜像时索引保持原值。 |
| `Rig.aim_hand` 的 `target` | 骨骼局部逻辑像素 | 以骨骼根节点为原点，含角色比例，横向向右、纵向向下。 |
| `world_anchor` 的返回值、`reach_hand` 的 `target` | 全局桌面逻辑像素 | 与 `pet.root` 同坐标系。副屏坐标可以为负。 |
| `Amiya.pick_grip` 的 `local` | 窗体局部逻辑像素 | 来自 `event.position()`，原点在桌宠窗体左上角。 |
| `device_ratio` | 物理像素／逻辑像素 | 输入 `devicePixelRatioF()`。它影响帧缓冲分辨率。角色体型由 `factor` 控制。 |

用 `pet.basis().map(p)` 把骨骼点 `p` 转到角色当前的镜像和旋转方向。加 `pet.root` 得桌面点，加 `pet.origin` 得窗体局部点。需要把桌面点交给单手 IK 时，可直接使用 [`reach_hand`](contacts.md#reach_hand)。

## 一帧内如何组合

现有动作通常先采样 Spine 基础姿势，再应用局部修正，根据支撑和锚点更新桌面位置，最后绘制。动作时长、收势、通道冲突和中断由调用方管理。下蹲会写骨盆和两腿，下蹲后的锚点位置应重新读取。

[Python 类与继承](../classes.md) · [Python 策略执行](../python.md) · [状态机与帧更新顺序](../../状态机.md)
