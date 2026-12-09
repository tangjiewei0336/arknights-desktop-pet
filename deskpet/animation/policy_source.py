"""Lower restricted Python-style policy files to the desktop action tree."""
import ast

from deskpet.animation.policy import ACTIONS, MAX_POLICY_BYTES, validate_policy


_MAX_AST_DEPTH = 32


def load_policy_source(payload: str | bytes) -> dict:
    """Parse UTF-8 policy text and validate the resulting action tree."""
    if len(payload) > MAX_POLICY_BYTES:
        raise ValueError("动作策略超过 16 KiB")
    try:
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
        if len(raw) > MAX_POLICY_BYTES:
            raise ValueError("动作策略超过 16 KiB")
        source = raw.decode("utf-8-sig")
    except UnicodeError as error:
        raise ValueError("动作策略需要使用 UTF-8 编码") from error

    try:
        module = ast.parse(source)
        _check_depth(module)
        return validate_policy(_block(module.body))
    except SyntaxError as error:
        raise ValueError(f"第 {error.lineno or 1} 行语法错误，{error.msg}") from error
    except RecursionError as error:
        raise ValueError("动作策略嵌套过深") from error


def _invalid(node, message):
    return ValueError(f"第 {getattr(node, 'lineno', 1)} 行，{message}")


def _check_depth(module):
    # Bound input nesting before descending into expressions and statements.
    pending = [(module, 0)]
    while pending:
        node, depth = pending.pop()
        if depth > _MAX_AST_DEPTH:
            raise _invalid(node, "动作策略嵌套过深")
        pending.extend((child, depth+1) for child in ast.iter_child_nodes(node))


def _call_name(node):
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
        raise _invalid(node, "需要直接调用已定义的动作或条件")
    return node.func.id


def _literal(node):
    if not isinstance(node, ast.Constant) or type(node.value) not in (str, int, float):
        raise _invalid(node, "参数需直接填写字符串或数字")
    return node.value


def _keywords(node, name):
    if node.args:
        raise _invalid(node, f"{name} 需要用名称传入参数")
    result = {"op": name}
    for keyword in node.keywords:
        if keyword.arg is None or keyword.arg in result:
            raise _invalid(keyword, "参数名称重复或使用了展开语法")
        result[keyword.arg] = _literal(keyword.value)
    return result


def _action(node, *, allow_wait=False):
    name = _call_name(node)
    if name not in ACTIONS and not (allow_wait and name == "wait"):
        raise _invalid(node, f"这里不能调用「{name}」")
    return _keywords(node, name)


def _attempt(node):
    if (len(node.args) != 1 or len(node.keywords) > 1
            or (node.keywords and node.keywords[0].arg != "otherwise")):
        raise _invalid(node, "attempt 需要一个动作，并可用 otherwise 指定一个备用动作")
    result = dict(op="attempt", action=_action(node.args[0]))
    if node.keywords:
        result["else"] = _action(node.keywords[0].value)
    return result


def _condition(node):
    if isinstance(node, ast.BoolOp):
        op = "all" if isinstance(node.op, ast.And) else "any"
        return dict(op=op, conditions=[_condition(value) for value in node.values])
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return dict(op="not", condition=_condition(node.operand))
    name = _call_name(node)
    if name == "can_start":
        if len(node.args) != 1 or node.keywords:
            raise _invalid(node, "can_start 需要一个动作调用")
        return dict(op=name, action=_action(node.args[0]))
    if name == "has_fallen_item":
        return _keywords(node, name)
    raise _invalid(node, f"未知条件「{name}」")


def _repeat(node):
    if (node.orelse or not isinstance(node.target, ast.Name) or node.target.id != "_"
            or not isinstance(node.iter, ast.Call) or _call_name(node.iter) != "range"
            or len(node.iter.args) != 1 or node.iter.keywords):
        raise _invalid(node, "循环应写成 for _ in range(次数)")
    return dict(op="repeat", count=_literal(node.iter.args[0]), body=_block(node.body))


def _statement(node):
    if isinstance(node, ast.Expr):
        if _call_name(node.value) == "attempt":
            return _attempt(node.value)
        return _action(node.value, allow_wait=True)
    if isinstance(node, ast.If):
        result = dict(op="if", condition=_condition(node.test), then=_block(node.body))
        if node.orelse:
            result["else"] = _block(node.orelse)
        return result
    if isinstance(node, ast.For):
        return _repeat(node)
    raise _invalid(node, "只支持动作调用、if 分支和有限次数的 for 循环")


def _block(statements):
    steps = [_statement(statement) for statement in statements]
    if not steps:
        raise ValueError("第 1 行，动作策略至少需要一条动作或控制语句")
    return steps[0] if len(steps) == 1 else dict(op="sequence", steps=steps)
