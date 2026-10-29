#!/usr/bin/env python3
"""Configure this repo's OIDC deployment identity, never a long-lived cloud key.

Uses the operator's existing Alibaba Cloud CLI profile and GitHub CLI login.
Existing identities are checked before reuse; mismatched policies are preserved.
"""
import argparse
import hashlib
import json
import re
import ssl
import subprocess
from urllib.parse import unquote

ISSUER = 'https://token.actions.githubusercontent.com'
AUDIENCE = 'sts.aliyuncs.com'
PROVIDER = 'yanluai-github'
ROLE = 'yanluai-github-deploy'
POLICY = 'YanluaiGithubWorkbenchDeploy'


def call(args, *, body=None, missing=False):
    p = subprocess.run(args, input=json.dumps(body) if body is not None else None,
                       capture_output=True, text=True)
    if p.returncode:
        message = p.stderr + p.stdout
        if missing and any(v in message.lower() for v in ['notexist', 'not exist', 'nosuch', 'http 404']):
            return None
        raise RuntimeError(message[-2500:])
    return json.loads(p.stdout) if p.stdout.strip() else {}


def policy_json(value):
    return json.loads(unquote(value)) if isinstance(value, str) else value


def issuer_fingerprint():
    # Follow Alibaba Cloud's documented last-certificate SHA1 procedure, while
    # requiring both a trusted certificate chain and the correct HTTPS hostname.
    result = subprocess.run(['openssl', 's_client', '-connect', 'token.actions.githubusercontent.com:443',
        '-servername', 'token.actions.githubusercontent.com', '-showcerts', '-verify_return_error',
        '-verify_hostname', 'token.actions.githubusercontent.com'], input='', capture_output=True,
        text=True, timeout=30, check=True)
    certificates = re.findall(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----', result.stdout, re.S)
    if len(certificates) < 2:
        raise ValueError('Cannot identify the HTTPS CA certificate')
    return hashlib.sha1(ssl.PEM_cert_to_DER_cert(certificates[-1])).hexdigest()


def oidc_subject_prefix(repository, settings):
    if settings.get('use_default') is not True:
        raise ValueError('Custom GitHub OIDC subjects require an explicit trust-policy review')
    if settings.get('use_immutable_subject'):
        expected = f"repo:{repository['owner']['login']}@{repository['owner']['id']}/{repository['name']}@{repository['id']}"
    else:
        expected = 'repo:' + repository['full_name']
    if settings.get('sub_claim_prefix', expected) != expected:
        raise ValueError('GitHub OIDC subject does not match this repository identity')
    return expected


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile', default='yanluai-hk')
    p.add_argument('--region', default='cn-hongkong')
    p.add_argument('--instance-id', required=True)
    p.add_argument('--repository', default='XIANGLONGYAN/baoyan-platform')
    args = p.parse_args()
    cloud = ['aliyun', '--profile', args.profile]
    account = call(cloud + ['sts', 'GetCallerIdentity'])['AccountId']
    repository = call(['gh', 'api', 'repos/' + args.repository])
    repo = repository['full_name']
    if repo != args.repository:
        raise ValueError('Repository identity must match its canonical name')
    subject_settings = call(['gh', 'api', f'repos/{repo}/actions/oidc/customization/sub'])
    subject_prefix = oidc_subject_prefix(repository, subject_settings)
    instance_arn = f'acs:ecs:{args.region}:{account}:instance/{args.instance_id}'
    provider = call(cloud + ['ims', 'GetOIDCProvider', '--OIDCProviderName', PROVIDER], missing=True)
    if provider is None:
        provider = call(cloud + ['ims', 'CreateOIDCProvider', '--OIDCProviderName', PROVIDER,
                         '--IssuerUrl', ISSUER, '--ClientIds', AUDIENCE,
                         '--Fingerprints', issuer_fingerprint(),
                         '--Description', 'GitHub Actions identity for Yanlu AI team trial'])
    identity = provider['OIDCProvider']
    if identity['IssuerUrl'] != ISSUER:
        raise ValueError('Existing provider has a different issuer')
    provider_arn = identity['Arn']
    trust = {'Version': '1', 'Statement': [{
        'Effect': 'Allow', 'Action': 'sts:AssumeRole', 'Principal': {'Federated': [provider_arn]},
        'Condition': {'StringEquals': {
            'oidc:iss': ISSUER, 'oidc:aud': AUDIENCE,
            'oidc:sub': [f'{subject_prefix}:ref:refs/heads/main', f'{subject_prefix}:ref:refs/heads/feat/frontend-workbench'],
        }},
    }]}
    role = call(cloud + ['ram', 'GetRole', '--RoleName', ROLE], missing=True)
    if role is None:
        role = call(cloud + ['ram', 'CreateRole', '--RoleName', ROLE, '--MaxSessionDuration', '3600',
                      '--Description', 'Yanlu AI GitHub Actions deployment to one Hong Kong instance',
                      '--AssumeRolePolicyDocument', json.dumps(trust)])
    existing_trust = policy_json(role['Role']['AssumeRolePolicyDocument'])
    if existing_trust != trust:
        legacy = json.loads(json.dumps(trust))
        legacy['Statement'][0]['Condition']['StringEquals']['oidc:sub'] = [
            f'repo:{repo}:ref:refs/heads/main', f'repo:{repo}:ref:refs/heads/feat/frontend-workbench']
        if existing_trust != legacy or not subject_settings.get('use_immutable_subject'):
            raise ValueError('Existing role trust differs; review it before changing access')
        # Upgrade only this tool's exact former policy, preserving GitHub's
        # immutable owner/repository IDs instead of weakening GitHub settings.
        call(cloud + ['ram', 'UpdateRole', '--RoleName', ROLE,
                      '--NewAssumeRolePolicyDocument', json.dumps(trust)])
        verified = call(cloud + ['ram', 'GetRole', '--RoleName', ROLE])
        if policy_json(verified['Role']['AssumeRolePolicyDocument']) != trust:
            raise ValueError('Updated role trust did not match the expected repository identity')
    role_arn = role['Role']['Arn']
    permissions = {'Version': '1', 'Statement': [
        {'Effect': 'Allow', 'Action': ['ecs:DescribeInstances', 'ecs:DescribeCloudAssistantStatus'], 'Resource': '*'},
        {'Effect': 'Allow', 'Action': ['ecs:StartTerminalSession', 'ecs-workbench:LoginECSInstance',
                                     'ecs-workbench:EndSessions'], 'Resource': instance_arn},
    ]}
    policy = call(cloud + ['ram', 'GetPolicy', '--PolicyType', 'Custom', '--PolicyName', POLICY], missing=True)
    if policy is None:
        call(cloud + ['ram', 'CreatePolicy', '--PolicyName', POLICY,
                       '--Description', 'Workbench command and file transfer for the Yanlu AI instance only',
                       '--PolicyDocument', json.dumps(permissions)])
    else:
        version = call(cloud + ['ram', 'GetPolicyVersion', '--PolicyType', 'Custom', '--PolicyName', POLICY,
                               '--VersionId', policy['Policy']['DefaultVersion']])
        if policy_json(version['PolicyVersion']['PolicyDocument']) != permissions:
            raise ValueError('Existing deployment permissions differ; review before changing access')
    try:
        call(cloud + ['ram', 'AttachPolicyToRole', '--PolicyType', 'Custom', '--PolicyName', POLICY, '--RoleName', ROLE])
    except RuntimeError as error:
        if 'EntityAlreadyExists.Role.Policy' not in str(error):
            raise
    values = {'YANLUAI_INSTANCE_ID': args.instance_id, 'YANLUAI_OIDC_PROVIDER_ARN': provider_arn,
              'YANLUAI_DEPLOY_ROLE_ARN': role_arn}
    for name, value in values.items():
        endpoint = f'repos/{repo}/actions/variables'
        current = call(['gh', 'api', endpoint + '/' + name], missing=True)
        if current is not None and current['value'] != value:
            raise ValueError('Existing repository variable differs: ' + name)
        if current is None:
            call(['gh', 'api', '--method', 'POST', endpoint, '--input', '-'], body={'name': name, 'value': value})
    print(json.dumps({'repository': repo, 'region': args.region, 'role': ROLE,
                      'trusted_branches': ['main', 'feat/frontend-workbench'],
                      'instance_id': args.instance_id, 'long_lived_keys_created': False}))


if __name__ == '__main__':
    main()
