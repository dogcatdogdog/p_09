"""安全表达式求值器 — AST 白名单（不使用 Python eval()）。

支持的运算:
  - 成员访问: a.b.c
  - 算术: + - * / % **
  - 比较: == != < <= > >=
  - 逻辑: and or not
  - 自定义函数: ALL, ANY, NOT

安全机制:
  - AST NodeVisitor 白名单
  - 禁止: 函数调用、属性赋值、import、exec
"""


def evaluate(expression: str, context: dict):
    """安全求值表达式。

    Args:
        expression: 规则表达式字符串
        context: 变量上下文字典

    Returns:
        求值结果（bool / float / str）
    """
    raise NotImplementedError("T-2.1 实现")
