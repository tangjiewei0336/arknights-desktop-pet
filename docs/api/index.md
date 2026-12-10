---
title: API 参考
description: 明日方舟桌宠的动作脚本、策略执行器和底层动画接口。
---

# API 参考

先按你要修改的层次选入口。编写 `.policy` 文件时，调用完整动作即可；扩展桌宠源码时，可以接入策略执行器，或直接更新骨骼与接触约束。

<div class="grid cards docs-cards" markdown="1">

-   **[动作脚本（.policy）](policy/index.md)**

    编写可载入的动作脚本，查完整动作、分支、循环和判断条件。

-   **[策略执行（Python）](python.md)**

    解析脚本、推进执行器，以及等待动作完成或上报中断。

-   **[类与继承（Python）](classes.md)**

    查角色、动作与骨骼类的职责、构造参数和继承关系。

-   **[底层动画（Python）](rig/index.md)**

    按函数查局部骨骼、步态更新、桌面锚点和接触约束。

</div>

## 动作索引

这些是可在 `.policy` 中直接调用的完整动作。

| 动作 | 角色 | 用途 | 实现 |
| --- | --- | --- | --- |
| [`nod`](actions/nod.md) | 一位执行者，可指定朝向目标 | 点头回应。 | [nod.py](../../deskpet/animation/actions/nod.py) |
| [`wave`](actions/wave.md) | 一位执行者，可指定朝向目标 | 用空闲的手挥手招呼。 | [wave.py](../../deskpet/animation/actions/wave.py) |
| `tickle` | 一位执行者，可指定朝向目标 | 播放一次挠痒反应，`duration_s` 为 0.30–3 秒，`intensity` 为 0–1。默认使用 0.85 秒和 0.8 的幅度。 | [tickle.py](../../deskpet/animation/actions/tickle.py) |
| [`high_five`](actions/high_five.md) | 两位 | 接近搭档，在共同触点击掌。 | [high_five.py](../../deskpet/animation/actions/high_five.py) |
| [`drag`](actions/drag.md) | 两位 | 抓住搭档的脚踝拖行，可保持抓持，等待用户结束。 | [drag.py](../../deskpet/animation/actions/drag.py) |
| [`carry`](actions/carry.md) | 两位 | 把搭档扛在肩上，移动后放下。 | [carry.py](../../deskpet/animation/actions/carry.py) |
| `hand_run` | 两位 | 牵起搭档的手跑一段，减速后松手。用 `hand_run()` 调用。 | [hand_run.py](../../deskpet/animation/actions/hand_run.py) |
| `broom_ride` | 两位，至少一位是予愿安洁莉娜 | 安洁莉娜和搭档同乘原版扫帚。用 `broom_ride()` 调用。 | [broom_ride.py](../../deskpet/animation/actions/broom_ride.py) |
| [`pickup`](actions/pickup.md) | 一位 | 拿回自己掉下的文件包或板夹。 | [pickup.py](../../deskpet/animation/actions/pickup.py) |

[文件格式](format.md) · [控制流程](flow.md) · [判断条件](conditions.md)
