# 控制流程

脚本从上往下执行。一个动作开始后，脚本会等它结束，再执行下一句。例如 `drag(hold=True)` 会一直等待，直到用户结束拖行、被拖者站稳。

## 顺序执行 { #sequence }

把动作逐行写出即可。分支和循环中的动作也按顺序执行。

```python
wave()
wait(seconds=0.2)
nod()
```

## `attempt` { #attempt }

`attempt` 先尝试启动第一个动作。能启动就等它完成；不能启动就执行 `otherwise` 指定的备用动作。省略 `otherwise` 时，直接跳过这一句。动作已经开始后若被打断，脚本会以 `interrupted` 结束，不会再执行备用动作。

| 参数 | 类型 | 要求 |
| --- | --- | --- |
| `action` | 动作调用 | 必填，作为第一个位置参数。接受[动作索引](index.md#动作索引)中的六个动作。 |
| `otherwise` | 动作调用 | 可选，使用命名参数。备用动作也无法启动时，策略以 `rejected` 结束。 |

下面的脚本在无法击掌时改为点头。

```python
attempt(high_five(), otherwise=nod())
```

## `if`、`elif`、`else` { #if }

运行到 `if` 时才检查桌面当前状态。条件为真时执行缩进的语句；否则继续检查 `elif`，或执行 `else`。`elif` 可以写多次，`else` 可以省略。

```python
if has_fallen_item():
    attempt(pickup())
else:
    attempt(wave())
```

## `for` { #repeat }

用 `for _ in range(次数):` 重复一组语句。次数必须直接写成 `1` 到 `16` 的整数。每一轮都会重新判断条件，也都会等动作结束。

```python
for _ in range(2):
    nod(duration_s=0.6)
    wait(seconds=0.3)
```

## `wait` { #wait }

让脚本暂停指定秒数。角色的动画仍会继续更新。传 `0` 时立即执行下一句。

| 参数 | 类型 | 要求 |
| --- | --- | --- |
| `seconds` | 数字 | 必填，`0`–`15`。 |

```python
wait(seconds=0.3)
```

[判断条件](conditions.md) · [策略文件格式](format.md) · [完整循环示例](../examples/nod-loop.policy)
