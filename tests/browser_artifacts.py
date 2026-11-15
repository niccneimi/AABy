"""Capture real browser frames and V8 coverage; never accesses credentials."""
import base64
import io
import json
import threading
import time
import re
from pathlib import Path

from PIL import Image


def screenshot(tools, path):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(base64.b64decode(tools.call('Page.captureScreenshot',{'format':'png'})['data']))
    bounds=tools.evaluate("""(() => {
      const s=document.querySelector('#aaby-panel')?.shadowRoot;
      const union=nodes=>{
        const r=nodes.filter(Boolean).map(e=>e.getBoundingClientRect()).filter(r=>r.width&&r.height);
        if(!r.length)return null;
        const x=Math.max(0,Math.min(...r.map(a=>a.x))-5),y=Math.max(0,Math.min(...r.map(a=>a.y))-5);
        return [x,y,Math.min(innerWidth,Math.max(...r.map(a=>a.right))+5)-x,Math.min(innerHeight,Math.max(...r.map(a=>a.bottom))+5)-y];
      };
      return {assistant_overview:union(s?[s.querySelector('#goal'),s.querySelector('#status'),s.querySelector('#stages')]:[]),
        assistant_next:union(s?[s.querySelector('#next'),s.querySelector('#mentor')]:[]),
        access:union([document.querySelector('.access-card')])};
    })()""")
    index=path.parent/'layout.json'
    data=json.loads(index.read_text(encoding='utf-8')) if index.exists() else {}
    data[path.name]=bounds
    index.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


class Recorder:
    def __init__(self, tools, path):
        self.tools,self.path=tools,path
        self.stopped=threading.Event()
        self.thread=None
        self.error=None

    def start(self):
        import imageio_ffmpeg  # Fail synchronously if artifact dependencies are missing.
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.thread=threading.Thread(target=self.record,daemon=True)
        self.thread.start()

    def record(self):
        import imageio_ffmpeg
        writer=imageio_ffmpeg.write_frames(str(self.path),(1440,1000),fps=4,codec='libx264',pix_fmt_in='rgb24',macro_block_size=1,output_params=['-crf','24'])
        writer.send(None)
        try:
            while not self.stopped.is_set():
                started=time.monotonic()
                data=self.tools.call('Page.captureScreenshot',{'format':'jpeg','quality':75})['data']
                with Image.open(io.BytesIO(base64.b64decode(data))) as im:
                    writer.send(im.convert('RGB').tobytes())
                self.stopped.wait(max(0,0.25-(time.monotonic()-started)))
        except Exception as error:
            self.error=type(error).__name__
        finally: writer.close()

    def stop(self):
        self.stopped.set()
        if self.thread: self.thread.join(timeout=10)
        if self.error: raise RuntimeError('Browser recording failed: '+self.error)


def save_coverage(sessions,path):
    files={}
    for tools,scripts in sessions:
        for script in scripts:
            name=script['url'].rsplit('/',1)[-1]
            is_page=script['url']=='http://127.0.0.1:8001/'
            if not is_page and (not script['url'].startswith('chrome-extension://') or name not in {'background.js','content.js','snapshot.js','progress.js'}): continue
            # Source is the same local unpacked extension loaded by this test; using it
            # also retains coverage from execution contexts disposed during reload.
            if is_page:
                name='demo-page.js'
                source=re.search(r'<script>(.*?)</script>',Path('src/aaby/demo.html').read_text(encoding='utf-8'),re.S).group(1)
            else: source=Path('extension',name).read_text(encoding='utf-8-sig')
            ranges=[r for fn in script['functions'] for r in fn['ranges']]
            total,covered=[],[]
            offset=0
            for number,line in enumerate(source.splitlines(keepends=True),1):
                positions=[offset+i for i,char in enumerate(line) if not char.isspace()]
                offset+=len(line)
                if not positions or line.lstrip().startswith(('//','/*','*')): continue
                counts=[]
                for pos in positions:
                    matches=[r for r in ranges if r['startOffset']<=pos<r['endOffset']]
                    if matches: counts.append(min(matches,key=lambda r:r['endOffset']-r['startOffset'])['count'])
                if counts:
                    total.append(number)
                    if any(counts): covered.append(number)
            previous=files.get(name,{'executable_lines':[],'covered_lines':[]})
            files[name]={'executable_lines':sorted(set(total)|set(previous['executable_lines'])),
                         'covered_lines':sorted(set(covered)|set(previous['covered_lines']))}
    # Count files missing from capture as uncovered, never silently exclude background code.
    for name in ('background.js','content.js','snapshot.js','progress.js','demo-page.js'):
        if name not in files:
            source=(re.search(r'<script>(.*?)</script>',Path('src/aaby/demo.html').read_text(),re.S).group(1)
                    if name=='demo-page.js' else Path('extension',name).read_text(encoding='utf-8-sig'))
            lines=source.splitlines()
            files[name]={'executable_lines':[i for i,l in enumerate(lines,1) if l.strip()],'covered_lines':[]}
    total=sum(len(f['executable_lines']) for f in files.values())
    covered=sum(len(f['covered_lines']) for f in files.values())
    report={'method':'V8 precise range counts projected to non-comment source lines','files':files,
            'covered_lines':covered,'executable_lines':total,'percent':round(100*covered/total,2)}
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2),encoding='utf-8')
