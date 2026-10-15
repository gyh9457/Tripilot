#!/usr/bin/env python3
"""Forward the real deploy entry point to an exact disposable Compose project."""
import json
import os
import re
import subprocess
import sys


def compose_arguments(arguments, project, overlays):
    if not re.fullmatch(r'tripilot-verify-ops-(?:source|restore)-[a-f0-9]{12}', project):
        raise ValueError('Only disposable operations projects are allowed')
    if arguments[:1] != ['compose'] or arguments[1:3] != ['--project-name', project]:
        raise ValueError('Deployment attempted a different project')
    # The existing deploy entry point always supplies one explicit base file.
    if arguments[3:4] != ['--env-file'] or arguments[5:6] != ['-f'] or len(arguments) < 8:
        raise ValueError('Unexpected deployment Compose invocation')
    addition = [part for path in overlays for part in ('-f', path)]
    return arguments[:7] + addition + arguments[7:]


def main():
    real = os.environ['OPS_REAL_DOCKER']
    project = os.environ['OPS_PROJECT']
    args = sys.argv[1:]
    if args[:1] == ['compose']:
        overlays = json.loads(os.environ['OPS_OVERLAYS'])
        original = args
        args = compose_arguments(args, project, overlays)
        if original[7:9] == ['config', '--images'] and len(original) > 9:
            # Test-only namespace guards add dependencies. Project selected services'
            # actual normalized images; never substitute invented IDs or health results.
            query = compose_arguments(original[:7] + ['--profile', 'operations', 'config', '--format', 'json'], project, overlays)
            raw = subprocess.check_output([real, *query], text=True)
            services = json.loads(raw)['services']
            print('\n'.join(services[name]['image'] for name in original[9:]))
            return 0
    elif args[:2] == ['image', 'inspect']:
        if args[-1] not in json.loads(os.environ['OPS_IMAGES']):
            raise ValueError('Unapproved image inspection')
    elif args[:1] == ['ps']:
        if f'label=com.docker.compose.project={project}' not in args:
            raise ValueError('Unscoped container listing')
    elif args[:1] in (['stop'], ['rm']):
        name = args[-1]
        label = subprocess.check_output([real, 'inspect', '--format',
            '{{index .Config.Labels "com.docker.compose.project"}}', name], text=True).strip()
        if label != project:
            raise ValueError('Unowned container mutation')
    else:
        raise ValueError('Unexpected deployment Docker command')
    return subprocess.call([real, *args])


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (KeyError, ValueError, subprocess.SubprocessError):
        print('Disposable deployment adapter rejected operation', file=sys.stderr)
        raise SystemExit(1) from None
