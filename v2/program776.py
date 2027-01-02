# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Lower a small Python-shaped geometry language to an existing compound recipe.

The host reads syntax only. No user bytecode, object lookup, imports, callbacks
or requested paths. Numbers are in mm, sin/cos/tan take radians, sind/cosd/tand
take degrees. expect() supplies a design target, never a measurement.
String-key records are restricted to loft sections, draft faces and shell
wall probes and constrained sketch regeneration. Their values are numeric, not further records. Only literal
[] is allowed for shell openings, straight sweep bends or optional extrusion holes. Records are never callable.
"""
import ast
import io
import json
import math
import re
import tokenize

import background_shapes


MAX_BYTES = 16384
MAX_OUTPUT = 28000
MAX_INSTRUCTIONS = 32768
MAX_ITERATIONS = 256
_NAMES = frozenset("pi range emit expect sin cos tan sind cosd tand radians degrees sqrt abs".split())
_OPS = frozenset("= ( ) [ ] { } : , + - * / ** % //".split())
_RECORDS = {
    ("section_loft", "sections"): (frozenset(("at", "center", "radius")),
                                   frozenset(("at", "vertices"))),
    ("face_draft", "faces"): (frozenset(("point", "normal")),),
    ("native_shell", "walls"): (frozenset(("origin", "axis")),),
}
_REGEN = frozenset(("points","height"))
_LAYOUTS = frozenset(layout for layouts in _RECORDS.values() for layout in layouts) | {_REGEN}


def _check(ok, reason, node=None):
    if not ok:
        raise ValueError(f"{reason} at line {getattr(node, 'lineno', 1)}")


def _parse(source):
    _check(type(source) is str and 0 < len(source) <= MAX_BYTES, "source_size")
    _check(len(source.encode("utf8")) <= MAX_BYTES, "source_size")
    _check(all(c.isprintable() or c in "\t\n\r" for c in source), "control_character")
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    # Bound parser work before constructing an AST, including unary chains.
    depth = run = 0
    for i, token in enumerate(tokenize.generate_tokens(io.StringIO(source).readline)):
        _check(i < 4096, "token_limit")
        s = token.string
        if token.type == tokenize.OP:
            _check(s in _OPS, "operator")
            depth += int(s in ("(", "[", "{")) - int(s in (")", "]", "}"))
            _check(0 <= depth <= 24, "nesting")
        elif token.type == tokenize.NUMBER:
            _check(len(s) <= 32, "number_size")
        elif token.type == tokenize.NAME:
            _check(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", s), "identifier")
        elif token.type == tokenize.STRING:
            _check(re.fullmatch(r"""(['"])[A-Za-z0-9_+.-]{1,48}\1""", s), "symbol")
        elif token.type == tokenize.NEWLINE:
            run = 0
        else:
            _check(token.type in (tokenize.COMMENT, tokenize.NL, tokenize.INDENT,
                                  tokenize.DEDENT, tokenize.ENDMARKER), "token")
        run += 1
        _check(run <= 512, "expression_size")
    tree = ast.parse(source, mode="exec")
    stack = [(tree, 0)]
    count = 0
    while stack:
        node, level = stack.pop()
        count += 1
        _check(level <= 32 and count <= 3072, "tree_limit", node)
        stack.extend((child, level + 1) for child in ast.iter_child_nodes(node))
    return tree.body


def _number(value, node):
    _check(type(value) in (int, float) and -10**17 <= value <= 10**17, "number", node)
    return value


def _binary(node, a, b):
    op = node.op
    if isinstance(op, ast.Add):
        return a + b
    if isinstance(op, ast.Sub):
        return a - b
    if isinstance(op, ast.Mult):
        return a * b
    if isinstance(op, ast.Div):
        return a / b
    if isinstance(op, ast.FloorDiv):
        return a // b
    if isinstance(op, ast.Mod):
        return a % b
    _check(isinstance(op, ast.Pow) and type(b) is int and -8 <= b <= 8, "power", node)
    return a ** b


def _function(name, x, node):
    if name == "sqrt":
        _check(x >= 0, "sqrt", node)
        return math.sqrt(x)
    if name == "abs":
        return abs(x)
    if name == "radians":
        return math.radians(x)
    if name == "degrees":
        return math.degrees(x)
    if name in ("sind", "cosd", "tand"):
        x = math.radians(x)
    _check(abs(x) <= 200 * math.pi, "angle_limit", node)
    if name in ("sin", "sind"):
        return math.sin(x)
    if name in ("cos", "cosd"):
        return math.cos(x)
    _check(name in ("tan", "tand") and abs(math.cos(x)) > 1e-10, "function", node)
    return math.tan(x)


class _Plan:
    def __init__(self):
        self.values = {"pi": math.pi}
        self.indices = set()
        self.steps = []
        self.instructions = MAX_INSTRUCTIONS
        self.iterations = MAX_ITERATIONS
        self.remaining = MAX_OUTPUT

    def tick(self, node):
        self.instructions -= 1
        _check(self.instructions >= 0, "instruction_limit", node)

    def scalar(self, node):
        return _number(self.value(node), node)

    def record(self, node):
        # Validate the complete literal layout before inspecting any values.
        _check(2 <= len(node.keys) <= 3, "record_size", node)
        names = []
        for key in node.keys:
            self.tick(node)
            _check(isinstance(key, ast.Constant) and type(key.value) is str
                   and key.lineno == key.end_lineno
                   and key.end_col_offset-key.col_offset == len(key.value)+2
                   and key.value not in names, "record_key", node)
            names.append(key.value)
        _check(frozenset(names) in _LAYOUTS, "record_fields", node)
        result = {}
        for name, item in zip(names, node.values):
            value = self.value(item)
            if name in ("radius", "at", "height"):
                _number(value, item)
            elif name in ("vertices", "points"):
                low, high = (3,32) if name == "vertices" else (4,64)
                _check(type(value) is tuple and low <= len(value) <= high, "record_vertices", item)
                for point in value:
                    self.tick(item)
                    self.point(point, 2, item)
            else:
                self.point(value, 2 if name == "center" else 3, item)
            result[name] = value
        return result

    def point(self, value, size, node):
        _check(type(value) is tuple and len(value) == size, "record_point", node)
        for x in value:
            self.tick(node)
            _number(x, node)

    def value(self, node):
        self.tick(node)
        if isinstance(node, ast.Constant):
            return _number(node.value, node)
        if isinstance(node, ast.Name):
            _check(node.id in self.values, "unknown_variable", node)
            return self.values[node.id]
        if isinstance(node, ast.Dict):
            return self.record(node)
        if isinstance(node, (ast.List, ast.Tuple)):
            _check(1 <= len(node.elts) <= 128, "vector_size", node)
            return tuple(self.value(item) for item in node.elts)
        if isinstance(node, ast.Subscript):
            data, index = self.value(node.value), self.scalar(node.slice)
            _check(type(data) is tuple and type(index) is int and 0 <= index < len(data),
                   "vector_index", node)
            return data[index]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            x = self.scalar(node.operand)
            return -x if isinstance(node.op, ast.USub) else x
        if isinstance(node, ast.BinOp):
            return _number(_binary(node, self.scalar(node.left), self.scalar(node.right)), node)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            _check(len(node.args) == 1 and not node.keywords, "function_arguments", node)
            return _number(_function(node.func.id, self.scalar(node.args[0]), node), node)
        raise ValueError(f"expression at line {node.lineno}")

    def materialize(self, value, node, depth=0, layouts=()):
        # Count expanded occurrences before serialization even for shared tuples.
        self.tick(node)
        if type(value) is tuple:
            _check(depth < 4, "vector_depth", node)
            return [self.materialize(item, node, depth + 1, layouts) for item in value]
        if type(value) is dict:
            _check(depth == 1 and frozenset(value) in layouts, "record_context", node)
            return {k: self.materialize(v, node, depth + 1) for k, v in value.items()}
        return value

    def emit(self, call):
        _check(len(self.steps) < 128 and len(call.args) == 1 and 1 <= len(call.keywords) <= 32,
               "emit_shape", call)
        op = call.args[0]
        _check(isinstance(op, ast.Constant) and type(op.value) is str
               and re.fullmatch(r"[a-z][a-z0-9_]{0,47}", op.value), "operation", call)
        row = {"op": op.value}
        for kw in call.keywords:
            _check(kw.arg and kw.arg not in row, "field", kw)
            item = kw.value
            if isinstance(item, ast.Constant) and type(item.value) in (bool, str):
                _check(type(item.value) is bool or len(item.value) <= 48, "symbol", kw)
                row[kw.arg] = item.value
            else:
                field = (op.value, kw.arg)
                if field == ("constrained_profile", "regenerate"):
                    value = self.value(item)
                    _check(type(value) is dict and frozenset(value) == _REGEN, "record_context", item)
                    row[kw.arg] = self.materialize(value, item, depth=1, layouts=(_REGEN,))
                elif (field in (("native_shell", "openings"), ("path_sweep", "bend_radii"), ("extrude", "holes"))
                      and isinstance(item, ast.List) and not item.elts):
                    self.tick(item)
                    row[kw.arg] = []
                else:
                    row[kw.arg] = self.materialize(self.value(item), item, layouts=_RECORDS.get(field, ()))
        self.remaining -= len(json.dumps(row, allow_nan=False)) + 2
        _check(self.remaining >= 0, "output_limit", call)
        self.steps.append(row)

    def loop(self, stmt, depth):
        call = stmt.iter
        _check(depth < 4 and not stmt.orelse and isinstance(call, ast.Call)
               and isinstance(call.func, ast.Name) and call.func.id == "range"
               and 1 <= len(call.args) <= 3 and not call.keywords, "loop", stmt)
        bounds = [self.scalar(arg) for arg in call.args]
        _check(all(type(v) is int and abs(v) <= 100000 for v in bounds)
               and not (len(bounds) == 3 and bounds[2] == 0), "range_arguments", stmt)
        sequence = range(*bounds)
        _check(1 <= len(sequence) <= min(128, self.iterations), "loop_limit", stmt)
        self.iterations -= len(sequence)
        name = stmt.target.id
        _check(name not in self.values, "loop_shadow", stmt)
        self.indices.add(name)
        for i in sequence:
            self.values[name] = i
            self.block(stmt.body, depth + 1)
        self.indices.remove(name)
        del self.values[name]

    def block(self, statements, depth=0):
        for stmt in statements:
            self.tick(stmt)
            if isinstance(stmt, ast.Expr):
                call = stmt.value
                _check(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                       and call.func.id == "emit", "statement", stmt)
                self.emit(call)
                continue
            _check(isinstance(stmt, ast.For) or
                   (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1), "statement", stmt)
            loop = isinstance(stmt, ast.For)
            target = stmt.target if loop else stmt.targets[0]
            _check(isinstance(target, ast.Name) and target.id not in _NAMES
                   and target.id not in self.indices, "target", stmt)
            if loop:
                self.loop(stmt, depth)
            else:
                self.values[target.id] = self.value(stmt.value)
                _check(len(self.values) <= 129, "variable_limit", stmt)

    def build(self, body):
        _check(body and isinstance(body[-1], ast.Expr), "final_expect")
        call = body[-1].value
        _check(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
               and call.func.id == "expect" and len(call.args) == 1 and not call.keywords,
               "final_expect", call)
        self.block(body[:-1])
        plan = {"steps": self.steps, "expected_mm3": self.scalar(call.args[0])}
        _check(len(json.dumps(plan, allow_nan=False)) <= MAX_OUTPUT, "output_limit", call)
        return plan


def compile_plan(source):
    """Return params for shape='compound'. Reject invalid inputs without echoing source."""
    try:
        body = _parse(source)
        plan = _Plan().build(body)
    except (SyntaxError, tokenize.TokenError, UnicodeError, SystemError, RecursionError, ArithmeticError) as exc:
        line = getattr(exc, "lineno", 1)
        raise ValueError(f"syntax_or_arithmetic at line {line}") from None
    try:
        background_shapes.recipe({"shape": "compound", "params": plan})
    except (ValueError, TypeError, LookupError, ArithmeticError, AttributeError):
        raise ValueError("invalid_compound_recipe") from None
    return plan
