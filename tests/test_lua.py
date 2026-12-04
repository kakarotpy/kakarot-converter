import ast
import contextlib
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.app import app
from converters.extended import BY_ID, ExtendedError, detect_format, run_extended
from converters.lua import Emitter, MAX_BYTES, Parser, convert, table_json
from test_api import wait_for


CASES = [
    ('numeric-loop', 'local total = 0\nfor i = 1, 4 do total = total + i end\nprint(total)', '10\n'),
    ('truthiness', 'if 0 then print("zero") end\nif "" then print("empty") end\nprint(not 0, not "", not nil, not false)', 'zero\nempty\nfalse\tfalse\ttrue\ttrue\n'),
    ('short-circuit', 'local value = 0 or 7\nprint(value, false and missing(), nil or "fallback")', None),
    ('lazy-operands', 'local value = 0 or 7\nprint(value, false and (1 / 0), nil or "fallback")', '0\tfalse\tfallback\n'),
    ('branches', 'local x = 3\nif x == 1 then print("one") elseif x == 3 then print("three") else print("other") end', 'three\n'),
    ('recursion', 'local function factorial(n)\nif n <= 1 then return 1 end\nreturn n * factorial(n - 1)\nend\nprint(factorial(5))', '120\n'),
    ('function-defaults', 'function choose(a,b)\nreturn b or a\nend\nprint(choose("A"), choose("A", "B", "C"))', 'A\tB\n'),
    ('implicit-nil-return', 'local function noop()\nlocal value = 1\nend\nprint(noop(), noop() == nil)', 'nil\ttrue\n'),
    ('parallel-assignment', 'local a,b = 1,2\na,b = b,a\nlocal x,y,z = 3\nprint(a,b,x,y,z)', '2\t1\t3\tnil\tnil\n'),
    ('scopes', 'local x=1\ndo local x=x+1 print(x) end\nif true then local x=3 print(x) end\nprint(x)', '2\n3\n1\n'),
    ('while-break', 'local x=0\nwhile x<10 do x=x+1 if x==3 then break end end\nprint(x)', '3\n'),
    ('descending-for', 'local x=0\nfor i=3,1,-1 do x=x+i end\nprint(x)', '6\n'),
    ('evaluated-loop-bounds', 'local limit=3\nlocal total=0\nfor i=1,limit do limit=0 total=total+i end\nprint(total)', '6\n'),
    ('loop-variable-assignment', 'local total=0\nfor i=1,3 do i=8 total=total+i end\nprint(total)', '24\n'),
    ('uninitialized-global', 'print(undeclared)\nundeclared=4\nprint(undeclared)', 'nil\n4\n'),
    ('capture-read', 'local outer=7\nlocal function read() return outer end\nouter=8\nprint(read())', '8\n'),
    ('identifier-renaming', 'local class=2\nlocal let=3\nlocal _lua_print=4\nprint(class+let+_lua_print)', '9\n'),
    ('unicode-and-escapes', 'local text="Bonjour 世界\\nسلام"\nprint(text, "\\u{10400}", "\\065\\x42")', 'Bonjour 世界\nسلام\t\U00010400\tAB\n'),
    ('long-strings-comments', '--[=[ ignored local x = 0 ]=]\nlocal text=[=[\nHello -- literal\nWorld]=]\nprint(text)', 'Hello -- literal\nWorld\n'),
    ('mixed-equality', 'print(false == 0, true == 1, nil == false, 1 == 1.0, "1" == 1)', 'false\tfalse\tfalse\ttrue\tfalse\n'),
    ('unicode-order', 'print("\U00010400" > "\\u{FFFF}", "ab" < "abc", "z" > "a")', 'true\ttrue\ttrue\n'),
    ('math-builtins', 'print(math.abs(-4), math.floor(2.9), math.ceil(2.1), math.min(3,1,2), math.max(3,1,2))', '4\t2\t3\t1\t3\n'),
    ('operator-precedence', 'print(2+3*4, -7//3, -7%3, not false and "yes" or "no", "A" .. "B")', '14\t-3\t2\tyes\tAB\n'),
    ('empty-blocks', 'if false then elseif false then else end\nwhile false do end\ndo end\nprint("done")', 'done\n')
]
VALID_CASES = [case for case in CASES if case[2] is not None]


