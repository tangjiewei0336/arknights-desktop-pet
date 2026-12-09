# Python 策略接口

本页介绍怎样在 Python 中载入和执行动作脚本。解析器和策略执行器只依赖标准库；要让角色在桌面上真正动起来，还需在 Qt 主线程调用 `RoamingDesktop.run_policy()`。[类职责与继承](classes.md) · [骨骼与坐标接口](rig/index.md)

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

返回值是经过校验、补齐默认参数的动作树 `dict`。此函数只解析脚本，不会启动动作。

编码、语法、动作参数或长度不符合要求时，抛出 `ValueError`。语法错误和不支持的语句会附上行号。

## `validate_policy` { #validate_policy }

```text
validate_policy(program)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `program` | `dict` | 一个内部动作树的根节点。 |

返回值是一个新的根节点 `dict`。例如 `{"op": "nod"}` 会补齐 `actor`、`duration_s` 和 `intensity`。原字典不会被修改。

参数越界、字段名拼错、节点结构有误或嵌套过深时，抛出 `ValueError`。角色是否在场、是否持件等实时条件留到执行时判断。[策略语法与上限](format.md)

## `PolicyRunner` { #policyrunner }

```text
PolicyRunner(program, roles, start, check)
runner.advance(dt)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `program` | `dict` | 由 `load_policy_source` 或 `validate_policy` 返回的根节点。 |
| `roles` | 角色别名到宿主对象的映射 | 包含 `self` 和策略树里引用的所有别名，包括条件或备用分支。已绑定对象需要可哈希，未绑定的 `partner` 可用 `None` 表示。 |
| `start` | 可调用对象 | 签名为 `start(node, roles)`。收到补全参数后的动作节点，启动动作并返回 `ActionReceipt`。返回 `None` 表示当前无法开始。 |
| `check` | `(condition, roles) -> bool` | 读取宿主状态并返回条件结果。`and`、`or`、`not` 由执行器处理，回调只收到 `can_start` 和 `has_fallen_item`。 |

### `advance(dt)` { #policy-advance }

`dt` 是距上次调用经过的秒数，用来推进脚本中的 `wait`。角色动画由桌面宿主单独更新。`advance()` 返回 `None`，执行状态见 `runner.status`。

| 状态 | 含义 |
| --- | --- |
| `running` | 执行器正在选择动作、等待回执或计时。 |
| `completed` | 所有待执行步骤已经走完。 |
| `rejected` | 必须执行的动作在当前状态无法启动。 |
| `interrupted` | 已启动的动作被中断，执行器结束随后的步骤。 |

动作开始后，执行器会等待回执。`drag(hold=True)` 的回执会一直保持 `running`，直到用户结束拖行且角色站稳。`attempt` 只在主动作无法启动时尝试备用动作。策略进入终态后，再调用 `advance()` 不会产生新动作。[控制流程](flow.md#attempt)

`participants` 包含脚本引用且已经绑定的角色，也始终包含 `self`。桌面管理器据此判断鼠标操作是否会打断脚本。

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

| 参数 | 类型 | 含义 |
| --- | --- | --- |
| `cls` | `PolicyAction` 的具体子类 | 由 Python 绑定到类方法。分派时用动作名找到对应子类。 |
| `desktop` | `RoamingDesktop` | 提供实时参与者、站位、当前手势和掉落物，供类方法检查启动条件。 |
| `node` | `dict` | 已校验并补齐默认值的单个动作节点。例如 `nod` 节点提供 `duration_s` 和 `intensity`。 |
| `actor` | `Amiya` | 根据 `node["actor"]` 解析出来的执行者。 |
| `target` | `Amiya` 或 `None` | 根据 `node["target"]` 解析出来的目标。动作省略该字段时为 `None`。 |

返回值是一个不带参数的启动函数；当前无法执行时返回 `None`。准备阶段不会让角色运动。桌面管理器真正调用启动函数后会拿到 `ActionReceipt`，据此跟踪完成或中断。[动作基类与子类](classes.md#policyaction) · [抽象接口源码](../../deskpet/animation/actions/_base.py)

## `RoamingDesktop.run_policy` { #run_policy }

```text
desktop.run_policy(program, actor, partner=None)
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `program` | `str`、`bytes` 或 `dict` | `.policy` 源码，或一个内部动作树的根节点。源码会先由 `load_policy_source` 解析。 |
| `actor` | `Amiya` | 当前桌面控制器管理的可见角色，绑定为 `self`。 |
| `partner` | `Amiya` 或 `None` | 默认为 `None`。由宿主在附近同屏角色中选择可用搭档，或绑定调用方指定的角色。该绑定在这次策略中保持固定。 |

返回 `True` 表示脚本已接受并开始运行，或已经同步完成；返回 `False` 表示当前有其他脚本、执行者不可见，或第一步无法启动。运行结果可从 `desktop.policy_status` 读取。输入脚本不合法时会抛出 `ValueError`。

[API 参考](index.md) · [条件参考](conditions.md) · [策略执行器源码](../../deskpet/animation/policy.py) · [桌面控制器源码](../../deskpet/network/roaming_ui.py)
