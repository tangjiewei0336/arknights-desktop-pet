# 骨骼姿势

这些方法直接修改 `Rig` 当前帧的骨骼姿势。动作类负责决定何时开始、持续多久、怎样收势，以及多个动作争用同一条骨骼链时谁优先。编写 `.policy` 脚本时，可调用已经封装好的[完整动作](../policy/index.md)。

| 接口 | 写入范围 |
| --- | --- |
| [`Rig.rotate_joint`](#rotate_joint) | 一个语义关节及其子树。 |
| [`Rig.rotate_leg`](#rotate_leg) | 一侧的大腿、小腿和鞋。 |
| [`Rig.aim_hand`](#aim_hand) | 一侧的肩、肘和可见手掌。 |
| [`Rig.crouch`](#crouch) | 骨盆、腰部子树和两条腿。 |
| [`Rig.arm_span`](#arm_span) | 读取手臂长度。 |
| [`Rig.leg_pivot`](#leg_pivot) | 读取腿部髋点。 |

四个姿势修正方法都返回 `None`。默认的 `redraw=True` 会立即绘制。要在同一帧叠加多个修正，可先采样基础动作，再让各次修正使用 `redraw=False`，最后统一调用 `draw()`。骨骼侧索引由角色绑定决定；角色转身时索引不会交换。[步态与帧更新](motion.md)

## `rotate_joint` { #rotate_joint }

```text
Rig.rotate_joint(joint, degrees, weight=1.0, *, redraw=True)
```

围绕指定关节的当前位置旋转其骨骼子树。例如转动 `head` 可以保留手臂和腿部的基础姿态，转动 `waist` 则可能带动整个上身。

| 参数 | 说明 |
| --- | --- |
| `joint` | `head`、`chest`、`waist` 或 `tail`。无尾部绑定时，`tail` 不会修改骨架。 |
| `degrees` | 当前姿势的旋转增量，以度计。在骨架局部画面中正值为顺时针，负值为逆时针。 |
| `weight` | 混合权重，取 `0`–`1`，默认 `1.0`。`0` 跳过修正，`1` 应用全部角度。 |
| `redraw` | 仅限命名参数，默认 `True`。传 `False` 时把本次修正留给帧末统一绘制。 |

## `rotate_leg` { #rotate_leg }

```text
Rig.rotate_leg(side, thigh, shin, shoe, weight=1.0, *, redraw=True)
```

修改一侧腿部。大腿旋转后带动膝部位置，小腿旋转后带动踝部位置，每段在各自的新支点应用自己的角度增量。这里的 `shin` 是小腿在骨架画面中的旋转量，不能直接当作膝关节的相对弯曲角。

| 参数 | 说明 |
| --- | --- |
| `side` | 骨架腿侧索引，必须为 `0` 或 `1`。 |
| `thigh`、`shin`、`shoe` | 大腿、小腿和鞋各自的旋转增量，以度计，正值为顺时针。 |
| `weight` | 混合权重，取 `0`–`1`，默认 `1.0`。统一缩放三个角度。 |
| `redraw` | 仅限命名参数，默认 `True`。同时修正双腿时可先用 `False`，再调用 `rig.draw()`。 |

拖行动作会对被抓的腿和空闲腿分别调用它，前者调整脚踝高度，后者塑造自然屈曲。[拖行源码](../../../deskpet/animation/actions/drag.py)

## `aim_hand` { #aim_hand }

```text
Rig.aim_hand(side, target, weight=1.0, *, redraw=True)
```

用肩和肘的两段 IK 将可见手掌朝目标点移动。超出臂展时，解算会限制在可达范围内。调用返回后，可以读取掌心与目标的距离评估结果。[桌面坐标下的伸手与误差](contacts.md#reach_hand)

| 参数 | 说明 |
| --- | --- |
| `side` | 骨架手侧索引。双手角色使用 `0` 或 `1`，单手角色使用 `0`。可用侧由 `ROSTER[rig.name].hand_sides` 提供。 |
| `target` | `QPointF`，以骨架原点为基准的 Qt 逻辑像素坐标，向右为 `x` 正方向，向下为 `y` 正方向。已有桌面坐标时先转换到骨架局部坐标。 |
| `weight` | 混合权重，取 `0`–`1`，默认 `1.0`。`0` 跳过修正。 |
| `redraw` | 仅限命名参数，默认 `True`。传 `False` 可继续求解其他关节或接触点。 |

## `crouch` { #crouch }

```text
Rig.crouch(depth=0.0, *, redraw=True)
```

将髋部和腰部子树下移，再求解两条腿，让脚踝尽量留在修正前的位置。角色窗口的位置由调用方维护。需要用肩、髋或脚踝建立接触时，应在修正后重新读取锚点。

| 参数 | 说明 |
| --- | --- |
| `depth` | 希望下移的深度，使用当前角色缩放后的 Qt 逻辑像素，默认 `0.0`。小于或等于零时跳过修正，过大的深度受当前腿部姿势限制。 |
| `redraw` | 仅限命名参数，默认 `True`。先下蹲再伸手时可以合并绘制。 |

## `arm_span` { #arm_span }

```text
Rig.arm_span(side)
```

返回当前姿势下肩到肘、肘到可见手掌的两段长度之和，单位为 Qt 逻辑像素。`side` 使用角色支持的手侧索引。

## `leg_pivot` { #leg_pivot }

```text
Rig.leg_pivot(side)
```

返回所选腿部大腿根的 `QPointF`，使用未投影的骨架局部坐标和 Qt 逻辑像素。`side` 为 `0` 或 `1`。

[底层动画索引](index.md) · [骨骼适配器源码](../../../deskpet/animation/rig.py) · [原生解算源码](../../../native/amiya.c)
