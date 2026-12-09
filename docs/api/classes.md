---
title: Python 类与继承
description: 桌宠策略、角色、动作与骨骼的类职责、构造参数和继承关系。
---

# Python 类与继承

[`PolicyRunner`](python.md#policyrunner) 按策略选择下一步，`RoamingDesktop` 根据桌面现态准备并启动动作。动作类控制角色的接近、接触和收势。`Amiya` 管理单个角色的位置与交互，`Rig` 负责其中的骨骼和图像。[策略执行参数](python.md) · [底层动画参数](rig/index.md)

## 角色与桌面宿主 { #desktop }

### `Amiya` { #amiya }

```python
Amiya(role=None, size=None, owner="")
```

一个 `Amiya` 实例对应一个 Qt 桌宠窗体，可载入任意 `ROSTER` 中的角色。它持有 `Rig`、当前屏幕 `display`、全局骨骼原点 `root` 和动作模式 `mode`。鼠标、坐姿、起跳和跨屏都通过该实例进入帧循环。

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `role` | `None` | `ROSTER` 中的角色名称。省略时本机角色读保存的名称，缺失或无效时使用阿米娅。访客省略时也使用阿米娅。 |
| `size` | `None` | `100`、`80` 或 `60`，对应大、中、小。省略时读取保存的尺寸。 |
| `owner` | `""` | 访客头顶显示的名称，空串用于本机角色。 |

组合姿势时先更新 `Rig`，再调整 `root`，最后调用 `Amiya.redraw()` 刷新窗体和鼠标命中区域。[帧更新顺序](rig/motion.md#step) · [状态机](../状态机.md) · [源码](../../pet.py)

### `RoamingDesktop` { #roamingdesktop }

```python
RoamingDesktop(home, *, identity_directory=None)
```

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `home` | 必填 | 本机的 `Amiya` 对象。构造器将管理器设为 `home.desktop`，并接入窗体信号。 |
| `identity_directory` | `None` | 本机文件传输身份的保存目录。默认使用系统通用应用数据目录下的 `ArknightsDesktopPet`，测试可传独立目录。 |

管理器负责本机与访客的协作。它持有当前 `policy_runner`、`gesture_action`、`pair_contact`、`duet` 及文件投递管理器。`run_policy()` 绑定 `self`、`home`、`partner`，检查动作可用性并通过 Qt 定时器推进策略。执行角色的帧循环推进手势或双人姿态。抓取和访客离场可中断它们。[`run_policy`](python.md#run_policy) · [源码](../../deskpet/network/roaming_ui.py)

## 策略和动作实例 { #actions }

[`PolicyRunner`](python.md#policyrunner) 保存执行进度、等待时间和参与者，调用宿主传入的 `start`、`check`。[`ActionReceipt`](python.md#actionreceipt) 用来让执行器查询已经启动的动作是否完成。点头、挥手与双人接触由宿主更新回执，拾取由 `PickupReceipt` 覆盖 `current_status()` 来确认是否真正拾起物件。

```mermaid
classDiagram
    direction TB
    PolicyAction <|-- GestureAction
    PolicyAction <|-- PairAction
    PolicyAction <|-- Pickup
    GestureAction <|-- Nod
    GestureAction <|-- Wave
    PairAction <|-- HighFive
    PairAction <|-- TransportAction
    TransportAction <|-- Drag
    TransportAction <|-- Carry
    ActionReceipt <|-- PickupReceipt
```

### `PolicyAction` { #policyaction }

`PolicyAction` 是动作的抽象基类。子类通过 [`prepare(cls, desktop, node, actor, target)`](python.md#prepare) 实现启动检查。返回 `None` 表示当前不可用，返回可调用对象表示可以开始。`can_start(...)` 只检查这个结果，真正执行时才调用准备好的对象，取得 `ActionReceipt`。具体动作的 `action` 名称用于 `ACTION_HANDLERS` 分派。[抽象类源码](../../deskpet/animation/actions/_base.py) · [动作注册](../../deskpet/animation/actions/__init__.py)

### `GestureAction` { #gestureaction }

```python
GestureAction(actor, *, duration: float, intensity: float, target=None)
```

| 参数 | 含义 |
| --- | --- |
| `actor` | 做手势的 `Amiya`。实例保存角色原来的模式、朝向与步态相位，供收势恢复。 |
| `duration` | 整个手势持续的秒数，对应脚本参数 `duration_s`。 |
| `intensity` | 手势幅度权重，使用 `0` 到 `1`。时长由 `duration` 决定。 |
| `target` | 可选的同屏角色。启动时朝向它，动作过程中检查其可见性。 |

基类逐帧采样待机姿势，再调用子类的 `pose()` 修正指定骨骼。`Nod` 旋转头部，`Wave` 选择一只空闲手。`advance(dt)` 的 `dt` 以秒计，返回 `True` 时动作还在进行。`release(*, interrupted=False, preserve_pose=False)` 负责恢复角色状态，鼠标接管时可保留当前姿势。[基类源码](../../deskpet/animation/actions/_gesture.py) · [点头](actions/nod.md) · [单手招呼](actions/wave.md)

### `PairAction` { #pairaction }

```python
PairAction(actor, passenger)
```

`actor` 是发起者，`passenger` 是配对的另一位 `Amiya`。基类记录双方与起始屏幕、工作区、体型和地面高度。`still_available()` 在动作进行中检查这些条件。具体动作的 `advance(dt)` 从发起者的帧循环更新两位角色，返回 `False` 表示动作结束。

`release(interruptor=None, *, interrupted=False)` 释放仍由动作控制的角色。传入 `interruptor` 时，为将接手该角色的鼠标交互保留当前姿态。`HighFive` 直接继承这一层，计算双方的站位和同一个掌心接触点。[基类源码](../../deskpet/animation/actions/_pair.py) · [击掌](actions/high_five.md)

### `TransportAction` { #transportaction }

复用 `PairAction(actor, passenger)` 的参与者与释放流程，增加接近、抬起、移动和放下的时间轴。`Drag` 让发起者的手掌贴住搭档的脚踝，`Carry` 用肩部支撑搭档的骨盆。

| 方法 | 子类承担的工作 |
| --- | --- |
| `prepare_passenger()` | 进入接触阶段时选择乘员姿态或抓点。 |
| `pose_passenger(dt, weight)` | 用本帧秒数 `dt` 采样乘员骨骼，再用接触权重 `weight` 混合姿态。 |
| `apply_contact(dt, weight, base)` | 根据当前接触权重与桌面参考点 `base` 放置乘员，并解算手掌、脚踝或肩部接触。`base` 为 `QPointF`，在起始位置与释放位置之间变化。 |
| `after_draw(weight)` | 双方绘制完成后更新依赖画面位置的组件，例如肩扛的手臂覆盖层。 |

`pose_passenger` 与 `apply_contact` 是必需的抽象方法。`weight` 从 `0` 过渡到 `1`，放下时再回到 `0`。[搬运基类](../../deskpet/animation/actions/_pair.py) · [拖行](actions/drag.md) · [肩扛](actions/carry.md)

### `Pickup` 与 `PickupReceipt` { #pickup }

文件投递管理器持有当前掉落物，并从角色的走路分支调用 `Pickup.advance(courier, pet, dt, area)`。`courier` 是该管理器，`pet` 是要拾取物件的角色，`dt` 是帧间隔秒数，`area` 是当前屏幕工作区。返回 `True` 表示本帧由拾取逻辑接管。

策略调用可取得 `PickupReceipt(courier, actor, packet)`，其中 `packet` 是要跟踪的同一个 `FallenPacket`。物件被真正拾起后，回执变为 `completed`。掉落物因取消或拖走而消失时，回执变为 `interrupted`。[拾取](actions/pickup.md) · [源码](../../deskpet/animation/actions/pickup.py)

## 骨骼与接触 { #animation }

### `Rig` { #rig }

```python
Rig(name="阿米娅", factor=1.0)
```

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `name` | `"阿米娅"` | `ROSTER` 中的名称，用于加载骨骼、贴图、动作轨道及关节绑定。 |
| `factor` | `1.0` | 相对该角色标准体型的倍率。桌宠的中、小档分别传 `0.8`、`0.6`。 |

`Rig` 持有 Spine 模型句柄与绘制缓冲 `frame`。`step()` 采样基础动画和叠加参数，局部修正方法更新关节，`draw()` 把得到的姿势写入图像。`set_scale(factor)` 改变逻辑尺寸和步速，`set_render_density(device_ratio)` 根据显示器像素比更新缓冲。独立创建的实例用完后调用 `close()` 释放模型句柄。[构造与骨骼源码](../../deskpet/animation/rig.py) · [`step` 完整参数](rig/motion.md#step) · [局部姿势函数](rig/pose.md)

### `Attachment` { #attachment }

`Attachment(driver, follower_anchor, translate)` 是可在多帧复用的平移约束。前两个回调每帧返回桌面锚点，第三个回调把 `[驱动位置 − 跟随位置] × weight` 应用到跟随者。肩扛用它移动搭档，拾取用它移动物件。各动作自行安排旋转、支撑和释放。[构造参数与示例](rig/contacts.md#attachment-solve) · [源码](../../deskpet/animation/contacts.py)

### `Character`、`Gait`、`Sole` 与 `DanceStyle` { #character }

| 类型 | 描述的数据 |
| --- | --- |
| `Character` | 一个干员的图集、骨骼资源、动作轨道名及关节和槽位绑定。`motion_asset` 可指定复用的骨架资源，`hand_sides` 提供实际可用的手侧。 |
| `Gait` | 走路循环数量、承重相位、步幅、地面标定与两只鞋底的数据。 |
| `Sole` | 单只脚在承重时的横向位置、鞋底的局部点和着地角度。 |
| `DanceStyle` | 站距、摆动、下沉、跳跃、手臂和表情等因角色而异的表演参数。 |

`ROSTER` 把名称映射到 `Character`。更换干员时，`Rig` 重新按这些绑定加载资源，同一套动作类可使用新的手、肩、髋和脚踝。[动作轨道与骨骼绑定](../动作轨道与骨骼绑定.md) · [配置源码](../../deskpet/animation/roster.py)
