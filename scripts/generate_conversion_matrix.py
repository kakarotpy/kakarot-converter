import argparse
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app import TOOLS
from converters.extended import public_registry


def report(tests=None):
    converters=public_registry()
    verification={}
    summary=None
    if tests:
        root=ET.parse(tests).getroot()
        cases=root.findall('.//testcase')
        for case in cases:
            if case.attrib.get('name','').startswith('test_enabled_converters_accept_content_detected_fixture_and_cleanup['):
                identifier=case.attrib['name'].split('[',1)[1][:-1]
                verification[identifier]='failed' if case.find('failure') is not None or case.find('error') is not None else 'skipped' if case.find('skipped') is not None else 'passed'
        summary={'tests':len(cases),'failures':sum(case.find('failure') is not None or case.find('error') is not None for case in cases),'skipped':sum(case.find('skipped') is not None for case in cases)}
        summary['passed']=summary['tests']-summary['failures']-summary['skipped']
    for item in converters: item['verification_status']=verification.get(item['id'],'not-run')
    return {'generated_at':datetime.now(timezone.utc).isoformat(),'test_summary':summary,'converters': converters, 'tools': TOOLS}


def markdown(data):
    lines=['# Runtime conversion matrix','', 'Generated from the registered implementations and runtime dependency status.','', '| Name | Category | Inputs | Outputs | Status | Test | Requirements |','|---|---|---|---|---|---|---|']
    for item in data['converters']:
        inputs=', '.join(item['input_formats'])
        outputs=', '.join(item['output_formats'])
        status='available' if item['available'] else 'unavailable'
        requirements=', '.join(item['missing_dependencies'] or item['required_dependencies'])
        lines.append(f"| {item['name']} | {item['category']} | {inputs} | {outputs} | {status} | {item['verification_status']} | {requirements} |")
    lines.extend(['','## Existing tools',''])
    for item in data['tools']:
        lines.append(f"- {item['name']} ({item['category']}): {'available' if item['available'] else 'unavailable'}")
    return '\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--json',default='docs/conversion-matrix.json')
    parser.add_argument('--markdown',default='docs/conversion-matrix.md')
    parser.add_argument('--tests',help='JUnit XML report from the real test run')
    args=parser.parse_args()
    data=report(args.tests)
    Path(args.json).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    Path(args.markdown).write_text(markdown(data),encoding='utf-8')


if __name__=='__main__': main()