def generated(source, target, tmp_path):
    original = tmp_path / 'source.lua'
    original.write_text(source, encoding='utf-8')
    destination = tmp_path / ('output.' + target)
    identifier = 'lua-to-python' if target == 'py' else 'lua-to-javascript'
    convert([original], destination, target, {}, ['source.lua'], identifier)
    return destination.read_text(encoding='utf-8')


@pytest.mark.parametrize('name,source,expected', VALID_CASES, ids=[case[0] for case in VALID_CASES])
def test_python_translation_matches_trusted_lua_fixture(name, source, expected, tmp_path):
    output = generated(source, 'py', tmp_path)
    ast.parse(output)
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        exec(compile(output, 'trusted-generated-fixture.py', 'exec'), {})
    assert captured.getvalue() == expected
    interpreter = shutil.which('lua')
    if interpreter:
        result = subprocess.run([interpreter, '-'], input=source, text=True, capture_output=True, timeout=5)
        assert result.returncode == 0, result.stderr
        assert result.stdout == expected


def test_generated_javascript_contains_only_target_source(tmp_path):
    output = generated('local function add(a,b) return a+b end\nprint(add(2,3))', 'js', tmp_path)
    assert 'let _v1 = function(' in output
    assert '_lua_binary("+"' in output
    assert 'local function' not in output
    assert 'eval(' not in output and 'new Function(' not in output
    assert 'require(' not in output and 'import ' not in output


@pytest.mark.parametrize('target', ['py', 'js'])
@pytest.mark.parametrize('source', [
    'local t = {1,2,3}',
    'local value = require("filesystem")',
    'os.execute("touch forbidden")',
    'local x = game:GetService("Players")',
    'local x: number = 3',
    'local x=3\nx += 1',
    'repeat local x=1 until true',
    'for key,value in pairs({}) do print(key) end',
    'local x=1\ngoto label\n::label:: print(x)',
    'local function f(...) return ... end',
    'local function f() return 1,2 end',
    'local function f() local function inner() return 1 end end',
    'local x=0\nfunction mutate() x=1 end',
    'function mutate() newglobal=1 end',
    'local f=function() return 1 end',
    'function f() return 1 end\nlocal g=f',
    'function f() return 1 end\nf=2',
    'local print=2',
    'local math=3\nprint(math.abs(2))',
    'local x=0xFF',
    'local x=9007199254740992',
    'local x=1e999',
    'local x=1..2',
    'local x="\\255"',
    'local x="\\xFF"',
    'local x="\\u{D800}"',
    'local x="unterminated',
    'local x =',
    'if true then print(1)',
    'return 2',
    'break',
    '-- comments only',
    'local x=1\nprint(math.sqrt())',
    'local x=1\nprint(math.abs(1,2))',
    'local x=1\nprint(false and missing())'
])
def test_unsupported_or_invalid_source_fails_without_output(target, source, tmp_path):
    path = tmp_path / 'input.lua'
    path.write_text(source, encoding='utf-8')
    destination = tmp_path / ('output.' + target)
    identifier = 'lua-to-python' if target == 'py' else 'lua-to-javascript'
    with pytest.raises(ExtendedError, match='Lua conversion:'):
        convert([path], destination, target, {}, ['input.lua'], identifier)
    assert not destination.exists()


