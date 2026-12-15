import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
TOMO = ROOT / 'monitoring/grafana-prometheus/tomo/connect-tomo.sh'
LDAP = ROOT / 'security/ldap/keycloak-federation'
DIAG = ROOT / 'troubleshooting/diagnostic-commands/kamiwaza-diagnostics.sh'


def run(script, commands, *args, **env):
    return subprocess.run(
        ['bash', '-c', commands + '\nsource "$0" "$@"', str(script), *args],
        capture_output=True, text=True, timeout=10,
        env=dict(PATH='/usr/bin:/bin', KUBECONFIG='/dev/null', **env),
    )


class WorkstationChecks(unittest.TestCase):
    def test_discovery_failure_never_prunes(self):
        result = run(TOMO, '''
kubectl() {
  case "$*" in
    *'get extensions.'*) return 1;;
    *' get '*) echo installed;;
    *) echo "unexpected mutation: $*" >&2; return 1;;
  esac
}''')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('unexpected mutation', result.stderr)

    def test_same_extension_in_two_namespaces(self):
        names = set()
        for namespace in ('one', 'two'):
            with tempfile.TemporaryDirectory() as tmp:
                capture = Path(tmp) / 'scrape.yaml'
                result = run(TOMO, '''
kubectl() {
  case "$*" in
    *'get extensions.'*) echo shared;;
    *'get pods'*) echo 'unexpected database discovery' >&2; return 1;;
    'apply -f -') cat > "$CAPTURE";;
    *) return 1;;
  esac
}''', '--namespace', namespace, CAPTURE=str(capture))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('unexpected database discovery', result.stderr)
                policy, monitor = yaml.safe_load_all(capture.read_text())
                self.assertEqual(policy['metadata']['namespace'], namespace)
                self.assertEqual(monitor['spec']['namespaceSelector']['matchNames'], [namespace])
                names.add(monitor['metadata']['name'])
        self.assertEqual(len(names), 2)

    def test_cleanup_respects_replacement_and_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt'
            receipt.write_text('Job tool-check original\n')
            for current in ('original', 'replacement', ''):
                result = run(ROOT / 'extensions/remove-check.sh', '''
kubectl() {
  case "$*" in
    *'get jobs tool-check'*) echo "$CURRENT";;
    'delete --raw /apis/batch/v1/namespaces/kw-tool-sandbox/jobs/tool-check -f -')
      jq -er '.preconditions.uid' >&2;;
    *) return 1;;
  esac
}''', 'kw-tool-sandbox', str(receipt), CURRENT=current)
                self.assertEqual(result.returncode == 0, current != 'replacement')
                self.assertEqual('original' in result.stderr, current == 'original')

    def test_ambiguous_platform_selection_stops_before_diagnostics(self):
        for names in ('', 'one\ntwo'):
            result = run(DIAG, 'kubectl() { printf "%s" "$NAMES"; }', NAMES=names)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('expected exactly one platform', result.stderr)
            self.assertNotIn('=== Operator', result.stdout)

    def test_unavailable_manager_and_denied_discovery(self):
        result = run(DIAG, '''
timeout() { return 1; }
kubectl() {
  case "$*" in
    *'get deployment'*jsonpath*) echo 0/2;;
    *'get modeldeployments.'*|*'get pods'*) return 1;;
    *'get endpointslices.'*) echo endpoint;;
  esac
}''', KAMIWAZA_PLATFORM='lab')
        self.assertNotEqual(result.returncode, 0)
        for check in ('kamiwaza-platform-operator ready 0/2', 'cannot list Pods', 'cannot list ModelDeployments'):
            self.assertIn('[FAIL] ' + check, result.stdout)
        self.assertNotIn('[OK] no ModelDeployments', result.stdout)

    def test_database_probe_deadline_names_the_pod(self):
        result = run(DIAG, """
kubectl() { :; }
timeout() { return 124; }
""", KAMIWAZA_PLATFORM='lab')
        self.assertNotEqual(result.returncode, 0)
        for pod in ('core-etcd-0', 'core-postgres-0', 'keycloak-postgres-0'):
            self.assertIn(f'{pod}: database probe timed out', result.stdout)

    def test_missing_database_is_not_a_disabled_component(self):
        result = run(DIAG, """
timeout() { return 1; }
kubectl() {
  case "$*" in
    *'get pod '*) return 1;;
    *'identityAndAccess'*) echo DisabledByPlan;;
    *'durableData'*) echo Ready;;
  esac
}""", KAMIWAZA_PLATFORM='lab')
        self.assertIn('missing or unreadable database Pod: core-postgres-0', result.stdout)
        self.assertIn('disabled by plan; skipping keycloak-postgres-0', result.stdout)

    def test_remote_apply_does_not_use_cluster_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.check_remote(tmp)

    def check_remote(self, tmp):
        for credentials in ({}, {'KEYCLOAK_ADMIN_PASSWORD': 'offline'}):
            result = run(LDAP / 'apply-keycloak-ldap.sh', """
kubectl() { echo cluster >> calls; }
curl() { echo network >> calls; }
cd "$TEST_DIR"
""", KEYCLOAK_URL='https://example.invalid', TEST_DIR=tmp, **credentials)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(tmp) / 'calls').exists())

    def test_remote_tls_exception_refused_before_setup(self):
        result = run(LDAP / 'keycloak-declarative-common.sh', '''
kubectl() { echo 'unexpected read' >&2; }
trap 'kc_decl_load_env apply || exit 10' EXIT
''', KEYCLOAK_INSECURE_TLS='1', KEYCLOAK_URL='https://example.invalid')
        self.assertEqual(result.returncode, 10)
        self.assertIn('restricted to the localhost', result.stderr)

    def test_explicit_false_and_invalid_federation_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'manifest.json'
            for value in (False, True, 'false', None):
                path.write_text(json.dumps({'apply': {'sync_after_apply': value},
                                            'revert': {'remove_imported_users_before_delete': value}}))
                result = run(LDAP / 'keycloak-declarative-common.sh', """
trap 'DECL_ROOT=$TEST_ROOT; load_manifest; echo "$sync_enabled $removal_enabled"' EXIT
""", TEST_ROOT=tmp)
                if isinstance(value, bool):
                    self.assertEqual(result.stdout.strip(), f'{value} {value}'.lower())
                else:
                    self.assertNotEqual(result.returncode, 0)

    def test_fixture_groups_must_be_empty(self):
        for endpoint in ('members', 'children', 'role-mappings/realm'):
            result = run(LDAP / 'keycloak-declarative-common.sh', """
check() {
  load_manifest
  find_group_id_by_path() { echo "${2#/}"; }
  kc_curl() {
    case "$*" in
      *"/groups/user/$ENDPOINT"*) echo '[{}]';;
      *) echo '[]';;
    esac
  }
  check_fixture_groups offline || exit 11
}
trap check EXIT
""", ENDPOINT=endpoint, KEYCLOAK_URL='https://localhost:8443')
            self.assertEqual(result.returncode, 11, result.stderr)
            self.assertIn('Require empty group', result.stderr)

    def test_provider_collision_and_changed_receipt_stop_before_writes(self):
        commands = '''
curl() {
  case "$*" in
    *'/protocol/openid-connect/token'*) echo '{"access_token":"offline"}';;
    *'-X '*) echo 'unexpected write' >&2; return 1;;
    *'/components'*) echo '[{"name":"Enterprise LDAP","id":"other"}]';;
    *) echo '{"id":"realm"}';;
  esac
}'''
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'run'
            for action in ('apply', 'revert'):
                if action == 'revert':
                    state.mkdir()
                    (state / 'provider').write_text(json.dumps(dict(url='https://localhost:8443', realm='realm', provider='first')))
                    (state / 'grants').write_text('{"group":"g","role":"r"}\n')
                result = run(LDAP / f'{action}-keycloak-ldap.sh', commands, FEDERATION_STATE=str(state),
                             KEYCLOAK_URL='https://localhost:8443', KEYCLOAK_ADMIN_PASSWORD='offline', LDAP_BIND_PASSWORD='offline')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Provider', result.stderr)
                self.assertNotIn('unexpected write', result.stderr)
