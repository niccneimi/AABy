"""Build a product PDF and a reviewable ZIP from explicit allowlisted paths."""
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/submission'


def deck():
    from presentation import build
    OUT.mkdir(parents=True, exist_ok=True)
    build(OUT/'AABy-presentation.pdf')


def package():
    target=ROOT/'artifacts/AABy-submission.zip'
    roots=['README.md','TASKS.md','pyproject.toml','requirements.lock','requirements-artifacts.lock',
           'Dockerfile','compose.yaml','compose.verify.yaml','compose.dev.yaml','.dockerignore','.gitignore','.env.example',
           'src','tests','scripts','docs','extension','.github','artifacts/submission','artifacts/reports','artifacts/screenshots']
    paths=[]
    for item in roots:
        p=ROOT/item
        if p.is_file(): paths.append(p)
        elif p.exists(): paths.extend(f for f in p.rglob('*') if f.is_file())
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
        for p in sorted(set(paths)):
            if any(part in {'__pycache__','.venv','.git','data'} or part.endswith('.egg-info') for part in p.relative_to(ROOT).parts): continue
            archive.write(p,p.relative_to(ROOT))
    print('Built',target.relative_to(ROOT))


if __name__=='__main__':
    deck();package()
