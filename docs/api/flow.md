# 控制流程

策略按文件顺序推进。执行动作后，桌宠等待其完成，再进入下一步。

## 顺序执行 { #sequence }

依次写出要执行的动作。条件分支和循环里的语句可以用同样的方式排列。

```python
wave()
wait(seconds=0.2)
nod()
```

## `attempt` { #attempt }

尝试启动指定动作。启动成功就等待它完成，再继续策略。动作启动后被打断，策略会中断。启动失败时，执行 `otherwise` 指定的动作，或在省略 `otherwise` 时跳过这一句。

| 参数 | 类型 | 要求 |
| --- | --- | --- |
| `action` | 动作调用 | 必填，作为第一个位置参数。接受[动作索引](index.md#动作索引)中的六个动作。 |
| `otherwise` | 动作调用 | 可选，使用命名参数。备用动作也无法启动时，策略以 `rejected` 结束。 |

例如，击掌无法开始时点头。击掌开始后若被鼠标打断，角色交回鼠标控制。

```python
attempt(high_five(), otherwise=nod())
```

## `if`、`elif`、`else` { #if }

执行到 `if` 时读取实时状态。条件为真就执行对应的缩进语句块。`elif` 可重复使用，`else` 可省略。

```python
if has_fallen_item():
    attempt(pickup())
else:
    attempt(wave())
```

## `for` { #repeat }

使用 `for _ in range(次数):` 重复同一组语句。`range` 的次数必须为 `1`–`16` 的整数字面量。每一轮都会重新检查其中的条件，并等待已启动的动作完成。

```python
for _ in range(2):
    nod(duration_s=0.6)
    wait(seconds=0.3)
```

## `wait` { #wait }

暂停策略计时，桌宠的逐帧更新仍继续。等待归零后进入下一项，`0` 可以立即继续。

| 参数 | 类型 | 要求 |
| --- | --- | --- |
| `seconds` | 数字 | 必填，`0`–`15`。 |

```python
wait(seconds=0.3)
```

[判断条件](conditions.md) · [策略文件格式](format.md) · [完整循环示例](../examples/nod-loop.policy)
