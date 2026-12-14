"""Safe evaluation of measurement formulas (Aufmaß): numbers, + - * /, brackets.

German decimal commas are accepted (12,5). "x" and "×" are read as multiplication.
Anything else (names, calls, powers) is rejected, so a formula can never run code.
"""

import ast
import operator

import frappe
from frappe import _

_OPS = {
	ast.Add: operator.add,
	ast.Sub: operator.sub,
	ast.Mult: operator.mul,
	ast.Div: operator.truediv,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
MAX_LENGTH = 200


def normalise(formula: str) -> str:
	text = (formula or "").strip()
	for char in ("×", "x", "X"):
		text = text.replace(char, "*")
	return text.replace(",", ".")


def evaluate(formula: str) -> float:
	text = normalise(formula)
	if not text:
		frappe.throw(_("Empty formula."))
	if len(text) > MAX_LENGTH:
		frappe.throw(_("Formula is too long: {0}").format(formula))
	try:
		tree = ast.parse(text, mode="eval")
		return round(float(_eval(tree.body)), 6)
	except ZeroDivisionError:
		frappe.throw(_("Division by zero in formula: {0}").format(formula))
	except (SyntaxError, ValueError, TypeError):
		frappe.throw(_("Invalid formula: {0}").format(formula))


def _eval(node):
	if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
		return node.value
	if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
		return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
	if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
		return _UNARY[type(node.op)](_eval(node.operand))
	raise ValueError("not allowed")
