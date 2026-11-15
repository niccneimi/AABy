"""Generate local PostgreSQL credentials without printing them or replacing API keys."""
import argparse
import re
import secrets
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rotate-container', action='append', default=[],
                        help='Existing local PostgreSQL container whose aaby password must change')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    target = root / '.env'
    content = target.read_text(encoding='utf-8-sig') if target.exists() else (root / '.env.example').read_text(encoding='utf-8')
    match = re.search(r'^AABY_POSTGRES_PASSWORD=(.*)$', content, re.MULTILINE)
    existing = match.group(1).strip().strip('\"\'') if match else ''
    password = existing or secrets.token_hex(32)
    if not re.fullmatch(r'[a-f0-9]{64}', password):
        raise SystemExit('Existing password is not a generated hex value; keep it or explicitly rotate the database.')

    values = {
        'AABY_POSTGRES_PASSWORD': password,
        'AABY_DATABASE_URL': f'postgresql+pg8000://aaby:{password}@127.0.0.1:5432/aaby',
    }
    for key, value in values.items():
        pattern = rf'^{key}=.*$'
        if re.search(pattern, content, re.MULTILINE):
            content = re.sub(pattern, lambda _: f'{key}={value}', content, flags=re.MULTILINE)
        else:
            content = content.rstrip('\n') + f'\n{key}={value}\n'
    target.write_text(content, encoding='utf-8')
    print('Local database credentials saved to ignored .env. No credential values printed.')
    for container in args.rotate_container:
        # Save first so even a partial failure can be retried with the same password.
        # Hex-only generated value; SQL goes over stdin, never command arguments or logs.
        result = subprocess.run(
            ['docker', 'exec', '-i', container, 'psql', '-U', 'aaby', '-d', 'postgres', '-v', 'ON_ERROR_STOP=1', '-q'],
            input=f"ALTER ROLE aaby WITH PASSWORD '{password}';\n", text=True, capture_output=True)
        if result.returncode:
            raise SystemExit(f'Password rotation failed for {container}; rerun after checking the container. .env retains the new credential.')
    if args.rotate_container:
        print('Existing database password rotated; recreate API/demo containers to load the new setting.')


if __name__ == '__main__':
    main()