@pytest.mark.parametrize('source,expected', [
    ('return {name="世界", enabled=true, values={1,-2,3.5}}', {'name': '世界', 'enabled': True, 'values': [1, -2, 3.5]}),
    ('{["a-b"]="value", nested={hello="world"}}', {'a-b': 'value', 'nested': {'hello': 'world'}}),
    ('return {1;2;3;}', [1, 2, 3]),
    ('return {}', []),
    ('return {"-- text", "\\u{10400}", [=[long\nstring]=]}', ['-- text', '\U00010400', 'long\nstring'])
])
def test_literal_table_json_preserves_data(source, expected, tmp_path):
    original = tmp_path / 'table.lua'
    original.write_text(source, encoding='utf-8')
    output = run_extended('lua-table-to-json', [original], 'json', {}, 'lua-data-fixture', ['misleading.dat'])
    try:
        assert json.loads(output.read_text(encoding='utf-8')) == expected
    finally:
        output.unlink(missing_ok=True)


@pytest.mark.parametrize('source', [
    'return {a=1,a=2}', 'return {a=nil}', 'return {1,nil,3}',
    'return {[1]="a"}', 'return {a=1,2}', 'return {[true]="a"}',
    'return {a=1+2}', 'return {a=os.execute("touch forbidden")}',
    'return {a=unknown}', 'return {a=1} print("extra")', 'return 3',
    'local data={a=1}\nreturn data', 'return {["a"]=2,a=3}', 'return {1; a=2}'
])
def test_table_export_rejects_loss_and_executable_expressions(source):
    with pytest.raises(ExtendedError):
        table_json(source)


@pytest.mark.parametrize('source', [
    'local a=' + '(' * 80 + '1' + ')' * 80,
    'do ' * 80 + 'local x=1 ' + 'end ' * 80,
    'local a=1' + '+1' * 200,
    'local a=1\n' * 10001
])
def test_lua_syntax_resource_limits(source, tmp_path):
    with pytest.raises(ExtendedError):
        generated(source, 'py', tmp_path)


def test_lua_bytes_and_encoding_limits(tmp_path):
    path = tmp_path / 'large.lua'
    path.write_bytes(b' ' * (MAX_BYTES + 1))
    with pytest.raises(ExtendedError, match='1 MiB'):
        convert([path], tmp_path / 'out.py', 'py', {}, ['large.lua'], 'lua-to-python')
    path.write_bytes(b'local x="\xff"')
    with pytest.raises(ExtendedError, match='UTF-8'):
        convert([path], tmp_path / 'out.py', 'py', {}, ['bad.lua'], 'lua-to-python')


