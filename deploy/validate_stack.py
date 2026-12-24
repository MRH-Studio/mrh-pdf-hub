"""Validate the current single-container Compose configuration without deploying."""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config-only', action='store_true', required=True)
    parser.add_argument('--compose')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as scratch:
        env = {k:v for k,v in os.environ.items() if not k.startswith(('COMPOSE_', 'MRH_DEPLOY_'))}
        env.update(MRH_DATA_DIR=scratch, MRH_PROXY_PORT='18746', DATA_KEY=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(), MONGO_URI='mongodb+srv://fixture:fixture@config.mongodb.net/mrh_ci', PUBLIC_ORIGIN='https://example.invalid')
        command = [args.compose] if args.compose else ['docker','compose']
        result = subprocess.run(command + ['-f', str(root/'compose.yaml'), 'config','--format','json'], env=env, capture_output=True, text=True, check=True)
        cfg = json.loads(result.stdout)
        assert set(cfg['services']) == {'app'}
        app = cfg['services']['app']
        assert len(app['ports']) == 1 and app['ports'][0]['host_ip'] == '127.0.0.1' and app['ports'][0]['target'] == 8000
        assert len(app['volumes']) == 1 and app['volumes'][0]['source'] == scratch and app['volumes'][0]['target'] == '/data/mrh'
        assert app['read_only'] and app['healthcheck']['test']
        assert app['environment']['MRH_WORKER_SLOTS'] == '1'
        print('Single-container configuration validated')


if __name__ == '__main__':
    main()
