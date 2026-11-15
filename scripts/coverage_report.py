"""Combine Python line coverage with V8 JavaScript line coverage."""
import json
import shutil
from pathlib import Path
from xml.etree import ElementTree


def main():
    root=ElementTree.parse('coverage.xml').getroot()
    js=json.loads(Path('artifacts/reports/javascript-coverage.json').read_text())
    py_total=int(root.attrib['lines-valid']); py_hit=int(root.attrib['lines-covered'])
    total=py_total+js['executable_lines'];hit=py_hit+js['covered_lines']
    report={'python':{'covered':py_hit,'total':py_total,'percent':round(100*py_hit/py_total,2)},
            'javascript':{'covered':js['covered_lines'],'total':js['executable_lines'],'percent':js['percent']},
            'combined':{'covered':hit,'total':total,'percent':round(100*hit/total,2)},
            'scope':'src/aaby Python; extension JavaScript; inline demo page JavaScript. Tests, dependencies, build scripts, HTML/CSS excluded.',
            'javascript_method':js['method'], 'note':'Line coverage, not branch coverage; multiple statements on one line can be partially exercised.'}
    target=Path('artifacts/reports');target.mkdir(parents=True,exist_ok=True)
    shutil.copy2('coverage.xml',target/'python-coverage.xml')
    (target/'coverage-summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
    if report['combined']['percent']<=80: raise SystemExit('Combined coverage must exceed 80%')


if __name__=='__main__': main()