def test_source_is_never_executed_during_conversion(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('The converter must not start a process')

    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    output = generated('while true do end', 'py', tmp_path)
    assert 'while _lua_truth(True):' in output
    marker = tmp_path / 'private-marker'
    source = f'local command="touch {marker}"\nos.execute(command)'
    with pytest.raises(ExtendedError):
        generated(source, 'py', tmp_path)
    assert not marker.exists()


@pytest.mark.parametrize('source,expected', [
    ('local answer=42\nprint(answer)', 'lua'),
    ('function add(a,b) return a+b end', 'lua'),
    ('return {name="example"}', 'lua'),
    ('print("Hello")', 'txt'),
    ('function hello() { return 1; }', 'txt'),
    ('{"language":"Lua", "example":"local x=1"}', 'json'),
    ('# Lua\n\nA guide to local variables.', 'md')
])
def test_lua_detection_uses_contents_not_filename(source, expected, tmp_path):
    path = tmp_path / 'misleading.lua'
    path.write_text(source, encoding='utf-8')
    assert detect_format(path, 'misleading.lua')[0] == expected


@pytest.mark.parametrize('identifier,target,source', [
    ('lua-to-python', 'py', 'local total=0\nfor i=1,3 do total=total+i end\nprint(total)'),
    ('lua-to-javascript', 'js', 'local value=0\nif value then print("truthy") end'),
    ('lua-table-to-json', 'json', 'return {title="世界", values={1,2}}')
])
def test_lua_inspect_submit_and_download(identifier, target, source):
    client = app.test_client()
    inspection = client.post('/api/v1/inspect', data={'file': (io.BytesIO(source.encode()), 'misleading.upload')})
    assert inspection.status_code == 200
    data = inspection.get_json()
    assert data['format'] == 'lua' and data['signature'] == 'lua-token-structure'
    assert any(item['operation'] == 'extended:' + identifier for item in data['conversions'])
    tool = next(item for item in client.get('/api/v1/tools').get_json()['tools'] if item['id'] == identifier)
    assert tool['available'] and tool['max_recommended_input_mb'] == 1
    response = client.post('/api/v1/convert', data={
        'files': (io.BytesIO(source.encode()), 'misleading.upload'),
        'operation': 'extended:' + identifier, 'options': json.dumps({'output_format': target})
    })
    assert response.status_code == 202
    job = wait_for(client, response.get_json()['job_id'])
    assert job['status'] == 'completed', job
    result = client.get(f"/api/v1/jobs/{job['id']}/result")
    assert result.status_code == 200 and result.data
    assert job['result_name'].endswith('.' + target)
    if target == 'py':
        ast.parse(result.data.decode())
    if target == 'json':
        assert json.loads(result.data)['title'] == '世界'


@pytest.mark.parametrize('identifier,target', [('lua-to-python', 'py'), ('lua-to-javascript', 'js'), ('lua-table-to-json', 'json')])
def test_lua_api_reports_unsupported_features_as_failed_job(identifier, target):
    client = app.test_client()
    source = b'local module = require("unsafe")\nprint(module)'
    response = client.post('/api/v1/convert', data={
        'files': (io.BytesIO(source), 'source.lua'),
        'operation': 'extended:' + identifier, 'options': json.dumps({'output_format': target})
    })
    assert response.status_code == 202
    job = wait_for(client, response.get_json()['job_id'])
    assert job['status'] == 'failed' and 'Lua conversion:' in job['error']
    assert client.get(f"/api/v1/jobs/{job['id']}/result").status_code == 409


def javascript_verification_cases():
    cases = []
    for name, source, expected in VALID_CASES:
        cases.append({'name': name, 'javascript': Emitter('js').emit(Parser(source).parse()), 'expected': expected})
    for name, source in (
        ('division-zero', 'local value=1/0'),
        ('safe-range', 'local value=9007199254740991+1'),
        ('boolean-arithmetic', 'local value=true+1'),
        ('string-arithmetic', 'local value="2"+1'),
        ('zero-loop-step', 'for i=1,3,0 do print(i) end'),
        ('boolean-concatenation', 'print(true .. "x")')
    ):
        cases.append({'name': name, 'javascript': Emitter('js').emit(Parser(source).parse()), 'error': True})
    return cases


@pytest.mark.parametrize('source', [
    'local value=1/0', 'local value=9007199254740991+1',
    'local value=true+1', 'local value="2"+1',
    'for i=1,3,0 do print(i) end', 'print(true .. "x")'
])
def test_generated_python_rejects_unsupported_runtime_values(source, tmp_path):
    output = generated(source, 'py', tmp_path)
    with pytest.raises((ValueError, TypeError, ZeroDivisionError)):
        exec(compile(output, 'trusted-runtime-error-fixture.py', 'exec'), {})


def test_generated_javascript_against_trusted_fixtures_when_node_runs():
    node = shutil.which('node')
    if not node or subprocess.run([node, '--version'], capture_output=True, timeout=5).returncode:
        pytest.skip('Node cannot start here; the same trusted fixture cases are verified separately in V8')
    runner = '''const fs = require("node:fs");
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
for (const item of cases) {
  const lines = [];
  let error;
  try {
    new Function("console", item.javascript)({log: value => lines.push(value)});
  } catch (failure) {
    error = failure;
  }
  if (item.error) {
    if (!error) throw new Error("Expected runtime rejection: " + item.name);
  } else {
    if (error) throw error;
    const actual = lines.length ? lines.join("\\n") + "\\n" : "";
    if (actual !== item.expected) throw new Error("Output mismatch: " + item.name);
  }
}
process.stdout.write(String(cases.length));'''
    cases = javascript_verification_cases()
    result = subprocess.run([node, '-e', runner], input=json.dumps(cases), text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert result.stdout == str(len(cases))


if __name__ == '__main__':
    print(json.dumps(javascript_verification_cases(), ensure_ascii=False))
