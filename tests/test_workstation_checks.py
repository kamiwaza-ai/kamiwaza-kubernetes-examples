import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import shutil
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
    def setUp(self):
        self.state = self.enterContext(tempfile.TemporaryDirectory())

    def guide(self, directory, script, **env):
        return subprocess.run(['bash', '-euo', 'pipefail', '-c', 'shopt -s inherit_errexit\n' + script],
                              cwd=ROOT / directory, capture_output=True, text=True, timeout=8,
                              env=dict(PATH='/usr/bin:/bin', TMPDIR=self.state, EXPECTED_CONTEXT='approved',
                                       KUBECONFIG='/dev/null', **env))

    def test_collector_and_core_match_the_actual_destination(self):
        clients = r"""
NS=kamiwaza-examples; INSTALLATION_RECORD=$TMPDIR/platform; echo '{"platformUID":"platform"}' >"$INSTALLATION_RECORD"
api=(kubectl); selector=app; API_TARGET=7777; API_SELECTOR='{"app":"edge"}'; PLATFORM_UID=platform; API_SERVICE_UID=svc; API_DEPLOYMENT_UID=dep
collector_receipts=$TMPDIR/collector; printf 'Deployment otel-collector dep\nService otel-collector svc\n' >"$collector_receipts"
admin=(kubectl); operator=manager; ns=system; MANAGER_RECORD=$TMPDIR/manager; sink_revision=2
printf '{"deploymentUID":"manager","namespaceUID":"system"}' >"$MANAGER_RECORD"
helm() {
  case "$*" in
    *' history '*) echo '[{"status":"deployed","revision":2}]';;
    *' get values '*) echo '{"adminPolicy":{"observability":{"approvedSinks":[{"name":"scenario-collector","endpoint":"http://otel-collector.kamiwaza-examples.svc.cluster.local:4318","protocol":"http/protobuf"}]}}}';;
    *) return 1;;
  esac
}
kubectl() {
  case "$*" in
    *'get platformscaletarget'*) echo app;;
    *'get deployment manager'*) echo manager;; *'get namespace system'*) echo system;;
    *'get service otel-collector'*jsonpath*) echo svc;; *'get deployment otel-collector'*) echo dep;;
    *'get deployment'*) echo '{"metadata":{"uid":"dep","ownerReferences":[{"kind":"KamiwazaPlatform","controller":true,"uid":"platform"}]}}';;
    *'get service'*) echo "$SERVICE";; *'get endpointslices'*) echo "$SLICES";;
    *'get replicasets'*) printf '{"items":[%s]}' "$RS";; *'get replicaset '*) echo "$RS";;
    *'get pods'*) printf '{"items":[%s]}' "$POD";; *'get pod '*) echo "$POD";; *) return 1;;
  esac
}
"""
        cases = [('monitoring/platform-observability', 'COLLECTOR_UID=$(awk', '\nshopt', '', 'otlp-http', 4318),
                 ('scheduling/multi-zone', 'source ../core-target.sh', '\noriginal=', 'api_pods', 'http', 7777)]
        rs = dict(metadata=dict(uid='rs', ownerReferences=[dict(controller=True, kind='Deployment', uid='dep')]))
        pod = dict(metadata=dict(name='worker', uid='pod', ownerReferences=[dict(controller=True, kind='ReplicaSet', name='rs', uid='rs')]),
                   spec=dict(containers=[dict(ports=[dict(containerPort=9443)])]),
                   status=dict(podIPs=[dict(ip='192.0.2.41')], containerStatuses=[dict(name='sidecar',ready=True,restartCount=12),dict(name='collector',ready=True,restartCount=0)],
                               conditions=[dict(type='Ready', status='True')]))
        for directory, start, stop, command, name, port in cases:
            guide = (ROOT / directory / 'README.md').read_text()
            code = guide[guide.index(start):guide.index(stop, guide.index(start))]
            if name == 'otlp-http':
                command = guide[guide.index('manager_now='):guide.index('recipient=$(collector_id)')] + 'recipient=$(collector_id)\n'
                command += 'ORIGINAL_POD_UID=previous; sleep(){ SECONDS=$((SECONDS+181)); }\n'
                command += guide[guide.index('deadline=$((SECONDS + 180))'):guide.index('recipient=$replacement')+len('recipient=$replacement')]
                command += '\ntest "$recipient" = "$(collector_id)"'
            listener = dict(name=name, protocol='TCP', port=port, targetPort=port)
            selector = {'app.kubernetes.io/name':'otel-collector'} if name=='otlp-http' else dict(app='edge')
            service = dict(metadata=dict(uid='svc'), spec=dict(type='ClusterIP', clusterIP='192.0.2.1',selector=selector,ports=[listener]))
            faults = ['none', 'address', 'port', 'family', 'foreign', 'type', 'selector', 'clusterIP', 'externalName']
            if name=='http':
                faults.extend(['target','named','changed-name'])
            if name == 'otlp-http':
                service['spec']['ports'].append(dict(name='metrics', port=8888, protocol='TCP'))
                faults.extend(['metrics','unready','collector'])
            for fault in faults:
                endpoint = dict(conditions=dict(ready=True), addresses=['192.0.2.42' if fault=='address' else '192.0.2.41'],
                                targetRef=dict(name='worker', kind='Pod', namespace='kamiwaza-examples', uid='foreign' if fault=='foreign' else 'pod'))
                slices = dict(items=[dict(metadata=dict(ownerReferences=[dict(kind='Service', uid='svc')]),
                                          addressType='IPv6' if fault=='family' else 'IPv4', endpoints=[endpoint],
                                          ports=[dict(listener, port=8888 if fault=='port' else port)])])
                if name == 'otlp-http':
                    slices['items'][0]['ports'].append(dict(name='metrics', port=13133 if fault=='metrics' else 8888, protocol='TCP'))
                live = json.loads(json.dumps(service))
                for key, value in [('type','ExternalName'),('selector',{'app':'other'}),('clusterIP','None'),('externalName','other.invalid')]:
                    if fault==key:
                        live['spec'][key] = value
                if fault=='udp':
                    live['spec']['ports'][0]['protocol']='UDP'
                ports = [dict(name=name,containerPort=port,protocol='UDP' if fault=='pod-udp' else 'TCP')]
                if fault=='named':
                    ports = [dict(name=name,containerPort=8443),dict(name='unrelated',containerPort=port)]
                pod['spec']['containers'][0]['ports'] = ports
                pod['status']['conditions'][0]['status'] = 'False' if fault=='unready' else 'True'
                pod['status']['containerStatuses'][1]['ready'] = fault!='collector'
                if fault=='target':
                    live['spec']['ports'][0]['targetPort']=8888
                target = clients
                if fault=='changed-name':
                    live['spec']['ports'][0]['targetPort']='http'
                if name=='http' and fault=='named':
                    target += '\nAPI_TARGET=http\n'
                    live['spec']['ports'][0]['targetPort']='http'

                with self.subTest(name=name, fault=fault):
                    result = self.guide(directory, target + code + '\n' + command, RS=json.dumps(rs), POD=json.dumps(pod),
                                        SERVICE=json.dumps(live), SLICES=json.dumps(slices))
                    self.assertEqual(result.returncode == 0, fault == 'none', result.stderr)

            if name=='http':
                pod['spec']['containers'][0]['ports'] = [dict(name='http',containerPort=7777)]
                preflight = guide[guide.index(start):guide.index('```',guide.index(start))]
                create = clients.replace('case "$*" in', 'case "$*" in *"create -f"*) touch "$TMPDIR/submitted"; echo job;;')
                redirected = json.loads(json.dumps(service))
                redirected['spec']['ports'][0]['targetPort']=8888
                result = self.guide(directory, create + '\nplacement=$TMPDIR\n' + preflight,
                                    RS=json.dumps(rs),POD=json.dumps(pod),SERVICE=json.dumps(redirected),SLICES=json.dumps(slices))
                self.assertNotEqual(result.returncode,0)
                self.assertFalse((Path(self.state)/'submitted').exists())
                named = json.loads(json.dumps(service))
                named['spec']['ports'][0]['targetPort']='http'
                result = self.guide(directory,clients+'\nAPI_TARGET=http\n'+code+'\napi_pods', RS=json.dumps(rs),
                                    POD=json.dumps(pod),SERVICE=json.dumps(named),SLICES=json.dumps(slices))
                self.assertEqual(result.returncode,0,result.stderr)
                load = (ROOT/'scheduling/application-api-autoscaling/README.md').read_text()
                start = load.index('for object in job/bounded-request-load')
                capture = load[start:load.index('```', start)]
                load_clients = clients.replace('case "$*" in', '''case "$*" in
    *'get job'*jsonpath*) echo jobuid;; *'get hpa/'*) echo hpauid;;
    *'get job bounded-request-load'*) jq -n --arg state "$STATE" '{metadata:{uid:"jobuid"},status:{conditions:[{type:$state,status:"True"}]}}';;
    *' logs '*) if [[ $STATE == Failed ]]; then echo failed; else echo 'completed requests 12'; fi;;
    *' describe '*) :;;''') + '''
timeout(){ shift 3; "$@"; }
echo jobuid >"$scale_record/job"; echo hpauid >"$scale_record/hpa"
'''
                for state, drift in [('Complete',False),('Failed',False),('Complete',True)]:
                    with tempfile.TemporaryDirectory() as folder:
                        live = json.loads(json.dumps(service))
                        if drift:
                            live['spec']['selector'] = {'app':'other'}
                        result = self.guide('scheduling/application-api-autoscaling',load_clients + capture,
                                            STATE=state,scale_record=folder,RS=json.dumps(rs),POD=json.dumps(pod),
                                            SERVICE=json.dumps(live),SLICES=json.dumps(slices))
                        valid = state=='Complete' and not drift
                        self.assertEqual(result.returncode==0,valid,result.stderr)
                        self.assertEqual((Path(folder)/'count').exists(),valid)
                        self.assertEqual(json.loads((Path(folder)/'result.json').read_text())['conditions'][0]['type'],state)
                        if state=='Failed':
                            self.assertEqual((Path(folder)/'load.log').read_text().strip(),'failed')

    def test_stream_uses_receipted_server_container(self):
        directory = 'models/local-serving'
        guide = (ROOT / directory / 'README.md').read_text()
        code = guide[guide.index('  model_backend() {'):guide.index('  backend=$(model_backend)')]
        clients = r"""
client=(kubectl); MODEL_UID=model; MODEL_ID=one
kubectl() {
  case "$*" in
    *'get modeldeployment'*) echo '{"metadata":{"uid":"model","generation":1},"spec":{"deploymentId":"one"},"status":{"conditions":[{"type":"Ready","status":"True","observedGeneration":1}]}}';;
    *'get service'*) echo '{"metadata":{"uid":"svc","ownerReferences":[{"controller":true,"uid":"model"}]},"spec":{"ports":[{"name":"http","port":8080}]}}';;
    *'get deployment'*) echo '{"metadata":{"uid":"dep","ownerReferences":[{"controller":true,"uid":"model"}]}}';;
    *'get endpointslices'*) jq -n --arg fault "$FAULT" '{items:[{addressType:"IPv4",metadata:{ownerReferences:[{kind:"Service",uid:"svc"}]},ports:[{name:"http",protocol:"TCP",port:(if $fault=="port" then 18081 else 8080 end)}],endpoints:[{conditions:{ready:true},addresses:[(if $fault=="address" then "192.0.2.42" else "192.0.2.41" end)],targetRef:{kind:"Pod",namespace:"tenant",name:"worker",uid:"pod"}}]}]}';;
    *'get pod'*) echo "$POD";;
    *'get replicaset'*) echo '{"metadata":{"uid":"rs","ownerReferences":[{"controller":true,"uid":"dep"}]}}';;
    *) return 1;;
  esac
}
"""
        for vendor in ('amd', 'nvidia', 'cpu'):
            count = int(vendor!='cpu')
            ports = [dict(containerPort=8080)]
            spec = dict(servicePort=8080, gpuCount=count, requiredVendor=vendor, carriedPodTemplate=dict(spec=dict(containers=[dict(name='server', image='approved', ports=ports)])))
            for fault in ('none', 'image', 'device', 'port', 'address', 'missing', 'unready'):
                resources = {vendor+'.com/gpu': '1'} if count else {}
                if fault == 'device':
                    resources = {} if count else {'amd.com/gpu': '1'}
                server = dict(name='server', ports=ports, image='old' if fault=='image' else 'approved', resources=dict(requests=resources, limits=resources))
                pod = dict(metadata=dict(name='worker', uid='pod', ownerReferences=[dict(controller=True, kind='ReplicaSet', uid='rs', name='rs')]),
                           status=dict(podIPs=[dict(ip='192.0.2.41')], conditions=[] if fault=='missing' else [dict(type='Ready',status='False' if fault=='unready' else 'True')]),
                           spec=dict(containers=[dict(name='sidecar', ports=[dict(containerPort=18081)]),server]))
                with self.subTest(vendor=vendor, fault=fault):
                    result = self.guide(directory, clients + code + '\nmodel_backend', NS='tenant', FAULT=fault, created=json.dumps(dict(spec=spec)), POD=json.dumps(pod))
                    self.assertEqual(result.returncode == 0, fault=='none', result.stderr)
                    if vendor=='cpu':
                        first = (ROOT/'operator/first-chat/README.md').read_text()
                        backend = first[first.index('  model_backend() {'):first.index('  backend=$(model_backend)')]
                        result = self.guide('operator/first-chat', clients + backend + '\nmodel_backend', NS='tenant', FAULT=fault,
                                            created=json.dumps(dict(spec=spec)), POD=json.dumps(pod))
                        self.assertEqual(result.returncode==0, fault=='none', result.stderr)

    def test_database_rejects_unverified_forwarding_target(self):
        source = TOMO.read_text()
        code = source[source.index('running_db_pod() {'):source.index('psql_superuser() {')]
        clients = r"""
NS=tenant; NAMESPACE=tenant; DB_CONTROLLER_UID=dep; install_label=app; component_label=component; ext=test
ENDPOINTS_DIR=../../../networking; db=db; db_uid=pod; db_record=$'db\tpod'; receipt_dir=$TMPDIR
echo 'Service tenant test-reporting-db svc' >"$receipt_dir/database-service"
kubectl() {
  case "$*" in
    *'get pods '*) printf '{"items":[%s]}' "$POD";; *'get pod '*) echo "$POD";;
    *'get service'*) echo "$SERVICE";; *'get endpointslices'*) echo "$SLICES";; *) return 1;;
  esac
}
"""
        pod = dict(metadata=dict(name='db',uid='pod',ownerReferences=[dict(controller=True,uid='dep')]),
                   status=dict(phase='Running',conditions=[dict(type='Ready',status='True')],podIPs=[dict(ip='192.0.2.42')]))
        port = dict(name='postgres',port=5432,targetPort=5432,protocol='TCP')
        for fault in ('none','service','owner','address','port','alias','external','headless','selector','public'):
            service = dict(metadata=dict(uid='other' if fault=='service' else 'svc'),
                           spec=dict(ports=[port], type={'alias':'ExternalName','public':'LoadBalancer'}.get(fault,'ClusterIP'),
                                     externalName='other.invalid' if fault in ('alias','external') else None,
                                     clusterIP='None' if fault=='headless' else '192.0.2.10',
                                     selector=dict(app='other' if fault=='selector' else 'test',component='postgres')))
            target = dict(addresses=['192.0.2.41' if fault=='address' else '192.0.2.42'], conditions=dict(ready=True),
                          targetRef=dict(kind='Pod',uid='pod',namespace='tenant',name='db'))
            slices = dict(items=[dict(metadata=dict(ownerReferences=[] if fault=='owner' else [dict(kind='Service',uid='svc')]),
                                      addressType='IPv4',ports=[dict(port,port=9999 if fault=='port' else 5432)],endpoints=[target])])
            result = self.guide('monitoring/grafana-prometheus/tomo', clients+code+'\ncheck_reporting_target',
                                POD=json.dumps(pod), SERVICE=json.dumps(service), SLICES=json.dumps(slices))
            self.assertEqual(result.returncode==0, fault=='none', result.stderr)

    def test_failed_catalog_job_keeps_last_valid_checkpoint(self):
        directory = 'operator/metadata-catalog'
        guide = (ROOT / directory / 'README.md').read_text()
        code = guide[guide.index('run_job() {'):guide.index('run_job ingest')]
        clients = r"""
catalog_receipt=$TMPDIR/catalog
kubectl() {
  case "$*" in
    *'--dry-run=client'*) echo '{"kind":"Job","metadata":{"generateName":"catalog-ingest-"}}';;
    *'create -f -'*) cat >/dev/null; echo '{"metadata":{"name":"job1","uid":"job-id"}}';;
    *'get job'*jsonpath*) echo job-id;;
    *'get job'*) echo '{"metadata":{"uid":"job-id"},"status":{"conditions":[{"type":"Failed","status":"True"}]}}';;
    *' logs '*) printf '%s\n' '{"run":"fixture"}' '{"run":"fixture","container":"urn:first"}' 'Traceback (most recent call last):' 'HTTP Error 503' '{"run":"other"}' '{"run":"fixture","container":false}';;
    *) return 1;;
  esac
}
"""
        result = self.guide(directory, clients + code + '\nrun_job ingest fixture')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('HTTP Error 503', (Path(self.state)/'catalog.job1.log').read_text())
        self.assertEqual(json.loads((Path(self.state)/'catalog').read_text()), dict(run='fixture', container='urn:first'))

        (Path(self.state)/'catalog').unlink()
        broken = clients.replace('"type":"Failed"','"type":"Complete"').replace('"container":false}\';;', '"container":false}\'; return 28;;')
        result = self.guide(directory, broken + code + '\nrun_job ingest fixture')
        self.assertEqual(result.returncode, 28)
        self.assertEqual(json.loads((Path(self.state)/'catalog').read_text())['container'], 'urn:first')

    def test_operator_changes_reject_same_revision_reinstallation(self):
        record = Path(self.state) / 'manager.json'
        record.write_text(json.dumps(dict(context='approved', namespace='kamiwaza-examples-system',
                                          namespaceUID='ns', deploymentUID='original',
                                          release='kamiwaza-platform-operator', revision='1')))
        clients = """
timeout() { shift 3; "$@"; }
kubectl() {
  case "$*" in
    config*) echo approved ;;
    *'get kamiwazaplatform '*) echo tenant ;;
    *'get namespace '*' -o json') echo '{"metadata":{"uid":"ns"}}' ;;
    *'get namespace '*) echo ns ;;
    *'get deployment kamiwaza-platform-operator'*) echo "$DEPLOYMENT_UID" ;;
    *) return 1 ;;
  esac
}
helm() {
  echo '{"namespace":"kamiwaza-examples-system","name":"kamiwaza-platform-operator","version":1,"info":{"status":"deployed"}}'
}
"""
        for guide, function in [('operator/retention-recovery', 'manager_identity'),
                                ('operations/apply-overrides-reinstall', 'revision'),
                                ('operator/failure-diagnosis', 'release_guard')]:
            text = (ROOT / guide / 'README.md').read_text()
            start = text.index(function + '() {')
            script = Path(self.state) / 'guard.sh'
            script.write_text('set -euo pipefail\n' + text[start:text.index('\n}', start) + 2] + '\n' + function +
                              ' kamiwaza-examples-system kamiwaza-platform-operator 1')
            for uid in ['original', 'replacement']:
                with self.subTest(guide=guide, uid=uid):
                    result = run(script, clients, EXPECTED_CONTEXT='approved', MANAGER_RECORD=str(record),
                                 MANAGER_NS_UID='ns', DEPLOYMENT_UID=uid, OP_REV='1',
                                 NS='tenant', OLD_UID='tenant', PLATFORM='kamiwaza', PLATFORM_NS_UID='ns',
                                 OPERATOR_NS='kamiwaza-examples-system', ns='kamiwaza-examples-system',
                                 release='kamiwaza-platform-operator')
                    self.assertEqual(result.returncode == 0, uid == 'original', result.stderr)

        # Exercise the published write boundary, not just the standalone guard.
        text = (ROOT / 'operator/failure-diagnosis/README.md').read_text()
        start = text.index('release_guard() {')
        create = text.index('create secret generic enterprise-oidc-client')
        code = text[start:text.index('\n}', start)+2] + '\n' + text[text.rindex('```bash\n',0,create)+8:text.index('\n```',create)+1]
        clients = clients.replace('echo tenant', 'echo "$TENANT"').replace('config*)', '''*'create secret'*) echo create >>"$TMPDIR/writes"; echo uid ;;
    *'rollout status '*|*' wait '*) return 0 ;;
    *'metadata.generation'*) echo 2 ;;
    *'identityAndAccess'*) echo Progressing ;;
    *'adminPolicyRevision'*) if [[ $FAILURE == read ]]; then return 1; fi; if [[ $FAILURE != empty ]]; then echo current; fi ;;
    *'get namespace tenant'*) echo "$TENANT_NS" ;;
    config*)''').replace('helm() {', '''helm() {
  if [[ $* == *'get values'* ]]; then
    if [[ $FAILURE == drift ]]; then echo '{"adminPolicy":{"revision":"other"}}'; else echo '{"adminPolicy":{"revision":"current"}}'; fi
    return
  fi
  if [[ $* == *'-n tenant '* ]]; then
    echo '{"namespace":"tenant","name":"kamiwaza","version":1,"info":{"status":"deployed"}}'; return
  fi''')
        for failure in ['namespace', 'platform', 'manager', 'revision', 'read', 'empty', 'drift', 'none']:
            with self.subTest(failure=failure):
                for name in ('platform', 'operator'):
                    (Path(self.state)/(name+'.before')).write_text('2' if failure=='revision' else '1')
                result = self.guide('operator/failure-diagnosis', clients + code, FAILURE=failure, fault=self.state, MANAGER_RECORD=str(record),
                                    NS='tenant', PLATFORM_NS_UID='ns', MANAGER_NS_UID='ns', PLATFORM='kamiwaza', OLD_UID='tenant',
                                    OPERATOR_NS='kamiwaza-examples-system', OPERATOR_RELEASE='kamiwaza-platform-operator',
                                    PLATFORM_RELEASE='kamiwaza', OIDC_FILE='not-read', TENANT_NS='other' if failure=='namespace' else 'ns',
                                    PLATFORM_CHART='platform', PLATFORM_CHART_VERSION='1', OPERATOR_CHART='operator', OPERATOR_CHART_VERSION='1',
                                    TENANT='other' if failure=='platform' else 'tenant', DEPLOYMENT_UID='other' if failure=='manager' else 'original')
                self.assertEqual((Path(self.state)/'writes').exists(), failure=='none')
                self.assertEqual(result.returncode==0, failure=='none', result.stderr)

    def test_eviction_needs_progress_after_submission(self):
        directory = 'scheduling/multi-zone'
        text = (ROOT / directory / 'README.md').read_text()
        start = text.index('replacement_absent() {')
        code = text[start:text.index('measurement=0',start)]
        clients = r"""
original='[{"uid":"old"},{"uid":"surviving"}]'; uid=old; first=16; first_ns=160; placement=$TMPDIR
sleep(){ :; }
owned_ready(){
  if [[ -e $TMPDIR/advanced && $MODE == recovered ]]; then
    echo '[{"metadata":{"uid":"surviving"}},{"metadata":{"uid":"new"}}]'
  else
    echo '[{"metadata":{"uid":"surviving"}}]'
  fi
}
sample(){
  if [[ -e $TMPDIR/submitted && $MODE != paused ]]; then touch "$TMPDIR/advanced"; echo '18 220'; else echo '17 170'; fi
}
"""
        for mode in ('paused','recovered','during'):
            with tempfile.TemporaryDirectory() as tmp:
                result = self.guide(directory, clients.replace('placement=$TMPDIR','TMPDIR=$CASE; placement=$CASE') + code + '\nmeasure_gap', CASE=tmp, MODE=mode)
                self.assertEqual(result.returncode==0, mode=='during', result.stderr)
                self.assertEqual((Path(tmp)/'during').exists(),mode=='during')

    def test_probe_advances_after_observed_recovery(self):
        directory = 'scheduling/multi-zone'
        text = (ROOT/directory/'README.md').read_text()
        sample = text[text.index('sample() {'):text.index('\n}',text.index('sample() {'))+2]
        progress = text[text.index('after_recovery() {'):text.index('\nafter_recovery ||')]
        clients = r"""
api=(kubectl); job_uid=job; placement=$TMPDIR
kubectl(){ if [[ $MODE == replaced ]]; then echo replaced; else echo job; fi; }
sleep(){ :; }
timeout(){
  if [[ $MODE == complete ]]; then echo 'service remained healthy for 300 samples'
  elif [[ $MODE == empty ]]; then :
  elif [[ $MODE == progress && -e $TMPDIR/baseline ]]; then echo 'healthy 25 250'
  else touch "$TMPDIR/baseline"; echo 'healthy 24 240'; fi
}
"""
        for mode in ('empty','complete','paused','replaced','progress'):
            (Path(self.state)/'baseline').unlink(missing_ok=True)
            result = self.guide(directory,clients+sample+'\n'+progress+'\nafter_recovery',MODE=mode)
            self.assertEqual(result.returncode==0,mode=='progress',result.stderr)
        self.assertEqual((Path(self.state)/'recovered').read_text().splitlines(), ['24 240','25 250'])

    def test_dedicated_chart_inputs_before_writes(self):
        for directory in ('security/authentication','security/certificate-lifecycle','operator/production-secure'):
            text = (ROOT/directory/'README.md').read_text()
            start = text.index('case "${CHART_REPOSITORY:')
            code = text[start:text.index('_record=$(mktemp',start)].rsplit('\n',1)[0]
            if 'manager_args=(' in text:
                start = text.index('manager_args=(')
                code += '\n'+text[start:text.index('helm --kube-context',start)]
                code += '\nhelm install "${manager_args[@]}"'
            else:
                start = text.index('helm --kube-context',text.index('# Operator release:'))
                code += '\nMODE=platform-issued\n'+text[start:text.index('\nkubectl',start)]
            for source,version,ok in [('oci://example.invalid/charts','1.2.3',True),('oci://example.invalid/charts','',False),('/pinned','',True)]:
                result = self.guide(directory,'helm(){ printf "%s\\n" "$@"; }\n'+code,
                                    CHART_REPOSITORY=source,CHART_VERSION=version,OPERATOR_IMAGE_DIGEST='approved')
                self.assertEqual(result.returncode==0,ok,result.stderr)
                args = result.stdout.splitlines()
                if ok:
                    self.assertIn('image.pullSecrets=["kamiwaza-image-pull"]',args)
                    if version:
                        i = args.index('--version')
                        self.assertEqual(args[i+1],version)
                    else:
                        self.assertNotIn('--version',args)
                else:
                    self.assertNotIn('install',args)

    def test_preflight_compares_placement_and_current_zones(self):
        directory = 'scheduling/multi-zone'
        text = (ROOT/directory/'README.md').read_text()
        start = text.index('placed_replicas() {')
        code = text[start:text.index('```',start)]
        clients = r"""
placement=$TMPDIR; api=(kubectl)
printf 'one\ta\tnode1\tz1\ntwo\tb\tnode2\tz2\n' >"$placement/core-api"
api_pods(){ jq -n --arg m "$MODE" '[{name:"one",uid:"a",node:"node1"},{name:"two",uid:(if $m=="replaced" then "c" else "b" end),node:(if $m=="moved" then "node1" else "node2" end)}]'; }
kubectl(){
  if [[ $* == *'create -f'* ]]; then touch "$placement/$MODE-created"; echo job; return; fi
  zone=z1
  if [[ $* == *node2* && $MODE != collapsed ]]; then zone=z2; fi
  jq -n --arg z "$zone" '{metadata:{labels:{"topology.kubernetes.io/zone":$z}}}'
}
"""
        for mode in ('valid','moved','replaced','collapsed'):
            result = self.guide(directory,clients+code,MODE=mode)
            self.assertEqual(result.returncode==0,mode=='valid',result.stderr)
            self.assertEqual((Path(self.state)/(mode+'-created')).exists(),mode=='valid')

    def test_metrics_recovery_requires_current_samples_and_hpa(self):
        directory = 'scheduling/application-api-autoscaling'
        text = (ROOT/directory/'README.md').read_text()
        start = text.index('restored=$(<')
        code = text[start:text.index('```',start)].replace('source ../core-target.sh','api=(kubectl)')
        clients = r"""
scale_record=$TMPDIR; NS=kamiwaza-examples; echo hpa >"$scale_record/hpa"; echo 1704067200 >"$scale_record/restored"
api_pods(){ echo '[{"name":"worker","uid":"pod"}]'; }
kubectl(){
  if [[ $* == *--raw* ]]; then
    jq -n --arg m "$MODE" '{items:[{metadata:{namespace:"kamiwaza-examples",name:(if $m=="foreign" then "other" else "worker" end)},timestamp:(if $m=="old" then "2023-01-01T00:00:00Z" else "2024-01-01T00:01:00Z" end),containers:[{usage:{cpu:"200m"}}]}]}'
  else
    jq -n --arg m "$MODE" '{metadata:{uid:(if $m=="replaced" then "wrong" else "hpa" end)},status:{conditions:[{type:"ScalingActive",status:"True",lastTransitionTime:(if $m=="stale" then "2023-01-01T00:00:00Z" else "2024-01-01T00:02:00Z" end)}],currentMetrics:[{resource:{name:"cpu",current:{averageUtilization:80}}}]}}'
  fi
}
"""
        for mode in ('valid','old','foreign','replaced','stale'):
            result = self.guide(directory,clients+code,MODE=mode)
            self.assertEqual(result.returncode==0,mode=='valid',result.stderr)
            if mode=='valid':
                self.assertIn('2024-01-01T00:01:00Z',result.stdout)

    def test_webhook_chart_arguments_do_not_depend_on_quickstart_shell(self):
        directory = 'extensions/http-webhook-connector'
        text = (ROOT/directory/'README.md').read_text()
        start = text.index('case "${CHART_REPOSITORY:')
        code = 'helm(){ printf "%s\\n" "$@"; }\n' + text[start:text.index('\nfixture_target',start)]
        for source,version,ok in [('oci://example.invalid/charts','1.5.0',True),('oci://example.invalid/charts','',False),
                                  ('/pinned/charts','',True),('relative','',False)]:
            result = self.guide(directory,code,CHART_REPOSITORY=source,CHART_VERSION=version)
            self.assertEqual(result.returncode==0,ok,result.stderr)
            if ok:
                args = result.stdout.splitlines()
                index = args.index(source+'/kamiwaza-platform-operator')+1
                self.assertEqual(args[index:args.index('-n')],['--version',version] if version else [])

    def test_webhook_checks_target_before_writing_credentials(self):
        directory = 'extensions/http-webhook-connector'
        code = (ROOT/directory/'README.md').read_text().split('```bash\n',1)[1].split('```')[0]
        clients = r"""
INSTALLATION_RECORD=$TMPDIR/install; MANAGER_RECORD=$TMPDIR/manager
WEBHOOK_TOKEN_FILE=unused; EDGE_CA_FILE=unused
printf '%s' '{"context":"approved","namespace":"tenant","namespaceUID":"original","platformUID":"platform"}' >"$INSTALLATION_RECORD"
printf '%s' '{"context":"approved","namespace":"system","namespaceUID":"system","deploymentUID":"manager"}' >"$MANAGER_RECORD"
kubectl(){
  case "$*" in
    *'get namespace system'*) echo system;;
    *'get namespace tenant'*) if [[ $MODE == tenant ]]; then echo replaced; else echo original; fi;;
    *'get namespace kw-webhook'*) if [[ $MODE == fixture ]]; then echo replaced; else echo fixture; fi;;
    *'get deployment'*) if [[ $MODE == manager ]]; then echo replaced; else echo manager; fi;;
    *'get kamiwazaplatform'*) if [[ $MODE == platform ]]; then echo replaced; else echo platform; fi;;
    *'create -f namespace.yaml'*) echo fixture; touch "$TMPDIR/$MODE.created";;
    *'create secret'*) echo written >>"$TMPDIR/$MODE.writes";;
    *'annotate secret'*|*'create configmap'*) :;;
    *) return 1;;
  esac
}
"""
        for mode in ('tenant','platform','manager','fixture','approved'):
            result = self.guide(directory,clients+code,MODE=mode)
            self.assertEqual(result.returncode==0,mode=='approved', result.stderr)
            self.assertEqual((Path(self.state)/(mode+'.created')).exists(),mode in ('approved','fixture'))
            writes = Path(self.state)/(mode+'.writes')
            self.assertEqual(writes.read_text().splitlines() if writes.exists() else [], ['written']*2 if mode=='approved' else [])

    def test_model_forward_stops_on_success_and_interruption(self):
        executable = Path(self.state)/'kubectl'
        executable.write_text('#!/bin/sh\necho "$$" >"$TMPDIR/pid"\necho "Forwarding from 127.0.0.1:1234 -> 8080"\nexec sleep 6\n')
        executable.chmod(0o700)
        for directory in ('operator/first-chat','models/local-serving'):
            guide = (ROOT/directory/'README.md').read_text()
            start = guide.index('  log=$(mktemp)',guide.index('  model_backend() {'))
            forward = guide[start:guide.index('  current=$(model_backend)',start)]
            for ending in ('true','exit 130'):
                result = self.guide(directory, 'PATH="$TMPDIR:$PATH"; NS=tenant; pod=worker; port=8080; kubectl(){ command kubectl "$@"; }\n' + forward + ending)
                self.assertEqual(result.returncode, 0 if ending=='true' else 130, result.stderr)
                pid = int((Path(self.state)/'pid').read_text())
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)

    def test_extraction_root_must_be_absolute_without_errexit(self):
        for name in ('quickstart','first-chat'):
            text = (ROOT/'operator'/name/'README.md').read_text()
            start = text.index('[[ ${private_examples:')
            code = text[start:text.index(' || exit 1', text.index('cd "$private_examples', start))+10]
            for path in ('.',str(ROOT)):
                result = subprocess.run(['bash','-c',code], cwd=ROOT, env=dict(private_examples=path),timeout=3)
                self.assertEqual(result.returncode==0,path!='.')

    def test_monitoring_withdrawal_requires_original_objects(self):
        for context, namespace, live in [('other', 'source', 'original'), ('approved', 'other', 'original'),
                                         ('approved', 'source', 'replacement'), ('approved', 'source', 'late'),
                                         ('approved', 'source', 'unrecorded'), ('approved', 'source', 'denied'),
                                         ('approved', 'source', 'original')]:
            with tempfile.TemporaryDirectory() as tmp:
                commands = r"""
kubectl() {
  if [[ $1 == config ]]; then echo "$ACTIVE"; return; fi
  [[ $2 == approved ]] || return 1
  case "$*" in
    *'get namespace fixture'*) echo "$SOURCE";;
    *'get namespace monitoring'*) echo monitor;;
    *api-resources*) echo extensions.extensions.kamiwaza.io;;
    *'get extensions.'*) echo sample;;
    *'get pods'*) echo '{"items":[{"metadata":{"labels":{"kamiwaza.io/extension":"sample","kamiwaza.io/component":"api-backend"}}}]}';;
    *'create -f -'*) if grep -q '^kind: PodMonitor' ;then echo second;else echo original;fi;;
    *'get secret tomo-datasource-'*|*'get Service sample-reporting-db'*|*'get NetworkPolicy sample-allow-grafana-db'*) return 0;;
    *'get PodMonitor'*'-o name') if [[ $LIVE == denied ]]; then return 1; fi; echo unrecorded;;
    *'get NetworkPolicy'*) if [[ $LIVE == replacement ]]; then echo replacement 3; else echo original 3; fi;;
    *'get PodMonitor'*) if [[ $LIVE == late ]]; then echo other 4; else echo second 4; fi;;
    *'delete --raw'*) jq -er '.preconditions | [.uid,.resourceVersion] | join(":")' >>"$TOMO_STATE/removed";;
    *) return 1;;
  esac
}
"""
                args = ['--namespace', 'fixture', '--extension', 'sample']
                environment = dict(TOMO_STATE=tmp, EXPECTED_CONTEXT='approved', TOMO_INGRESS_REVIEWED='fixture')
                connected = run(TOMO, commands, *args, ACTIVE='approved', SOURCE='source', **environment)
                self.assertEqual(connected.returncode, 0, connected.stderr)
                if live in ('unrecorded', 'denied'):
                    next(Path(tmp).glob('*/monitor')).unlink()
                result = run(TOMO, commands, *args, '--remove', ACTIVE=context, SOURCE=namespace, LIVE=live, **environment)
                permitted = (context, namespace, live) == ('approved', 'source', 'original')
                self.assertEqual(result.returncode == 0, permitted, result.stderr)
                if live in ('unrecorded', 'denied'):
                    self.assertIn('unrecorded monitoring/PodMonitor/', result.stderr)
                deleted = Path(tmp) / 'removed'
                if permitted:
                    self.assertEqual(deleted.read_text().splitlines(), ['second:4', 'original:3'])
                else:
                    self.assertFalse(deleted.exists())

    def test_interrupted_connection_preserves_the_first_object(self):
        commands = r"""
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *'get namespace '*) echo namespace;;
    *api-resources*) echo extensions.extensions.kamiwaza.io;;
    *'get extensions.'*) echo sample;;
    *'get pods'*) echo '{"items":[{"metadata":{"labels":{"kamiwaza.io/extension":"sample","kamiwaza.io/component":"api-backend"}}}]}';;
    *'get NetworkPolicy'*)
      uid=$CURRENT other=f:metadata
      [[ $CURRENT != drift && $CURRENT != foreign ]] || uid=first
      [[ $CURRENT != foreign ]] || other=f:spec
      # Another writer's labels and a controller's status are allowed; its spec fields are not.
      jq -n --arg uid "$uid" --arg other "$other" '{metadata: {uid: $uid, managedFields: [
        {manager: "kubectl-create", fieldsV1: {"f:spec": {}}},
        {manager: "kubectl-edit", fieldsV1: {($other): {}}},
        {manager: "controller", subresource: "status", fieldsV1: {"f:status": {}}}]}}';;
    *'diff --server-side'*) cat >/dev/null; [[ $CURRENT != drift ]];;
    *'create -f -'*)
      if grep -q '^kind: PodMonitor'; then
        [[ $CURRENT != interrupted ]] || return 1
        echo second
      else
        echo created-policy >&2; echo first
      fi;;
    *) return 1;;
  esac
}
"""
        for current in ('interrupted', 'replacement', 'drift', 'foreign', 'first'):
            result = run(TOMO, commands, '--extension', 'sample', EXPECTED_CONTEXT='approved',
                         TOMO_STATE=self.state, TOMO_INGRESS_REVIEWED='kamiwaza', CURRENT=current)
            self.assertEqual('created-policy' in result.stderr, current == 'interrupted')
            self.assertEqual(result.returncode == 0, current == 'first', result.stderr)

    def test_withdraw_original_paired_receipts(self):
        key = hashlib.sha256(b'kamiwaza/sample').hexdigest()[:24]
        record = Path(self.state) / key
        record.mkdir()
        (record / 'identity').write_text('approved\nkamiwaza\nns\nmonitoring\nns\nsample\n')
        (record / 'scrape').write_text(f'NetworkPolicy kamiwaza sample-allow-prometheus a\nPodMonitor monitoring tomo-{key} b\n')
        (record / 'database').write_text('NetworkPolicy kamiwaza sample-allow-grafana-db c\nService kamiwaza sample-reporting-db d\n')
        for current in ('other', 'd'):
            result = run(TOMO, r"""
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *'get namespace '*) echo ns;;
    *'get secret tomo-datasource-'*) return 0;;
    *'get NetworkPolicy sample-allow-prometheus'*) echo a 1;;
    *'get PodMonitor'*) echo b 2;;
    *'get NetworkPolicy sample-allow-grafana-db'*) echo c 3;;
    *'get Service'*) echo "$CURRENT" 4;;
    *'delete --raw'*) jq -er .preconditions.uid >&2;;
    *) return 1;;
  esac
}
""", '--extension', 'sample', '--remove', TOMO_STATE=self.state, EXPECTED_CONTEXT='approved', CURRENT=current)
            self.assertEqual(result.returncode == 0, current == 'd', result.stderr)
            self.assertCountEqual(result.stderr.splitlines(), list('abcd') if current == 'd' else [])

    def test_resumed_withdrawal_accepts_an_already_deleted_retired_secret(self):
        key = hashlib.sha256(b'kamiwaza/sample').hexdigest()[:24]
        for resumed in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                record = Path(tmp) / key
                record.mkdir()
                (record / 'identity').write_text('approved\nkamiwaza\nns\nmonitoring\nns\nsample\n')
                (record / 'scrape-policy').write_text('NetworkPolicy kamiwaza sample-allow-prometheus a\n')
                (record / 'monitor').write_text(f'PodMonitor monitoring tomo-{key} b\n')
                (record / 'secret').write_text('s\n')
                if resumed:
                    (record / 'withdrawn').touch()
                result = run(TOMO, r"""
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *'get namespace '*) echo ns;;
    *'get secret tomo-datasource-'*'--ignore-not-found'*) return 0;;
    *'get NetworkPolicy sample-allow-prometheus'*) echo a 1;;
    *'get PodMonitor'*) echo b 2;;
    *'get NetworkPolicy'*|*'get Service'*) return 0;;
    *'delete --raw'*) jq -er .preconditions.uid >&2;;
    *) echo "unexpected: $*" >&2; return 1;;
  esac
}
""", '--extension', 'sample', '--remove', TOMO_STATE=tmp, EXPECTED_CONTEXT='approved')
                self.assertEqual(result.returncode == 0, resumed, result.stderr)
                self.assertNotIn('unexpected', result.stderr)
                self.assertCountEqual([line for line in result.stderr.splitlines() if len(line) == 1],
                                      ['a', 'b'] if resumed else [])

    def test_quickstart_rejects_completed_rollout_without_current_capacity(self):
        for desired, available, generation in [(0, 0, 2), (2, 1, 2), (2, 2, 1), (2, 2, 2)]:
            deployment = dict(metadata=dict(generation=2), spec=dict(replicas=desired),
                              status=dict(observedGeneration=generation, availableReplicas=available))
            result = run(ROOT / 'operator/quickstart/verify.sh', """
kubectl() {
  case "$*" in
    *'get deployment '*) echo "$DEPLOYMENT";;
    *'.status.currentVersion'*) echo '1.3.0|1.3.0|2|True|2';;
  esac
}
""", DEPLOYMENT=json.dumps(deployment))
            self.assertEqual(result.returncode == 0, desired == available == generation == 2)

    def test_replacement_cannot_receive_destructive_confirmation(self):
        text = (ROOT / 'operator/retention-recovery/README.md').read_text()
        helpers = 'revision()' + text.split('revision()', 1)[1].split('approved_platform "${OLD_UID')[0]
        confirm = re.search(r'```bash\n(GENERATION=.*?)```', text, re.S)[1]
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'confirm.sh'
            script.write_text('set -euo pipefail\nNS=lab; platform=(kamiwaza chart); timeout() { shift 3; "$@"; }\n' + helpers + confirm)
            for uid in ('approved', 'replacement'):
                result = run(script, """
helm() {
  case "$*" in
    *status*) echo '{"info":{"status":"deployed"},"version":3}';;
    *upgrade*) echo "$CONFIRMATION";;
  esac
}
kubectl() {
  if [[ $1 == config ]]; then echo lab; return; fi
  jq -n --arg uid "$LIVE_UID" '{metadata:{uid:$uid,generation:7},spec:{clusterID:"id",deletionPolicy:"DeleteAll"},
    status:{conditions:[{type:"Blocked",status:"True",reason:"DestructiveConfirmationRequired",observedGeneration:7}]}}'
}""", LIVE_UID=uid, NEW_UID='approved', EXPECTED_CLUSTER_ID='id', EXPECTED_REVISION='3', EXPECTED_CONTEXT='lab')
                self.assertEqual(result.returncode == 0, uid == 'approved', result.stderr)
                self.assertEqual(result.stdout.strip(), 'delete:approved:8' if uid == 'approved' else '')

    def test_private_helm_diff_separates_hooks_and_ordinary_changes(self):
        tool = ROOT / 'operations/apply-overrides-reinstall/compare-release.py'
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            ordinary = dict(kind='ConfigMap', metadata=dict(name='example'), data=dict(private='synthetic-marker', mode='preview'))
            hook = dict(kind='Pod', metadata=dict(name='probe', annotations={'helm.sh/hook': 'test'}))
            (work / 'live.yaml').write_text(yaml.safe_dump(ordinary))
            (work / 'hooks.yaml').write_text(yaml.safe_dump(hook))
            ordinary['data']['mode'] = 'upgrade'
            (work / 'ordinary.yaml').write_text(yaml.safe_dump(ordinary))
            (work / 'next.yaml').write_text(yaml.safe_dump(ordinary) + yaml.safe_dump(hook))
            result = subprocess.run(['python3', '-I', '-S', str(tool), tmp], check=True, capture_output=True, text=True)
            self.assertNotIn('synthetic-marker', result.stdout + result.stderr)
            self.assertIn('upgrade', (work / 'live.diff').read_text())
            self.assertEqual((work / 'hooks.diff').read_text(), '')

    def test_apply_and_rollback_ignore_other_helm_context(self):
        apply = (ROOT / 'operations/apply-overrides-reinstall/README.md').read_text()
        rollback = (ROOT / 'operator/upgrades/README.md').read_text()
        preview, upgrade = re.findall(r'```bash\n(.*?)```', apply, re.S)[:2]
        rollback = re.findall(r'```bash\n(.*?)```', rollback, re.S)[-1]
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'release.sh'
            for command, action in [(preview + upgrade, 'upgrade'), (rollback, 'rollback')]:
                script.write_text(command)
                for identity in ('approved', 'replacement'):
                    result = run(script, """
helm() {
  [[ $1 == --kube-context && $2 == fixture ]] || return 1
  case " $* " in
    *' status '*) echo '{"name":"kamiwaza","namespace":"kamiwaza-examples","version":3,"info":{"status":"deployed"}}';;
    *' get manifest '*|*' template '*) echo '{"kind":"ConfigMap","metadata":{"name":"fixture"}}';;
    *' upgrade '*) echo upgrade;;
    *' rollback '*) echo rollback;;
  esac
}
kubectl() {
  if [[ $1 == config ]]; then echo fixture; return; fi
  [[ $1 == --context && $2 == fixture ]] || return 1
  if [[ $* == *' get '* ]]; then echo "$LIVE"; fi
}
""", TMPDIR=tmp, HELM_KUBECONTEXT='other', EXPECTED_CONTEXT='fixture', LIVE=identity,
                                 COMPARE=str(ROOT / 'operations/apply-overrides-reinstall/compare-release.py'),
                                 TARGET='platform', OLD_UID='approved', EXPECTED_REVISION='3',
                                 SOURCE_REVISION='2', CHART='local', OVERLAY='/dev/null')
                    self.assertEqual(result.returncode == 0, identity == 'approved', result.stderr)
                    self.assertEqual(action in result.stdout.splitlines(), identity == 'approved')

    def test_deletion_requires_original_uid_and_revision(self):
        guide = (ROOT / 'operator/deletion/README.md').read_text()
        baseline, uninstall = re.findall(r'```bash\n(.*?)```', guide, re.S)[:2]
        guard = baseline.split('timeout -k 5s')[0]
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'delete.sh'
            script.write_text(guard + uninstall)
            inventory = Path(tmp) / 'expected'
            inventory.write_text('PersistentVolumeClaim\tclaim\tone\nSecret\tcredential\ttwo\n')
            for uid, revision in [('original', '2'), ('replacement', '2'), ('original', '3')]:
                result = run(script, """
helm() {
  [[ $1 == --kube-context && $2 == fixture ]] || return 1
  case "$*" in
    *status*) echo '{"version":'"$REV"',"info":{"status":"deployed"}}';;
    *uninstall*) echo uninstalled;;
  esac
}
kubectl() {
  case "$*" in
    'config current-context') echo fixture;;
    *'get pvc,secret'*) echo '{"items":[{"kind":"Secret","metadata":{"name":"credential","uid":"two"}},{"kind":"PersistentVolumeClaim","metadata":{"name":"claim","uid":"one"}}]}';;
    *'get PersistentVolumeClaim claim'*) echo '{"kind":"PersistentVolumeClaim","metadata":{"name":"claim","uid":"one","labels":{"platform.kamiwaza.ai/uid":"original"}}}';;
    *'get Secret credential'*) echo '{"kind":"Secret","metadata":{"name":"credential","uid":"two","labels":{"platform.kamiwaza.ai/uid":"original"}}}';;
    *'get kamiwazaplatform kamiwaza -o json')
      echo '{"metadata":{"uid":"'"$UID_NOW"'"},"spec":{"clusterID":"id","deletionPolicy":"RetainData"}}';;
  esac
}
""", TMPDIR=tmp, RETAINED_INVENTORY=str(inventory), DB_DEADLINE='10', HELM_KUBECONTEXT='other', EXPECTED_CONTEXT='fixture', OLD_UID='original', EXPECTED_CLUSTER_ID='id', EXPECTED_REVISION='2', UID_NOW=uid, REV=revision)
                approved = uid == 'original' and revision == '2'
                self.assertEqual(result.returncode == 0, approved, result.stderr)
                self.assertEqual('uninstalled' in result.stdout, approved)

    @unittest.skipUnless(shutil.which('pg_virtualenv'), 'requires an isolated PostgreSQL cluster')
    def test_reporting_reader_sees_only_the_same_agent_key_in_turns_and_votes(self):
        sql = (TOMO.parent / 'reporting.sql').read_text()
        functions = []
        for name in ('member_key', 'turns', 'answer_votes'):
            start = sql.index('CREATE OR REPLACE FUNCTION tomo_reporting.' + name + '(')
            functions.append(sql[start:sql.index('$$;', start) + 3])
        setup = """
CREATE ROLE fixture_reader;
CREATE SCHEMA tomo_reporting;
CREATE TABLE tomo_reporting.member_key_secret(secret text);
INSERT INTO tomo_reporting.member_key_secret VALUES ('fixture');
CREATE TABLE conversation_input (id uuid DEFAULT gen_random_uuid(), accepted_at timestamptz DEFAULT now(), started_at timestamptz,
 completed_at timestamptz DEFAULT now(), kind text DEFAULT 'message', status text DEFAULT 'completed',
 execution_mode text, reasoning_effort text, agent_name text, model_catalog_id text, model_deployment_id text,
 approval_mode text, connector_ids text[], subagent_ids text[], conversation_id uuid, actor_sub text);
CREATE TABLE audit_event (occurred_at timestamptz DEFAULT now(), payload jsonb, actor_id text DEFAULT 'google:member', action text);
CREATE TABLE conversation_actor (conversation_id uuid, principal_id text, created_at timestamptz DEFAULT now() - interval '1 hour');
INSERT INTO conversation_actor(conversation_id, principal_id) VALUES ('00000000-0000-0000-0000-0000000000c1', 'google:member'),
 ('00000000-0000-0000-0000-0000000000c2', 'google:member');
INSERT INTO conversation_actor VALUES ('00000000-0000-0000-0000-0000000000c2', 'google:late', now() + interval '1 hour');
INSERT INTO conversation_input(agent_name, conversation_id) VALUES ('Private fixture label', '00000000-0000-0000-0000-0000000000c1');
INSERT INTO audit_event(payload, action) VALUES ('{"conversation_id":"00000000-0000-0000-0000-0000000000c1","vote":"up"}', 'member.chat.feedback');
INSERT INTO conversation_input(id, agent_name, conversation_id, completed_at) VALUES
 ('00000000-0000-0000-0000-00000000000a', 'first', '00000000-0000-0000-0000-0000000000c2', now() - interval '2 minutes'),
 ('00000000-0000-0000-0000-00000000000b', 'second', '00000000-0000-0000-0000-0000000000c2', now() - interval '1 minute');
INSERT INTO audit_event(payload, action) VALUES
 ('{"conversation_id":"00000000-0000-0000-0000-0000000000c2","turn_id":"00000000-0000-0000-0000-00000000000a","vote":"exact"}', 'member.chat.feedback'),
 ('{"turn_id":"00000000-0000-0000-0000-00000000000a","vote":"named"}', 'member.chat.feedback'),
 ('{"conversation_id":"00000000-0000-0000-0000-0000000000c2","vote":"ambiguous"}', 'member.chat.feedback'),
 ('{"conversation_id":"00000000-0000-0000-0000-0000000000c3","turn_id":"00000000-0000-0000-0000-00000000000a","vote":"foreign"}', 'member.chat.feedback'),
 ('{"conversation_id":"00000000-0000-0000-0000-0000000000c1","turn_id":"00000000-0000-0000-0000-00000000000b","vote":"unmatched"}', 'member.chat.feedback'),
 ('{"conversation_id":"chat","turn_id":"not-a-uuid","vote":"malformed"}', 'member.chat.feedback'),
 ('{"conversation_id":"00000000-0000-0000-0000-0000000000c1","turn_id":"","vote":"empty"}', 'member.chat.feedback');
INSERT INTO audit_event(payload, action, actor_id) VALUES
 ('{"turn_id":"00000000-0000-0000-0000-00000000000a","vote":"outsider"}', 'member.chat.feedback', 'google:other'),
 ('{"turn_id":"00000000-0000-0000-0000-00000000000a","vote":"late"}', 'member.chat.feedback', 'google:late');
"""
        check = """
SELECT 'label:' || tomo_reporting.member_key('agent:Private fixture label');
SELECT 'first:' || tomo_reporting.member_key('agent:first');
GRANT USAGE ON SCHEMA tomo_reporting TO fixture_reader;
SET ROLE fixture_reader;
SELECT 'turn:' || agent_name FROM tomo_reporting.turns('-infinity','infinity');
SELECT 'vote:' || vote || ':' || coalesce(agent_name, '-') FROM tomo_reporting.answer_votes('-infinity','infinity') ORDER BY vote;
"""
        result = subprocess.run(['pg_virtualenv', '-t', 'psql', '-XAtq', '-v', 'ON_ERROR_STOP=1'],
                                input=setup + '\n'.join(functions) + check, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = result.stdout.splitlines()
        label, first = (next(r.split(':', 1)[1] for r in rows if r.startswith(p)) for p in ('label:', 'first:'))
        self.assertRegex(label, r'^[0-9a-f]{16}$')
        self.assertIn('turn:' + label, rows)
        self.assertNotIn('Private fixture label', result.stdout)
        # Only the named turn, in the vote's conversation when it names one, or a sole
        # candidate for a vote without a turn_id, carries attribution, and only for a voter
        # who was already an actor in that conversation when voting.
        self.assertEqual([r for r in rows if r.startswith('vote:')],
                         ['vote:ambiguous:-', 'vote:empty:-', 'vote:exact:' + first, 'vote:foreign:-', 'vote:late:-',
                          'vote:malformed:-', 'vote:named:' + first, 'vote:outsider:-', 'vote:unmatched:-',
                          'vote:up:' + label])

    @unittest.skipUnless(shutil.which('pg_virtualenv'), 'requires an isolated PostgreSQL cluster')
    def test_reporting_reader_cannot_reconnect_after_connection_limit_drift(self):
        sql = (TOMO.parent / 'reporting.sql').read_text().split('-- Recheck effective access')[1]
        check = sql[sql.index('DO $$'):]
        setup = """
CREATE ROLE grafana_reader LOGIN CONNECTION LIMIT 6;
COMMENT ON ROLE grafana_reader IS 'tomo:lab:fixture';
CREATE SCHEMA tomo_reporting;
CREATE TABLE tomo_reporting.member_key_secret(secret text);
CREATE TABLE public.conversation_input(id int);
"""
        drifts = {'approved reader': '', 'unlimited reader': 'ALTER ROLE grafana_reader CONNECTION LIMIT -1;',
                  'disabled reader': 'ALTER ROLE grafana_reader NOLOGIN;'}
        # pg_virtualenv prints cluster setup lines around the query result.
        version = next((int(line) for line in subprocess.run(
            ['pg_virtualenv', '-t', 'psql', '-XAtq', '-c', 'SHOW server_version_num'],
            capture_output=True, text=True, timeout=30).stdout.splitlines() if line.isdigit()), 0)
        if version >= 170000:
            drifts['maintaining reader'] = 'GRANT MAINTAIN ON public.conversation_input TO grafana_reader;'
        drifts['creating reader'] = 'GRANT CREATE ON SCHEMA public TO PUBLIC;'
        for phase, change in drifts.items():
            drift = bool(change)
            sql_input = setup + check + "SELECT 'approved';"
            if drift:
                sql_input += change + check
            result = subprocess.run(['pg_virtualenv', '-t', 'psql', '-XAtq', '-v', 'ON_ERROR_STOP=1'],
                                    input=sql_input, capture_output=True, text=True, timeout=30)
            reason = next((msg for msg in ('Permission denied', 'Operation not permitted', 'could not start server',
                'could not connect', 'command not found', 'No space left', 'Unexpected reporting reader access')
                if msg.lower() in result.stderr.lower()), 'fixture setup or SQL failed')
            diagnostic = f'{phase}: pg_virtualenv exit {result.returncode}: {reason}'
            self.assertIn('approved', result.stdout.splitlines(), diagnostic)
            if drift:
                self.assertNotEqual(result.returncode, 0, diagnostic)
                self.assertIn('Unexpected reporting reader access', result.stderr, diagnostic)
            else:
                self.assertEqual(result.returncode, 0, diagnostic)

    def test_reconnect_rejects_datasource_drift_before_publication(self):
        source = TOMO.read_text()
        helpers = source[source.index('datasource_document()'):source.index('for namespace in "$NAMESPACE"')]
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'provision.sh'
            script.write_text('set -euo pipefail\n' + helpers + '\nprovision_reader lab key db sample\n')
            (Path(tmp) / 'secret').write_text('one')
            for drift in ('none', 'url', 'user', 'uid', 'extra'):
                result = run(script, r"""
NAMESPACE=lab; MONITORING_NAMESPACE=monitoring; READER=grafana_reader
check_reporting_target() { return 0; }
grant_reader() { echo granting; }
kubectl() {
  if [[ $* == *' label secret '* ]]; then echo published >&2; return; fi
  local password document
  printf -v password '%064d' 0
  document=$(datasource_document)
  case $DRIFT in
    url) document=${document/reporting-db/unapproved};;
    user) document=${document/grafana_reader/another};;
    uid) document=${document/tomo-db-key/other};;
    extra) document+=$'\n  - name: other';;
  esac
  printf '%s\n' "$document" | jq -Rs '{metadata:{uid:"one", resourceVersion:"3",labels:{
    "app.kubernetes.io/name":"tomo-connection","monitoring.kamiwaza.ai/source":"lab",
    "monitoring.kamiwaza.ai/extension":"lab"}}, data:{"tomo-datasource-key.yaml":(.|@base64)}}'
}
""", DRIFT=drift, receipt_dir=tmp, EXPECTED_CONTEXT="approved")
                self.assertEqual(result.returncode == 0, drift == 'none', drift)
                self.assertEqual('granting' in result.stdout, drift == 'none')
                self.assertEqual('published' in result.stderr, drift == 'none')

    def test_reconnect_releases_withdrawn_receipts_only_after_every_object_is_gone(self):
        source = TOMO.read_text()
        helpers = source[source.index('datasource_document()'):source.index('for namespace in "$NAMESPACE"')]
        receipts = {'scrape-policy': 'NetworkPolicy lab sample-allow-prometheus a\n',
                    'monitor': 'PodMonitor monitoring tomo-key b\n', 'secret': 'c\n'}
        for case in ('policy', 'secret', 'denied', 'gone', 'connected'):
            with tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp)
                script = state / 'release.sh'
                script.write_text('set -euo pipefail\n' + helpers + '\nrelease_withdrawn key\n')
                for name, text in receipts.items():
                    (state / name).write_text(text)
                if case != 'connected':
                    (state / 'withdrawn').touch()
                result = run(script, r"""
NAMESPACE=lab; MONITORING_NAMESPACE=monitoring
kubectl() {
  [[ $* == *' get '*' --ignore-not-found -o name' ]] || return 1
  case "$CASE:$*" in
    denied:*) return 1;;
    policy:*NetworkPolicy*) echo networkpolicy/sample-allow-prometheus;;
    secret:*secret*) echo secret/tomo-datasource-key;;
  esac
}
""", CASE=case, receipt_dir=tmp, EXPECTED_CONTEXT='approved')
                released = case in ('gone', 'connected')
                self.assertEqual(result.returncode == 0, released, (case, result.stderr))
                self.assertEqual('delete the retired Secret' in result.stderr, case == 'secret')
                archives = list(state.glob('withdrawn.*'))
                if case == 'gone':
                    self.assertEqual(len(archives), 1)
                    self.assertEqual({p.name: p.read_text() for p in archives[0].iterdir() if p.name != 'withdrawn'},
                                     receipts)
                    self.assertFalse(any((state / name).exists() for name in [*receipts, 'withdrawn']))
                else:
                    self.assertEqual(archives, [])
                    self.assertTrue(all((state / name).exists() for name in receipts))

    def test_rejected_receipt_leaves_other_installs_connecting(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / hashlib.sha256(b'kamiwaza/a').hexdigest()[:24]
            bad.mkdir()
            (bad / 'identity').write_text('another target\n')
            result = run(TOMO, '''
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *'api-resources'*) echo kamiwazaextensions.extensions.kamiwaza.io;;
    *'get kamiwazaextensions.'*) printf 'a\\nb\\n';;
    *'get pods'*'api-backend'*)
      ext=$*; ext=${ext#*deployment-id=}
      jq -n --arg ext "${ext%%,*}" '{items:[{metadata:{labels:{"extensions.kamiwaza.io/deployment-id":$ext,"extensions.kamiwaza.io/service":"api-backend"}}}]}';;
    *'get namespace '*) echo uid;;
    *) return 1;;
  esac
}
''', TOMO_STATE=tmp, EXPECTED_CONTEXT='approved', TOMO_INGRESS_REVIEWED='kamiwaza')
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn('a: connection receipt rejected', result.stdout)
            self.assertIn('b: applying the scrape failed', result.stdout)

    def test_discovery_failure_never_prunes(self):
        result = run(TOMO, '''
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *'api-resources'*) echo extensions.extensions.kamiwaza.io;;
    *'get extensions.'*) return 1;;
    *' get '*) echo installed;;
    *) echo "unexpected mutation: $*" >&2; return 1;;
  esac
}''', EXPECTED_CONTEXT='approved', TOMO_STATE=self.state)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('unexpected mutation', result.stderr)

    def test_same_extension_in_two_namespaces(self):
        names = set()
        for namespace, kind, label, component in [
            ('one', 'extensions', 'kamiwaza.io/extension', 'kamiwaza.io/component'),
            ('two', 'kamiwazaextensions', 'extensions.kamiwaza.io/deployment-id', 'extensions.kamiwaza.io/service'),
            ('three', 'extensions', 'kamiwaza.ai/extension', 'kamiwaza.ai/component'),
        ]:
            labels = {label: 'shared', component: 'api-backend'}
            with tempfile.TemporaryDirectory() as tmp:
                capture = Path(tmp) / 'scrape.yaml'
                result = run(TOMO, '''
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *'get namespace '*) echo namespace;;
    *'api-resources'*) echo "$KIND.extensions.kamiwaza.io";;
    *"get $KIND."*) echo shared;;
    *'get pods'*postgres*) echo 'unexpected database discovery' >&2; return 1;;
    *'get pods'*) echo "$API_PODS";;
    *'create -f -'*) echo --- >>"$CAPTURE"; cat >>"$CAPTURE"; echo created;;
    *) return 1;;
  esac
}''', '--namespace', namespace, CAPTURE=str(capture), KIND=kind, EXPECTED_CONTEXT='approved', TOMO_STATE=tmp, TOMO_INGRESS_REVIEWED=namespace,
                             API_PODS=json.dumps({'items': [{'metadata': {'labels': labels}}]}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('unexpected database discovery', result.stderr)
                policy, monitor = yaml.safe_load_all(capture.read_text())
                self.assertEqual(policy['metadata']['namespace'], namespace)
                self.assertEqual(monitor['spec']['namespaceSelector']['matchNames'], [namespace])
                self.assertEqual(monitor['spec']['selector']['matchLabels'], {label: 'shared'})
                relabel = monitor['spec']['podMetricsEndpoints'][0]['relabelings'][-1]
                self.assertEqual(relabel['sourceLabels'], ['__meta_kubernetes_pod_label_' + re.sub(r'\W', '_', label)])
                selector = monitor['spec']['selector']
                self.assertEqual(policy['spec']['podSelector'], selector)
                expression = selector['matchExpressions'][0]
                self.assertIn(labels[expression['key']], expression['values'])
                names.add(monitor['metadata']['name'])
        self.assertEqual(len(names), 3)

    def test_ambiguous_catalog_install_stops_before_writes(self):
        result = run(TOMO, """
kubectl() {
  case "$*" in
    'config current-context') echo approved;;
    *api-resources*) echo extensions.extensions.kamiwaza.io; echo kamiwazaextensions.extensions.kamiwaza.io;;
    *' get '*) echo same;;
    *) echo unexpected >&2; return 1;;
  esac
}""", '--extension', 'same', EXPECTED_CONTEXT='approved', TOMO_STATE=self.state)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Ambiguous Tomo', result.stderr)
        self.assertNotIn('unexpected', result.stderr)

    def test_database_selection_and_exec_deadline(self):
        pod = dict(metadata=dict(name='db', uid='pod', ownerReferences=[dict(controller=True, uid='db-owner')]),
                   status=dict(phase='Running', conditions=[dict(type='Ready', status='True')]))
        for pods in ([pod], [pod, pod], [pod | dict(status=dict(phase='Running', conditions=[]))],
                     [pod | dict(metadata=pod['metadata'] | dict(deletionTimestamp='now'))],
                     [pod | dict(metadata=pod['metadata'] | dict(ownerReferences=[]))]):
            result = run(TOMO, """
kubectl() {
  case "$*" in
    *api-resources*) echo extensions.extensions.kamiwaza.io;;
    'config current-context') echo approved;;
    *'get namespace '*) echo namespace;;
    *'get NetworkPolicy'*) echo '{"metadata":{"uid":"first","managedFields":[]}}';;
    *'get PodMonitor'*) echo '{"metadata":{"uid":"second","managedFields":[]}}';;

    *'get extensions.'*) echo lab;;
    *'get pods'*postgres*) echo "$PODS";;
    *'get pods'*) echo '{"items":[{"metadata":{"labels":{"kamiwaza.ai/extension":"lab","kamiwaza.ai/component":"api-backend"}}}]}';;
    *'diff --server-side'*) cat >/dev/null; echo scraped >&2;;
    *'create -f -'*) echo scraped >&2; if grep -q '^kind: PodMonitor'; then echo second; else echo first; fi;;
    *) return 1;;
  esac
}
timeout() { echo attempted >&2; return 124; }
""", '--database', '--extension', 'lab', TOMO_INGRESS_REVIEWED='kamiwaza', DB_CONTROLLER_UID='db-owner',
                         DB_SYSTEM_ID='42', EXPECTED_CONTEXT='approved', TOMO_STATE=self.state, PODS=json.dumps(dict(items=pods)))
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn('scraped', result.stderr)
            self.assertEqual('attempted' in result.stderr, pods == [pod])
            self.assertIn('lab: database schema lookup failed' if pods == [pod] else 'require one approved', result.stderr)

    def test_cleanup_respects_replacement_and_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt'
            receipt.write_text('Job tool-check original\n')
            Path(str(receipt) + '.target').write_text('approved\nkw-tool-sandbox\nlab\nsha256:' + 'a' * 64 + '\n')
            for current in ('original', 'replacement', '', 'wrong-context', 'wrong-namespace'):
                result = run(ROOT / 'extensions/remove-check.sh', '''
kubectl() {
  case "$*" in
    '--context approved --request-timeout=15s get namespace kw-tool-sandbox '*)
      if [[ $CURRENT == wrong-namespace ]]; then echo other; else echo lab; fi;;
    '--context approved --request-timeout=15s -n kw-tool-sandbox get jobs tool-check'*)
      if [[ $CURRENT == wrong-namespace ]]; then return 0; fi
      echo "$CURRENT";;
    '--context approved --request-timeout=30s delete --raw /apis/batch/v1/namespaces/kw-tool-sandbox/jobs/tool-check -f -')
      jq -er '.preconditions.uid, .propagationPolicy' >&2;;
    '--context approved -n kw-tool-sandbox wait --for=delete jobs/tool-check --timeout=5m') echo 'pods gone' >&2;;
    *) return 1;;
  esac
}''', 'kw-tool-sandbox', str(receipt), CURRENT=current,
                    EXPECTED_CONTEXT='other' if current == 'wrong-context' else 'approved')
                self.assertEqual(result.returncode == 0, current in ('original', ''))
                self.assertEqual('original' in result.stderr, current == 'original')
                # A deleted Job waits for its Pods before the check's policies go.
                self.assertEqual('Foreground\npods gone' in result.stderr, current == 'original')
            # A receipt without its Job record removes nothing.
            receipt.write_text('ServiceAccount tool-check original\n')
            result = run(ROOT / 'extensions/remove-check.sh', 'kubectl() { echo "unexpected: $*" >&2; [[ $* == *"get namespace"* ]] && echo lab; }',
                         'kw-tool-sandbox', str(receipt), EXPECTED_CONTEXT='approved')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('no tool-check Job record', result.stderr)
            self.assertNotIn('delete', result.stderr)
            # An application receipt has no Job and proceeds to its recorded objects.
            receipt.write_text('Extension isolated-tool original\n')
            result = run(ROOT / 'extensions/remove-check.sh', 'kubectl() { echo "unexpected: $*" >&2; [[ $* == *"get namespace"* ]] && echo lab; }',
                         'kw-tool-sandbox', str(receipt), EXPECTED_CONTEXT='approved')
            self.assertNotIn('Job record', result.stderr)
            self.assertIn('get extensions isolated-tool', result.stderr)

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
    *'get deployment '*) echo '{"metadata":{"generation":2},"spec":{"replicas":2},"status":{"observedGeneration":1,"availableReplicas":2,"readyReplicas":2}}';;
    *'get modeldeployments.'*|*'get pods'*) return 1;;
    *'get endpointslices.'*) echo endpoint;;
  esac
}''', KAMIWAZA_PLATFORM='lab')
        self.assertNotEqual(result.returncode, 0)
        for check in ('kamiwaza-platform-operator capacity is missing, stale or unavailable', 'cannot list Pods', 'cannot list ModelDeployments'):
            self.assertIn('[FAIL] ' + check, result.stdout)
        self.assertNotIn('[OK] no ModelDeployments', result.stdout)

    def test_edge_requires_an_observed_ready_endpoint(self):
        running = '{"metadata":{"name":"app"},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}'
        terminating = running.replace('"name":"app"', '"name":"app","deletionTimestamp":"2026-01-01T00:00:00Z"')
        for state, message, pod in [('ready', 'has ready endpoints', running),
                                    ('absent', 'has no ready endpoints', running),
                                    ('denied', 'cannot read EndpointSlices', running),
                                    ('ready', 'Pods not Ready or Succeeded', terminating)]:
            result = run(DIAG, r"""
timeout() { return 0; }
kubectl() {
  case "$*" in
    *'get deployment '*) echo '{"metadata":{"generation":2},"spec":{"replicas":1},"status":{"observedGeneration":2,"readyReplicas":1,"availableReplicas":1}}';;
    *'get kamiwazaplatform '*) echo '{"metadata":{"generation":1},"status":{"observedGeneration":1,"conditions":[{"type":"Ready","status":"True","observedGeneration":1}],"components":[{"name":"applicationAPI","state":"Ready"},{"name":"durableData","state":"Ready"},{"name":"identityAndAccess","state":"Ready"},{"name":"observability","state":"ExternalReady"}]}}';;
    *'get pods '*restartCount*) echo 'app 0';;
    *'get pods '*) printf '{"items":[%s]}' "$POD";;
    *'get modeldeployments.'*) echo '{"items":[]}';;
    *'get endpointslices.'*)
      case "$EDGE" in denied) return 1;; ready) echo 192.0.2.1;; esac;;
  esac
}
""", KAMIWAZA_PLATFORM='lab', EDGE=state, POD=pod)
            self.assertIn(message, result.stdout)
            # A terminating Pod still reports Running and Ready but is not healthy.
            self.assertEqual(result.returncode == 0, state == 'ready' and pod == running, result.stdout)

    def test_diagnostics_reject_stale_or_incomplete_platform_evidence(self):
        for observed, complete, catalog in ((7, True, False), (8, False, False), (8, True, False), (8, True, True)):
            components = [dict(name=name, state='Ready') for name in ('durableData', 'applicationAPI', 'identityAndAccess')]
            if catalog:
                components.append(dict(name='metadataCatalog', state='Blocked'))
            ready = dict(type='Ready', status='True', observedGeneration=observed)
            status = dict(conditions=[ready], observedGeneration=8, components=components if complete else [])
            result = run(DIAG, """
timeout() { return 0; }
kubectl() {
  case "$*" in
    *'get kamiwazaplatform '*) echo "$SNAPSHOT";;
  esac
}""", KAMIWAZA_PLATFORM='lab', SNAPSHOT=json.dumps(dict(metadata=dict(generation=8), status=status,
                spec=dict(components=dict(metadataCatalog=dict(enabled=catalog))))))
            self.assertEqual('Ready at current generation' in result.stdout, observed == 8)
            self.assertEqual('component status missing' in result.stdout, not complete or catalog)
            if catalog:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('metadataCatalog', result.stdout)

    def test_models_require_current_status_and_ready_generation(self):
        for observed, condition in [(2, 1), (1, 2), (2, None), (2, 2)]:
            model = dict(metadata=dict(name='fixture-model', generation=2), spec=dict(state='running'),
                         status=dict(phase='Ready', observedGeneration=observed, conditions=[
                             dict(type='Ready', status='True', observedGeneration=condition)]))
            result = run(DIAG, """
timeout() { return 0; }
kubectl() {
  case "$*" in *'get modeldeployments.'*) echo "$MODELS";; esac
}""", KAMIWAZA_PLATFORM='lab', MODELS=json.dumps(dict(items=[model])))
            current = condition == observed == 2
            self.assertEqual('all ModelDeployments match' in result.stdout, current)
            self.assertEqual('readiness: fixture-model' in result.stdout, not current)

    def test_certificate_cleanup_matches_created_release(self):
        text = (ROOT / 'security/certificate-lifecycle/README.md').read_text()
        cleanup = re.findall(r'```bash\n(.*?)```', text, re.S)[-1]
        inventory = 'certificate_inventory()' + text.split('certificate_inventory()', 1)[1].split('\n}')[0] + '\n}\n'
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp)
            (record / 'install.json').write_text(json.dumps(dict(context='fixture', namespace='lab', uid='old', cluster='a', revision='1')))
            script = record / 'cleanup.sh'
            script.write_text(inventory + 'certificate_inventory old >"$cert_record/expected.json"\n' + cleanup)
            for uid, stage in [('old', 'gone'), ('old', 'terminating'), ('old', 'timeout'),
                               ('old', 'changed'), ('old', 'recreated'), ('replacement', 'gone')]:
                result = run(script, """
helm() {
  [[ $1 == --kube-context && $2 == fixture ]] || return 1
  case "$*" in
    *status*) echo '{"namespace":"lab","name":"kamiwaza","version":1,"info":{"status":"deployed"}}';;
    *uninstall*) echo removed;;
  esac
}
kubectl() {
  if [[ $1 == config ]]; then echo fixture; return; fi
  [[ $1 == --context && $2 == fixture ]] || return 1
  case "$*" in
    *'--ignore-not-found -o jsonpath'*)
      case $STAGE in changed) echo replacement;; gone) return 0;; *) echo old;; esac;;
    *'wait --for=delete'*) [[ $STAGE != timeout && $* == *--timeout=15m* ]] || return 1; echo waited;;
    *'--ignore-not-found -o name'*) if [[ $STAGE == recreated ]]; then echo replacement; fi;;
    *'get pvc,secret'*) echo '{"items":[{"kind":"PersistentVolumeClaim","metadata":{"name":"disk","uid":"one"}},{"kind":"Secret","metadata":{"name":"login","uid":"two"}}]}';;
    *) echo '{"metadata":{"uid":"'"$LIVE"'"},"spec":{"clusterID":"a","deletionPolicy":"RetainData"}}';;
  esac
}
""", NS='lab', cert_record=tmp, EXPECTED_CONTEXT='fixture', HELM_KUBECONTEXT='other', LIVE=uid, STAGE=stage)
                self.assertEqual(result.returncode == 0, uid == 'old' and stage in ('gone', 'terminating'), result.stderr)
                self.assertEqual('waited' in result.stdout, stage in ('terminating', 'recreated'))
                self.assertEqual('removed' in result.stdout, uid == 'old')

    def test_read_failures_reach_the_summary(self):
        result = run(DIAG, """
timeout() { return 0; }
kubectl() {
  case "$*" in
    *'get deployment'*) echo '{"metadata":{"generation":2},"spec":{"replicas":2},"status":{"observedGeneration":2,"readyReplicas":2,"availableReplicas":2}}';;
    *' logs '*|*'get events'*) return 1;;
  esac
}""", KAMIWAZA_PLATFORM='lab')
        self.assertNotEqual(result.returncode, 0)
        for message in ('cannot read manager logs', 'cannot read Warning Events', '=== Summary'):
            self.assertIn(message, result.stdout)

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
    *'get kamiwazaplatform'*) echo '{"metadata":{"generation":8},"status":{"components":[{"name":"identityAndAccess","state":"DisabledByPlan"},{"name":"durableData","state":"Ready"}]}}';;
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

    def test_verified_forward_requires_matching_namespaces_and_key(self):
        for failure in ('context', 'namespace', 'pin', 'none'):
            result = run(LDAP / 'keycloak-declarative-common.sh', r"""
kubectl() {
  if [[ $1 == config ]]; then if [[ $FAILURE == context ]]; then echo other; else echo approved; fi; return; fi
  [[ $1 == --context && $2 == approved && $3 == --request-timeout=15s ]] || return 1
  case "$*" in
    *'namespace kamiwaza'*) echo platform;;
    *'namespace ldap'*) if [[ $FAILURE == namespace ]]; then echo other; else echo directory; fi;;
    *'get secret'*) echo read >&2; printf offline | base64;;
    *) return 1;;
  esac
}
curl() {
  [[ $* == *'--connect-to keycloak.test:443:127.0.0.1:8443'* && $* == *'--pinnedpubkey '* && $FAILURE != pin ]]
}
trap 'kc_decl_load_env apply || exit 10' EXIT
""", EXPECTED_CONTEXT='approved', PLATFORM_NS_UID='platform', LDAP_NS_UID='directory', FAILURE=failure,
                         KEYCLOAK_SERVICE_DNS='keycloak.test', KEYCLOAK_CA='offline', KEYCLOAK_PIN='sha256//'+'A'*43+'=',
                         KEYCLOAK_URL='https://localhost:8443')
            self.assertEqual(result.returncode == 0, failure == 'none', result.stderr)
            self.assertEqual(result.stderr.count('read'), 2 if failure == 'none' else 0)

    def test_mapper_requires_declared_config_and_correct_parent(self):
        for drift in ('parent', 'mode', 'none'):
            result = run(LDAP / 'keycloak-declarative-common.sh', r"""
check() {
  load_manifest
  find_mapper_component_id() { echo mapper; }
  kc_curl() {
    jq --arg drift "$DRIFT" '.id="mapper" | .parentId="approved" |
      if $drift=="parent" then .parentId="other" elif $drift=="mode" then .config.mode=["OTHER"] else . end' "$DECL_ROOT/mappers/group-ldap-mapper.json"
    echo 200
  }
  verify_mapper offline approved "$DECL_ROOT/mappers/group-ldap-mapper.json" || exit 9
}
trap check EXIT
""", KEYCLOAK_URL='https://example.invalid', DRIFT=drift)
            self.assertEqual(result.returncode == 0, drift == 'none', result.stderr)

    def test_remote_tls_exception_refused_before_setup(self):
        result = run(LDAP / 'keycloak-declarative-common.sh', '''
