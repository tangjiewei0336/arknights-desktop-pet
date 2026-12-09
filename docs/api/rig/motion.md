# 步态与帧更新

步行轨道由 `Rig` 维护，桌宠窗口的位置由 `Amiya` 或当前动作执行器更新。两边通过采样间隔和地面支撑保持同步。这里的接口供源码调用。

## 步行轨道 { #gait }

### `walk` { #walk }

```text
Rig.walk(enabled)
```

`enabled=True` 切到行走轨道，`False` 切到待机轨道。返回 `None`。

### `walk_phase` { #walk_phase }

```text
Rig.walk_phase()
```

读取当前行走环的相位，正常范围为 `[0, 1)`。没有活跃的行走轨道时返回 `0`。

### `set_walk_phase` { #set_walk_phase }

```text
Rig.set_walk_phase(phase)
```

`phase` 以行走环占比传入，调用方提供 `[0, 1)` 内的值。只对当前行走轨道生效，返回 `None`。

`Rig.walk_speed` 是当前角色缩放下的步速，单位为 Qt 逻辑像素每秒。双人接触内的步行会先更新 `root.x()`，再按「实际移动距离 / `walk_speed`」推进动画。这让接近目标时的短步跟得上桌面位移。 [双人接触的步行实现](../../../deskpet/animation/actions/_pair.py)

## `step` { #step }

每帧采样 Spine 动画并更新基础姿势。下面是站立或走动时常用的调用。

```text
rig.step(dt, side, weight, tilt, face=0, redraw=True)
```

| 参数 | 说明 |
| --- | --- |
| `dt` | 时间步长，以秒计。调用方根据时钟或实际步行距离计算。 |
| `side` | 当前抓取等操作使用的骨架索引，`0` 或 `1`。普通步行可以传 `0`。 |
| `weight` | 抓取修正的混合权重。普通站立或走路传 `0.0`。 |
| `tilt` | 角色局部倾角，单位为弧度。直立传 `0.0`。 |
| `face` | 表情编号，默认 `0`。 |
| `redraw` | 默认为 `True`，同时绘制角色画帧。需要叠加骨骼修正时，可传 `False` 并在本帧结束时调用 `rig.draw()`。 |

普通采样返回 `0.0`。传入舞蹈参数时可返回当前离地高度，单位为 Qt 逻辑像素。其他可选参数用于抓取、后空翻、跳舞或坐姿，调用方式见源码。 [骨骼适配器](../../../deskpet/animation/rig.py)

`Rig.draw()` 将当前骨架与贴图渲染到角色帧。`Amiya.redraw()` 将角色帧和界面叠层绘制到桌宠窗口，并更新窗口位置与输入区域。需要批量修正姿势时，先以 `redraw=False` 更新骨架，最后各调用一次。

## `support` { #support }

```text
Rig.support(angle=0.0)
```

以给定局部角度计算鞋底与地面支撑。`angle` 使用弧度，桌宠带朝向计算时通常传 `pet.angle * pet.facing`。返回一个四元组。

| 索引 | 含义 |
| --- | --- |
| `0`、`1` | 两个鞋底支撑点投影到水平轴的位置。 |
| `2` | 用于让脚底贴到 `floor` 的纵向根位置偏移。调用方用 `pet.root.setY(floor + offset)`。 |
| `3` | 左侧承重权重，`0`–`1`。 |

前三项使用 Qt 逻辑像素。步行时纵向偏移会按步态轨道的混合量向角色地面基线过渡。倒提落地等姿态还可用 `Amiya.ground_offset()` 根据角色轮廓补正。 [地面支撑实现](../../../native/amiya.c) · [桌宠的落地偏移](../../../pet.py)

## `basis` { #basis }

```text
pet.basis()
```

返回角色当前的 `QTransform`，包含朝向镜像和旋转。后空翻时绕当前翻转中心旋转。计算桌面位置时，用它映射骨架局部点，再加上 `pet.root`。 [锚点与接触](contacts.md)

## `walk_across_displays` { #walk_across_displays }

```text
pet.walk_across_displays(area, stride)
```

| 参数 | 说明 |
| --- | --- |
| `area` | 当前显示器的 Qt 工作区矩形。 |
| `stride` | 本帧沿 `pet.facing` 前进的非负距离，单位为逻辑像素。正常行走使用 `rig.walk_speed * dt`。 |

更新角色的水平根位置，返回 `None`。接近相邻显示器时会设置跨屏目标并进入 `cross`。遇到没有相邻显示器的边缘时，会通知宿主，并根据是否等待串门处理停步或掉头。需要在当前屏幕完成双人动作时，使用该动作计算好的站位和行程。 [桌宠移动实现](../../../pet.py)

[骨骼姿势](pose.md) · [底层动画索引](index.md)
