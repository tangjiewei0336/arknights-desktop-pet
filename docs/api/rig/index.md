# 底层动画（Python）

这些接口供桌宠源码逐帧调用，用来调整骨骼、桌面位置和角色间的接触。阅读参数表时，要区分骨骼局部坐标、窗体局部坐标和桌面全局坐标。只想编写 `.policy` 脚本，可直接查看[完整动作](../policy/index.md)。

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

骨骼局部点 `p` 先经过 `pet.basis().map(p)`，得到包含角色朝向与倾斜的点。再加 `pet.root`，就得到桌面全局坐标；加 `pet.origin`，就得到桌宠窗口内的坐标。要让手掌对准桌面上的点，直接调用 [`reach_hand`](contacts.md#reach_hand)。

## 一帧内如何组合

一帧通常按这个顺序更新：采样 Spine 基础动作，叠加局部骨骼修正，计算地面支撑和接触锚点，最后绘制角色。动作类负责时长、循环、松手和中断。下蹲会改变骨盆和双腿，因此下蹲后要重新读取肩、髋和脚踝等锚点。

[Python 类与继承](../classes.md) · [Python 策略执行](../python.md) · [状态机与帧更新顺序](../../状态机.md)