kubectl() { echo 'unexpected read' >&2; }
trap 'kc_decl_load_env apply || exit 10' EXIT
''', KEYCLOAK_INSECURE_TLS='1', KEYCLOAK_URL='https://example.invalid')
        self.assertEqual(result.returncode, 10)
        self.assertIn('Unverified TLS', result.stderr)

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

    def test_partial_sync_is_not_success(self):
        apply = (LDAP / 'apply-keycloak-ldap.sh').read_text()
        check = re.search(r'check_sync\(\) \{.*?\n\}', apply, re.S)[0]
        for counts in [dict(added=1, updated=0, failed=0), dict(added=1, updated=0, failed=2), dict(added=0, updated=0, failed=0), {}, dict(failed=-1)]:
            result = subprocess.run(['bash', '-c', check + '\ncheck_sync "$1"', 'sync', json.dumps(counts)],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode == 0, counts.get('failed') == 0 and counts.get('added') == 1)
            if counts.get('failed') == 2:
                self.assertEqual(json.loads(result.stdout), counts)
                self.assertIn('Keep the receipt', result.stderr)

    def test_all_three_users_must_match_the_provider(self):
        for owner in ('approved', 'unrelated'):
            result = run(LDAP / 'keycloak-declarative-common.sh', """
check() {
  load_manifest
  kc_curl() {
    case "$*" in
      *username=alice*) user=alice;;
      *username=bob*) user=bob;;
      *username=carol*) user=carol;;
    esac
    owner=approved
    if [[ $user == carol ]]; then owner=$OWNER; fi
    jq -n --arg user "$user" --arg id "$owner" '[{username:$user,federationLink:$id}]'
  }
  verify_fixture_users offline approved || exit 11
}
trap check EXIT
""", OWNER=owner, KEYCLOAK_URL='https://localhost:8443')
            self.assertEqual(result.returncode == 0, owner == 'approved', result.stderr)

    def test_fixture_groups_must_be_empty(self):
        for endpoint in ('members', 'children', 'realmMappings', 'clientMappings'):
            result = run(LDAP / 'keycloak-declarative-common.sh', """
check() {
  load_manifest
  find_group_id_by_path() { echo "${2#/}"; }
  kc_curl() {
    case "$*" in
      *"/groups/user/$ENDPOINT"*) echo '[{}]';;
      */groups/user/role-mappings*)
        case $ENDPOINT in
          clientMappings) echo '{"clientMappings":{"app":{"mappings":[{}]}}}';;
          realmMappings) echo '{"realmMappings":[{}]}';;
          *) echo '{}';;
        esac;;
      */role-mappings*) echo '{}';;
      *) echo '[]';;
    esac
  }
  check_fixture_groups offline || exit 11
}
trap check EXIT
""", ENDPOINT=endpoint, KEYCLOAK_URL='https://localhost:8443')
            self.assertEqual(result.returncode, 11, result.stderr)
            self.assertIn('Require empty group', result.stderr)

    def test_federation_teardown_requires_status_and_readback(self):
        commands = r"""
curl() {
  case "$*" in
    *'/protocol/openid-connect/token'*) echo '{"access_token":"offline"}';;
    *'-X DELETE'*'role-mappings/realm'*)
      cat >/dev/null
      if [[ $FAULT == grant ]]; then echo 302; else touch "$FEDERATION_STATE/revoked"; echo 204; fi;;
    *'role-mappings/realm'*)
      if [[ -e $FEDERATION_STATE/revoked && $FAULT != stale ]]; then echo '[]'; else echo '[{"id":"r"}]'; fi
      echo 200;;
    *'-X DELETE'*'/components/m'*) if [[ $FAULT == mapper ]]; then echo 302; else echo 204; fi;;
    *'/components/m'*) echo 404;;
    *'remove-imported-users'*) if [[ $FAULT == users ]]; then echo 302; else echo 204; fi;;
    *'-X DELETE'*'/components/p'*) if [[ $FAULT == provider ]]; then echo 302; else echo 204; fi;;
    *'/components/p'*) if [[ $FAULT == present ]]; then echo 200; else echo 404; fi;;
    *'parent=p'*) echo '[{"name":"ldap-groups","id":"m"}]'; echo 200;;
    *'/components'*) echo '[{"name":"Enterprise LDAP","id":"p"}]'; echo 200;;
    *) echo '{"id":"realm"}';;
  esac
}
"""
        for fault in ('grant', 'stale', 'mapper', 'users', 'provider', 'present', 'none'):
            with tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp)
                (state / 'provider').write_text('{"url":"https://example.invalid","realm":"realm","provider":"p"}')
                (state / 'grants').write_text('{"group":"g","role":"r"}\n')
                result = run(LDAP / 'revert-keycloak-ldap.sh', commands, FEDERATION_STATE=tmp, FAULT=fault,
                             KEYCLOAK_URL='https://example.invalid', KEYCLOAK_ADMIN_PASSWORD='offline')
                self.assertEqual(result.returncode == 0, fault == 'none', (fault, result.stderr))
                self.assertEqual('Done.' in result.stdout, fault == 'none')
                self.assertTrue((state / 'provider').is_file() and (state / 'grants').is_file())

    def test_grant_is_recorded_before_an_unconfirmed_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run(LDAP / 'keycloak-declarative-common.sh', r"""
grant() {
  group_path_from_name() { echo /user; }
  find_group_id_by_path() { echo g; }
  find_realm_role_representation_by_name() { echo '{"id":"r","name":"role"}'; }
  kc_admin_api() { echo https://keycloak.invalid/admin; }
  realm_name() { echo realm; }
  kc_curl() { if [[ $* == *'-X POST'* ]]; then return 28; fi; echo '[]'; }
  fixture_groups=$'user\tg\n'
  ensure_group_has_realm_role offline user role
}
trap grant EXIT
""", FEDERATION_STATE=tmp)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertEqual(json.loads((Path(tmp) / 'grants').read_text()), {'group': 'g', 'role': 'r', 'name': 'role'})

    def test_provider_collision_and_changed_receipt_stop_before_writes(self):
        commands = '''
curl() {
  case "$*" in
    *'/protocol/openid-connect/token'*) echo '{"access_token":"offline"}';;
    *'-X '*) echo 'unexpected write' >&2; return 1;;
    *'/components'*) echo '[{"name":"Enterprise LDAP","id":"other"}]'; echo 200;;
    *) echo '{"id":"realm"}';;
  esac
}'''
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'run'
            for action in ('apply', 'revert'):
                if action == 'revert':
                    state.mkdir()
                    (state / 'provider').write_text(json.dumps(dict(url='https://example.invalid', realm='realm', provider='first')))
                    (state / 'grants').write_text('{"group":"g","role":"r"}\n')
                result = run(LDAP / f'{action}-keycloak-ldap.sh', commands, FEDERATION_STATE=str(state),
                             KEYCLOAK_URL='https://example.invalid', KEYCLOAK_ADMIN_PASSWORD='offline', LDAP_BIND_PASSWORD='offline')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Provider', result.stderr)
                self.assertNotIn('unexpected write', result.stderr)
