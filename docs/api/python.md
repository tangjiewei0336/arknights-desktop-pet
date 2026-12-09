# Python 策略接口

这些接口用于在桌宠源码内加载、测试和执行动作策略。解析与执行器只依赖 Python 标准库。要在实际桌面上运行策略，由 Qt 主线程调用 `RoamingDesktop.run_policy`。逐帧控制骨骼和位置的函数见[底层动画](rig/index.md)。

| 接口 | 用途 |
| --- | --- |
| [`load_policy_source`](#load_policy_source) | 解析动作脚本并补全动作参数。 |
| [`validate_policy`](#validate_policy) | 校验 Python 字典中的策略，返回独立的节点树。 |
| [`PolicyRunner`](#policyrunner) | 随宿主提供的时间推进策略。 |
| [`ActionReceipt`](#actionreceipt) | 让宿主报告动作的完成或中断。 |
| [`PolicyAction.prepare`](#prepare) | 检查动作当下能否开始，并准备启动函数。 |
| [`RoamingDesktop.run_policy`](#run_policy) | 将策略接入桌面角色与 Qt 更新循环。 |

## `load_policy_source` { #load_policy_source }

```python
from deskpet.animation.policy_source import load_policy_source

program = load_policy_source('attempt(high_five(), otherwise=nod())')
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `payload` | `str` 或 `bytes` | `.policy` 文件的内容，按 UTF-8 计算最多 16 KiB。可直接传入 `Path.read_bytes()` 的结果。 |

**返回值**为校验并补全默认值后的内部动作树 `dict`。解析器会转换受支持的语法，脚本的动作由策略执行器启动。

**异常**为 `ValueError`。输入编码错误、语法错误、动作参数非法或策略超限时，载入失败。语法与不受支持的语句会报告行号。

## `validate_policy` { #validate_policy }

```text
validate_policy(program)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `program` | `dict` | 一个内部动作树的根节点。 |

**返回值**为独立的根节点 `dict`。例如 `{"op": "nod"}` 会补成带 `actor`、`duration_s` 和 `intensity` 的节点。输入字典可以继续使用。

**异常**为 `ValueError`。常见原因包括参数超出范围、字段拼写错误、节点类型错误和嵌套超过上限。角色是否在场、是否持件和当前站位等条件由宿主在执行时读取。 [策略语法与上限](format.md)

## `PolicyRunner` { #policyrunner }

```text
PolicyRunner(program, roles, start, check)
runner.advance(dt)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `program` | `dict` | 由 `load_policy_source` 或 `validate_policy` 返回的根节点。 |
| `roles` | 角色别名到宿主对象的映射 | 包含 `self` 和策略引用的别名。已绑定对象需要可哈希，未绑定的 `partner` 可用 `None` 表示。 |
| `start` | `(node, roles) -> ActionReceipt` 或 `None` | 收到补全参数后的动作节点，启动动作并返回回执。返回 `None` 表示当前无法开始。 |
| `check` | `(condition, roles) -> bool` | 读取宿主状态并返回条件结果。`and`、`or`、`not` 由执行器处理，回调只收到 `can_start` 和 `has_fallen_item`。 |
| `dt` | 秒数 | 自上次推进以来的非负时间增量。等待节点由它计时。动画本身由宿主推进。 |

`advance` 返回 `None`。新创建的执行器状态为 `running`。宿主开始动作后，执行器等待回执完成再继续。策略走完后，状态变成 `completed`。必须执行的动作被拒绝启动时是 `rejected`，动作中断时是 `interrupted`。`attempt` 专门处理主动作无法启动的情形。进入终态后再次调用 `advance` 不会推进策略。 [控制流程](flow.md#attempt)

`participants` 集合包含所有被引用且已绑定的角色，始终包含已绑定的 `self`。宿主可以用它判断鼠标输入是否影响当前策略。

## `ActionReceipt` { #actionreceipt }

```text
ActionReceipt(action, status="running", actor=None)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `action` | `object` | 宿主持有的动作实例或用于追踪本次动作的对象。 |
| `status` | `str` | 新回执默认为 `running`。动作结束后，宿主把同一个回执更新为 `completed` 或 `interrupted`。 |
| `actor` | `object` 或 `None` | 可选的执行者引用。拾取回执用它跟踪掉落物归属。 |

执行器通过 `current_status()` 读取回执状态。拾取回执会在读取时确认角色拿回了物品，或判断掉落物是否已从桌面移除。

### 示例

在仓库根目录运行以下代码，可以验证单条点头由宿主确认完成后才收束策略。示例使用普通 Python 对象模拟角色。

```python
from deskpet.animation.policy import ActionReceipt, PolicyRunner
from deskpet.animation.policy_source import load_policy_source

program = load_policy_source("nod()")


def start(node, roles):
    print(f"{node['op']}: {node['duration_s']} 秒")
    return ActionReceipt(action=node, actor=roles[node["actor"]])


runner = PolicyRunner(program, {"self": object()}, start, lambda node, roles: False)
runner.advance(0.0)
assert runner.status == "running"

runner.receipt.status = "completed"
runner.advance(0.0)
assert runner.status == "completed"
```

## `PolicyAction.prepare` { #prepare }

```text
prepare(cls, desktop, node, actor, target) -> Callable[[], ActionReceipt] | None
```

双人接触、手势与拾取都实现这个类方法。`node` 是校验后的动作节点，`actor` 和 `target` 是已经解析的角色引用，无目标时 `target` 为 `None`。`prepare` 根据桌面现态返回可启动的函数，动作不可用时返回 `None`。可用性检查只调用 `prepare`，真正执行时会立即调用返回的函数并取得 `ActionReceipt`。每个动作的实现和注册都在同一个包里。 [动作实现目录](../../deskpet/animation/actions) · [抽象接口](../../deskpet/animation/actions/_base.py)

## `RoamingDesktop.run_policy` { #run_policy }

```text
desktop.run_policy(program, actor, partner=None)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `program` | `str`、`bytes` 或 `dict` | `.policy` 源码，或一个内部动作树的根节点。源码会先由 `load_policy_source` 解析。 |
| `actor` | `Amiya` | 当前桌面控制器管理的可见角色，绑定为 `self`。 |
| `partner` | `Amiya` 或 `None` | 明确指定搭档。省略时，从附近同屏角色中自动选择。 |

**返回值**为 `bool`。`True` 表示已接受并开始推进，或策略已同步完成。`False` 表示已有策略正在运行、执行者不可见，或策略在首次推进时被拒绝。启动后可从 `desktop.policy_status` 查看运行结果，鼠标输入也可中断策略。策略无效时会抛出 `ValueError`。

[API 参考](index.md) · [条件参考](conditions.md) · [策略执行器源码](../../deskpet/animation/policy.py) · [桌面控制器源码](../../deskpet/network/roaming_ui.py)
