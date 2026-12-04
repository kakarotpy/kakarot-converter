import ast
import bisect
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path


MAX_BYTES = 1024 * 1024
MAX_TOKENS = 20000
MAX_DEPTH = 64
MAX_INTEGER = 9007199254740991
KEYWORDS = set('and break do else elseif end false for function goto if in local nil not or repeat return then true until while'.split())
NUMBER = re.compile(r'(?:\d+\.\d*(?!\.)|\.\d+|\d+)(?:[eE][+-]?\d+)?')
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
LONG = re.compile(r'\[(=*)\[')
BINARY = {'or': (1, False), 'and': (2, False), '<': (3, False), '>': (3, False), '<=': (3, False), '>=': (3, False), '~=': (3, False), '==': (3, False), '..': (4, True), '+': (5, False), '-': (5, False), '*': (6, False), '/': (6, False), '//': (6, False), '%': (6, False), '^': (8, True)}


def fail(message, token=None):
    from .extended import ExtendedError
    location = f' at line {token.line}, column {token.column}' if token else ''
    raise ExtendedError('Lua conversion: ' + message + location)


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    line: int
    column: int


def tokenize(text):
    if len(text.encode('utf-8')) > MAX_BYTES:
        fail('source exceeds the 1 MiB limit')
    if '\x00' in text:
        fail('NUL bytes are unsupported')
    newlines = [-1] + [match.start() for match in re.finditer('\n', text)]
    tokens = []
    position = 0

    def token(kind, value, start):
        line = bisect.bisect_left(newlines, start)
        item = Token(kind, value, line, start - newlines[line - 1])
        tokens.append(item)
        if len(tokens) > MAX_TOKENS:
            fail('source exceeds the 20000-token limit', item)

    def long_string(start):
        opening = LONG.match(text, start)
        closing = ']' + opening.group(1) + ']'
        end = text.find(closing, opening.end())
        if end < 0:
            fail('unterminated long string or comment')
        value = text[opening.end():end].replace('\r\n', '\n').replace('\r', '\n')
        if value.startswith('\n'):
            value = value[1:]
        return value, end + len(closing)

    while position < len(text):
        start = position
        character = text[position]
        if character.isspace():
            position += 1
            continue
        if position == 0 and text.startswith('#!'):
            end = text.find('\n', position)
            position = len(text) if end < 0 else end + 1
            continue
        if text.startswith('--', position):
            position += 2
            if LONG.match(text, position):
                _, position = long_string(position)
            else:
                end = text.find('\n', position)
                position = len(text) if end < 0 else end + 1
            continue
        if LONG.match(text, position):
            value, position = long_string(position)
            token('string', value, start)
            continue
        if character in ('"', "'"):
            quote = character
            position += 1
            parts = []
            while position < len(text) and text[position] != quote:
                character = text[position]
                position += 1
                if character in '\r\n':
                    fail('unescaped newline in quoted string')
                if character != '\\':
                    parts.append(character)
                    continue
                if position >= len(text):
                    fail('unterminated string escape')
                escape = text[position]
                position += 1
                escapes = {'a': '\a', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t', 'v': '\v', '\\': '\\', '"': '"', "'": "'"}
                if escape in escapes:
                    parts.append(escapes[escape])
                elif escape == 'z':
                    while position < len(text) and text[position].isspace():
                        position += 1
                elif escape == '\n':
                    parts.append('\n')
                elif escape == '\r':
                    if position < len(text) and text[position] == '\n':
                        position += 1
                    parts.append('\n')
                elif escape == 'u':
                    match = re.match(r'\{([0-9a-fA-F]{1,6})\}', text[position:])
                    if not match:
                        fail('invalid Unicode escape')
                    value = int(match.group(1), 16)
                    if value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
                        fail('Unicode escape is not a Unicode scalar value')
                    parts.append(chr(value))
                    position += match.end()
                elif escape.isascii() and escape.isdigit() or escape == 'x':
                    pattern = r'[0-9a-fA-F]{2}' if escape == 'x' else r'[0-9]{1,3}'
                    offset = position if escape == 'x' else position - 1
                    match = re.match(pattern, text[offset:])
                    if not match:
                        fail('invalid byte escape')
                    value = int(match.group(), 16 if escape == 'x' else 10)
                    if value > 127:
                        fail('non-ASCII byte escapes are unsupported; use literal UTF-8 or Unicode escapes')
                    parts.append(chr(value))
                    position = offset + match.end()
                else:
                    fail('unsupported string escape')
            if position >= len(text):
                fail('unterminated quoted string')
            position += 1
            token('string', ''.join(parts), start)
            continue
        match = NUMBER.match(text, position)
        if match:
            spelling = match.group()
            value = float(spelling) if any(mark in spelling for mark in '.eE') else int(spelling)
            if not math.isfinite(value) or abs(value) > MAX_INTEGER:
                fail('numbers must be finite and within the safe numeric range')
            if text[match.end():match.end() + 1] in ('x', 'X'):
                fail('hexadecimal numeric literals are unsupported')
            if text.startswith('..', match.end()):
                fail('separate a numeric literal from concatenation with whitespace')
            position = match.end()
            token('number', value, start)
            continue
        match = NAME.match(text, position)
        if match:
            value = match.group()
            position = match.end()
            token(value if value in KEYWORDS else 'name', value, start)
            continue
        symbol = next((item for item in ('...', '..', '//', '==', '~=', '<=', '>=', '::', '<<', '>>') if text.startswith(item, position)), character)
        if symbol not in set('+-*/%^<>=(){}[],;:.#&|~') | {'...', '..', '//', '==', '~=', '<=', '>=', '::', '<<', '>>'}:
            fail('unrecognized source character')
        position += len(symbol)
        token(symbol, symbol, start)
    token('eof', None, len(text))
    return tokens


class Parser:
    def __init__(self, text):
        self.tokens = tokenize(text)
        self.position = 0
        self.depth = 0

    @property
    def current(self):
        return self.tokens[self.position]

    def accept(self, kind):
        if self.current.kind == kind:
            item = self.current
            self.position += 1
            return item
        return None

    def expect(self, kind):
        item = self.accept(kind)
        if item is None:
            fail('expected ' + kind + ', found ' + self.current.kind, self.current)
        return item

    def enter(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            fail('syntax exceeds the nesting limit of 64', self.current)

    def block(self, stop=('eof',)):
        self.enter()
        statements = []
        while self.current.kind not in stop:
            if self.accept(';'):
                continue
            statements.append(self.statement())
            if statements[-1][0] in ('return', 'break'):
                self.accept(';')
                if self.current.kind not in stop:
                    fail('return or break must be the last statement in its block', self.current)
        self.depth -= 1
        return statements

    def names(self):
        names = [self.expect('name').value]
        while self.accept(','):
            names.append(self.expect('name').value)
        if len(set(names)) != len(names):
            fail('duplicate names in the same declaration', self.current)
        return names

    def expressions(self):
        values = [self.expression()]
        while self.accept(','):
            values.append(self.expression())
        return values

    def statement(self):
        origin = self.current
        local = bool(self.accept('local'))
        if self.accept('function'):
            name = self.expect('name').value
            self.expect('(')
            parameters = [] if self.current.kind == ')' else self.names()
            self.expect(')')
            body = self.block(('end',))
            self.expect('end')
            return ('function', name, parameters, body, local, origin)
        if local:
            names = self.names()
            values = self.expressions() if self.accept('=') else []
            return ('assign', names, values, True, origin)
        if self.accept('if'):
            branches = []
            while True:
                condition = self.expression()
                self.expect('then')
                branches.append((condition, self.block(('elseif', 'else', 'end'))))
                if not self.accept('elseif'):
                    break
            otherwise = self.block(('end',)) if self.accept('else') else []
            self.expect('end')
            return ('if', branches, otherwise, origin)
        if self.accept('while'):
            condition = self.expression()
            self.expect('do')
            body = self.block(('end',))
            self.expect('end')
            return ('while', condition, body, origin)
        if self.accept('for'):
            name = self.expect('name').value
            self.expect('=')
            start = self.expression()
            self.expect(',')
            end = self.expression()
            step = self.expression() if self.accept(',') else ('literal', 1)
            self.expect('do')
            body = self.block(('end',))
            self.expect('end')
            return ('for', name, start, end, step, body, origin)
        if self.accept('do'):
            body = self.block(('end',))
            self.expect('end')
            return ('do', body, origin)
        if self.accept('return'):
            values = [] if self.current.kind in (';', 'end', 'else', 'elseif', 'eof') else self.expressions()
            if len(values) > 1:
                fail('multiple return values are unsupported', origin)
            return ('return', values, origin)
        if self.accept('break'):
            return ('break', origin)
        if self.current.kind == 'name' and self.tokens[self.position + 1].kind in ('=', ','):
            names = self.names()
            self.expect('=')
            return ('assign', names, self.expressions(), False, origin)
        value = self.expression()
        if value[0] != 'call':
            fail('expected an assignment or function call; this Lua feature is unsupported', origin)
        return ('call', value, origin)

    def expression(self, minimum=0):
        self.enter()
        item = self.current
        self.position += 1
        if item.kind in ('string', 'number'):
            node = ('literal', item.value)
        elif item.kind in ('nil', 'true', 'false'):
            node = ('literal', {'nil': None, 'true': True, 'false': False}[item.kind])
        elif item.kind in ('-', 'not'):
            node = ('unary', item.kind, self.expression(7))
        elif item.kind == '(':
            node = self.expression()
            self.expect(')')
        elif item.kind == '{':
            fields = []
            while self.current.kind != '}':
                if self.accept('['):
                    key = self.expression()
                    self.expect(']')
                    self.expect('=')
                elif self.current.kind == 'name' and self.tokens[self.position + 1].kind == '=':
                    key = ('literal', self.expect('name').value)
                    self.expect('=')
                else:
                    key = None
                fields.append((key, self.expression()))
                if not (self.accept(',') or self.accept(';')):
                    break
            self.expect('}')
            node = ('table', fields)
        elif item.kind == 'name':
            name = item.value
            if self.accept('.'):
                name += '.' + self.expect('name').value
            if self.accept('('):
                arguments = [] if self.current.kind == ')' else self.expressions()
                self.expect(')')
                node = ('call', name, arguments, item)
            else:
                node = ('variable', name, item)
        else:
            fail('unsupported or invalid expression ' + item.kind, item)
        while self.current.kind in BINARY and BINARY[self.current.kind][0] >= minimum:
            operator = self.current.kind
            precedence, right = BINARY[operator]
            self.position += 1
            node = ('binary', operator, node, self.expression(precedence if right else precedence + 1))
        self.depth -= 1
        return node

    def parse(self):
        statements = self.block()
        self.expect('eof')
        if not statements:
            fail('source contains no supported statements')
        return statements


def data_value(node):
    if node[0] == 'literal':
        return node[1]
    if node[0] == 'unary' and node[1] == '-' and node[2][0] == 'literal' and type(node[2][1]) in (int, float):
        return -node[2][1]
    if node[0] != 'table':
        fail('JSON export accepts only literal values and tables; expressions and calls are never evaluated')
    fields = node[1]
    if all(key is None for key, value in fields):
        values = [data_value(value) for key, value in fields]
        if any(value is None for value in values):
            fail('nil table entries cannot be preserved in a JSON array')
        return values
    result = {}
    for key, value in fields:
        if key is None or key[0] != 'literal' or not isinstance(key[1], str):
            fail('JSON objects require string keys; mixed and numeric-key tables are unsupported')
        if key[1] in result:
            fail('duplicate Lua table keys would overwrite data')
        item = data_value(value)
        if item is None:
            fail('nil table fields cannot be preserved in a JSON object')
        result[key[1]] = item
    return result


def table_json(text):
    parser = Parser(text)
    parser.accept('return')
    node = parser.expression()
    parser.accept(';')
    parser.expect('eof')
    if node[0] != 'table':
        fail('JSON export requires one table, optionally preceded by return')
    return json.dumps(data_value(node), ensure_ascii=False, indent=2, allow_nan=False) + '\n'


PYTHON_RUNTIME = '''import math as _lua_math


def _lua_truth(value):
    return value is not None and value is not False


def _lua_number(value):
    if type(value) not in (int, float) or not _lua_math.isfinite(value) or abs(value) > 9007199254740991:
        raise ValueError("Lua subset requires finite numbers in the safe numeric range")
    return value


def _lua_text(value):
    if value is None:
        return "nil"
    if type(value) is bool:
        return "true" if value else "false"
    return str(value)


def _lua_print(*values):
    print("\\t".join(_lua_text(value) for value in values))


def _lua_unary(operator, value):
    return not _lua_truth(value) if operator == "not" else _lua_number(-_lua_number(value))


def _lua_binary(operator, left, right):
    if operator in ("==", "~="):
        numeric = type(left) in (int, float) and type(right) in (int, float)
        equal = (numeric or type(left) is type(right)) and left == right
        return equal if operator == "==" else not equal
    if operator == "..":
        if type(left) not in (str, int, float) or type(right) not in (str, int, float):
            raise TypeError("Lua concatenation requires strings or numbers")
        return _lua_text(left) + _lua_text(right)
    if operator in ("<", ">", "<=", ">="):
        if not (type(left) is str and type(right) is str):
            _lua_number(left)
            _lua_number(right)
        if operator == "<":
            return left < right
        if operator == ">":
            return left > right
        if operator == "<=":
            return left <= right
        return left >= right
    left, right = _lua_number(left), _lua_number(right)
    if operator == "+":
        value = left + right
    elif operator == "-":
        value = left - right
    elif operator == "*":
        value = left * right
    elif operator == "/":
        value = left / right
    elif operator == "//":
        value = left // right
    elif operator == "%":
        value = left % right
    else:
        value = _lua_math.pow(left, right)
    return _lua_number(value)


def _lua_choose(operator, left, right):
    if operator == "and":
        return right() if _lua_truth(left) else left
    return left if _lua_truth(left) else right()


def _lua_values(values, count):
    return (values + [None] * count)[:count]


def _lua_range(start, stop, step):
    start, stop, step = _lua_number(start), _lua_number(stop), _lua_number(step)
    if step == 0:
        raise ValueError("Lua numeric for step cannot be zero")
    while start <= stop if step > 0 else start >= stop:
        yield start
        start = _lua_number(start + step)


def _lua_builtin(name, *arguments):
    arity = {"math.abs": (1, 1), "math.floor": (1, 1), "math.ceil": (1, 1), "math.sqrt": (1, 1), "math.min": (1, None), "math.max": (1, None)}
    minimum, maximum = arity[name]
    if len(arguments) < minimum or maximum is not None and len(arguments) != maximum:
        raise TypeError("Unsupported math function arity")
    values = [_lua_number(value) for value in arguments]
    functions = {"math.abs": abs, "math.floor": _lua_math.floor, "math.ceil": _lua_math.ceil, "math.sqrt": _lua_math.sqrt, "math.min": min, "math.max": max}
    return _lua_number(functions[name](values) if name in ("math.min", "math.max") else functions[name](*values))
'''


JAVASCRIPT_RUNTIME = '''"use strict";

function _lua_truth(value) {
  return value !== null && value !== false;
}

function _lua_number(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || Math.abs(value) > 9007199254740991) {
    throw new TypeError("Lua subset requires finite numbers in the safe numeric range");
  }
  return value;
}

function _lua_text(value) {
  return value === null ? "nil" : String(value);
}

function _lua_print(...values) {
  console.log(values.map(_lua_text).join("\\t"));
  return null;
}

function _lua_unary(operator, value) {
  return operator === "not" ? !_lua_truth(value) : _lua_number(-_lua_number(value));
}

function _lua_binary(operator, left, right) {
  if (operator === "==" || operator === "~=") {
    return operator === "==" ? left === right : left !== right;
  }
  if (operator === "..") {
    if (!["number", "string"].includes(typeof left) || !["number", "string"].includes(typeof right)) {
      throw new TypeError("Lua concatenation requires strings or numbers");
    }
    return _lua_text(left) + _lua_text(right);
  }
  if (["<", ">", "<=", ">="].includes(operator)) {
    if (typeof left === "string" && typeof right === "string") {
      const first = Array.from(left, character => character.codePointAt(0));
      const second = Array.from(right, character => character.codePointAt(0));
      let difference = first.length - second.length;
      for (let index = 0; index < Math.min(first.length, second.length); index++) {
        if (first[index] !== second[index]) {
          difference = first[index] - second[index];
          break;
        }
      }
      left = difference;
      right = 0;
    } else {
      _lua_number(left);
      _lua_number(right);
    }
    if (operator === "<") return left < right;
    if (operator === ">") return left > right;
    if (operator === "<=") return left <= right;
    return left >= right;
  }
  left = _lua_number(left);
  right = _lua_number(right);
  if (["/", "//", "%"].includes(operator) && right === 0) throw new RangeError("Division by zero");
  let value;
  if (operator === "+") value = left + right;
  else if (operator === "-") value = left - right;
  else if (operator === "*") value = left * right;
  else if (operator === "/") value = left / right;
  else if (operator === "//") value = Math.floor(left / right);
  else if (operator === "%") value = left - Math.floor(left / right) * right;
  else value = left ** right;
  return _lua_number(value);
}

function _lua_choose(operator, left, right) {
  if (operator === "and") return _lua_truth(left) ? right() : left;
  return _lua_truth(left) ? left : right();
}

function _lua_values(values, count) {
  return Array.from({length: count}, (_, index) => index < values.length ? values[index] : null);
}

function* _lua_range(start, stop, step) {
  start = _lua_number(start);
  stop = _lua_number(stop);
  step = _lua_number(step);
  if (step === 0) throw new RangeError("Lua numeric for step cannot be zero");
  while (step > 0 ? start <= stop : start >= stop) {
    yield start;
    start = _lua_number(start + step);
  }
}

function _lua_builtin(name, ...arguments_) {
  const arity = {"math.abs": 1, "math.floor": 1, "math.ceil": 1, "math.sqrt": 1};
  if (arguments_.length < 1 || name in arity && arguments_.length !== arity[name]) {
    throw new TypeError("Unsupported math function arity");
  }
  const values = arguments_.map(_lua_number);
  const functions = {"math.abs": Math.abs, "math.floor": Math.floor, "math.ceil": Math.ceil, "math.sqrt": Math.sqrt, "math.min": Math.min, "math.max": Math.max};
  return _lua_number(functions[name](...values));
}
'''


class Emitter:
    def __init__(self, target):
        self.python = target == 'py'
        self.scopes = [{}]
        self.globals = {}
        self.serial = 0
        self.lines = []
        self.indent = 0
        self.function = 0
        self.loop = 0

    def unique(self):
        self.serial += 1
        return '_v' + str(self.serial)

    def write(self, line):
        self.lines.append('    ' * self.indent + line)

    def bind(self, name, kind='value', global_=False):
        binding = (self.unique(), 0 if global_ else self.function, kind)
        (self.globals if global_ else self.scopes[-1])[name] = binding
        return binding

    def lookup(self, name, origin):
        if '.' in name:
            fail('property access and library values are unsupported', origin)
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name not in self.globals:
            self.bind(name, global_=True)
        return self.globals[name]

    def literal(self, value):
        if self.python:
            return repr(value)
        return json.dumps(value, ensure_ascii=True, allow_nan=False)

    def expression(self, node):
        kind = node[0]
        if kind == 'literal':
            return self.literal(node[1])
        if kind == 'variable':
            binding = self.lookup(node[1], node[2])
            if binding[2] == 'function':
                fail('first-class functions are unsupported', node[2])
            return binding[0]
        if kind == 'table':
            fail('tables are supported only by Lua data table to JSON, not code translation')
        if kind == 'unary':
            return f'_lua_unary({self.literal(node[1])}, {self.expression(node[2])})'
        if kind == 'binary':
            operator, left, right = node[1:]
            first, second = self.expression(left), self.expression(right)
            if operator in ('and', 'or'):
                lazy = 'lambda: ' + second if self.python else '() => ' + second
                return f'_lua_choose({self.literal(operator)}, {first}, {lazy})'
            return f'_lua_binary({self.literal(operator)}, {first}, {second})'
        if kind == 'call':
            name, arguments, origin = node[1:]
            if name == 'print':
                if any('print' in scope for scope in self.scopes) or 'print' in self.globals:
                    fail('shadowing built-in print is unsupported', origin)
                function = '_lua_print'
                prefix = []
            elif name in ('math.abs', 'math.floor', 'math.ceil', 'math.sqrt', 'math.min', 'math.max'):
                if any('math' in scope for scope in self.scopes) or 'math' in self.globals:
                    fail('shadowing the math library is unsupported', origin)
                expected = 1
                if len(arguments) < expected or name not in ('math.min', 'math.max') and len(arguments) != expected:
                    fail('unsupported math function arity', origin)
                function = '_lua_builtin'
                prefix = [self.literal(name)]
            else:
                binding = self.lookup(name, origin)
                if binding[2] != 'function':
                    fail('only declared functions, print and documented math functions can be called', origin)
                function = binding[0]
                prefix = []
            values = prefix + [self.expression(argument) for argument in arguments]
            return function + '(' + ', '.join(values) + ')'
        fail('unsupported source expression')

    def body(self, statements):
        self.scopes.append({})
        self.indent += 1
        if not statements and self.python:
            self.write('pass')
        for statement in statements:
            self.statement(statement)
        self.indent -= 1
        self.scopes.pop()

    def statement(self, node):
        kind = node[0]
        suffix = '' if self.python else ';'
        if kind == 'assign':
            names, values, local, origin = node[1:]
            expressions = [self.expression(value) for value in values]
            bindings = [self.bind(name) if local else self.lookup(name, origin) for name in names]
            for name, binding in zip(names, bindings):
                if name in ('print', 'math'):
                    fail('shadowing built-in print or math is unsupported', origin)
                if binding[2] == 'function':
                    fail('reassigning a function is unsupported', origin)
                if self.function and binding[1] != self.function:
                    fail('assigning captured or global variables inside functions is unsupported', origin)
            temporary = self.unique()
            declaration = '' if self.python else 'const '
            self.write(f'{declaration}{temporary} = _lua_values([{", ".join(expressions)}], {len(names)})' + suffix)
            for index, binding in enumerate(bindings):
                declaration = 'let ' if local and not self.python else ''
                self.write(f'{declaration}{binding[0]} = {temporary}[{index}]' + suffix)
        elif kind == 'call':
            self.write(self.expression(node[1]) + suffix)
        elif kind == 'function':
            name, parameters, statements, local, origin = node[1:]
            if self.function or len(self.scopes) != 1:
                fail('function declarations are supported only at the top level', origin)
            if name in ('print', 'math') or any(parameter in ('print', 'math') for parameter in parameters):
                fail('shadowing built-in print or math is unsupported', origin)
            if not local and name in self.globals:
                fail('global function redefinition or forward reference is unsupported', origin)
            binding = self.bind(name, kind='function', global_=not local)
            self.function = self.serial
            self.scopes.append({})
            arguments = [self.bind(parameter)[0] for parameter in parameters]
            arguments = [argument + ('=None' if self.python else ' = null') for argument in arguments]
            if self.python:
                self.write('def ' + binding[0] + '(' + ', '.join(arguments + ['*_unused']) + '):')
            else:
                self.write(('let ' if local else '') + binding[0] + ' = function(' + ', '.join(arguments) + ') {')
            self.indent += 1
            for statement in statements:
                self.statement(statement)
            self.write('return None' if self.python else 'return null;')
            self.indent -= 1
            if not self.python:
                self.write('};')
            self.scopes.pop()
            self.function = 0
        elif kind == 'if':
            for index, (condition, statements) in enumerate(node[1]):
                value = self.expression(condition)
                if self.python:
                    self.write(('if' if index == 0 else 'elif') + f' _lua_truth({value}):')
                else:
                    self.write(('if' if index == 0 else 'else if') + f' (_lua_truth({value})) {{')
                self.body(statements)
                if not self.python:
                    self.write('}')
            if node[2]:
                self.write('else:' if self.python else 'else {')
                self.body(node[2])
                if not self.python:
                    self.write('}')
        elif kind == 'while':
            condition = self.expression(node[1])
            self.write(f'while _lua_truth({condition}):' if self.python else f'while (_lua_truth({condition})) {{')
            self.loop += 1
            self.body(node[2])
            self.loop -= 1
            if not self.python:
                self.write('}')
        elif kind == 'for':
            arguments = ', '.join(self.expression(value) for value in node[2:5])
            self.scopes.append({})
            binding = self.bind(node[1])[0]
            self.write(f'for {binding} in _lua_range({arguments}):' if self.python else f'for (let {binding} of _lua_range({arguments})) {{')
            self.loop += 1
            self.body(node[5])
            self.loop -= 1
            self.scopes.pop()
            if not self.python:
                self.write('}')
        elif kind == 'do':
            if self.python:
                self.write('if True:')
            else:
                self.write('{')
            self.body(node[1])
            if not self.python:
                self.write('}')
        elif kind == 'return':
            if not self.function:
                fail('top-level return is only supported by Lua data table to JSON', node[-1])
            self.write('return ' + (self.expression(node[1][0]) if node[1] else self.literal(None)) + suffix)
        elif kind == 'break':
            if not self.loop:
                fail('break requires a loop', node[-1])
            self.write('break' + suffix)
        else:
            fail('unsupported statement')

    def emit(self, statements):
        for statement in statements:
            self.statement(statement)
        declarations = [(('' if self.python else 'let ') + value[0] + (' = None' if self.python else ' = null;')) for value in self.globals.values()]
        result = (PYTHON_RUNTIME if self.python else JAVASCRIPT_RUNTIME) + '\n\n' + '\n'.join(declarations + self.lines) + '\n'
        if self.python:
            ast.parse(result)
        return result


def validate_depth(value):
    pending = [(value, 0)]
    while pending:
        node, depth = pending.pop()
        if depth > MAX_DEPTH * 2:
            fail('syntax tree exceeds the nesting limit')
        if isinstance(node, (tuple, list)):
            pending.extend((item, depth + 1) for item in node if isinstance(item, (tuple, list)))


def convert(files, dst, output_format, options, names, identifier):
    expected = {'lua-to-python': 'py', 'lua-to-javascript': 'js', 'lua-table-to-json': 'json'}
    if expected.get(identifier) != output_format:
        fail('unsupported operation or output format')
    path = Path(files[0])
    if path.stat().st_size > MAX_BYTES:
        fail('source exceeds the 1 MiB limit')
    try:
        text = path.read_bytes().decode('utf-8-sig')
    except UnicodeDecodeError:
        fail('source must be valid UTF-8')
    try:
        if identifier == 'lua-table-to-json':
            result = table_json(text)
        else:
            statements = Parser(text).parse()
            validate_depth(statements)
            result = Emitter(output_format).emit(statements)
    except (RecursionError, ValueError, OverflowError, SyntaxError) as error:
        fail('source is invalid or exceeds supported complexity: ' + type(error).__name__)
    Path(dst).write_text(result, encoding='utf-8', newline='')


def looks_like_lua(text):
    try:
        tokens = tokenize(text)
    except Exception:
        return False
    kinds = [token.kind for token in tokens]
    if kinds[0] not in ('local', 'function', 'if', 'while', 'for', 'do', 'return', 'name'):
        return False
    if kinds[0] == 'name' and kinds[1] not in ('(', '=', ',', '.'):
        return False
    if kinds[0] == 'return' and len(kinds) > 1 and kinds[1] == '{':
        return True
    if any(kind == 'local' and kinds[index + 1] in ('name', 'function') for index, kind in enumerate(kinds[:-1])):
        return True
    return 'end' in kinds and any(kind in ('then', 'function', 'do') for kind in kinds)


def register_tools(register):
    for identifier, name, output, description in (
        ('lua-to-python', 'Lua to Python (supported subset)', 'py', 'Translate scalar Lua statements, top-level functions, conditions, while and numeric for loops to Python 3. Runtime helpers preserve Lua truthiness. Tables, modules, metatables, coroutines, Luau and arbitrary libraries are unsupported.'),
        ('lua-to-javascript', 'Lua to JavaScript (supported subset)', 'js', 'Translate the documented scalar Lua subset to ES2020 JavaScript with Lua truthiness helpers. Numeric values are limited to the safe range. Tables, modules, metatables, coroutines and Luau are unsupported.'),
        ('lua-table-to-json', 'Lua data table to JSON', 'json', 'Serialize literal Lua tables without executing code. Accept a table or return table; use pure arrays or string-key objects. Mixed keys, nil entries, duplicate keys and computed expressions are rejected. Empty tables become arrays.')
    ):
        register(identifier, name, 'Developer tools', ('lua', 'txt'), (output,), description, convert, max_size=1)
