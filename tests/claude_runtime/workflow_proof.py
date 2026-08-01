"""Static test mixins for claude_runtime."""

from __future__ import annotations

from tests._claude_runtime_support import (
    Path,
    REPO_ROOT,
    SDK_PACKAGE,
    SDK_VERSION,
    SOURCE_ROOT,
    WORK_ROOT,
    ZOD_VERSION,
    canonical_workflow_probe_input,
    json,
    os,
    shutil,
    subprocess,
    tempfile,
    unittest,
    workflow_probe_input_sha256,
    write_json,
)
class CompiledFakeWorkerTestPart1:

    @classmethod
    def setUpClass(cls) -> None:
        node = Path(os.environ.get("DEVROOT", str(REPO_ROOT.parent))) / "node" / "node.exe"
        compiler = REPO_ROOT / "extension" / "node_modules" / "typescript" / "bin" / "tsc"
        if not node.is_file() or not compiler.is_file():
            raise unittest.SkipTest("warm DEVROOT Node/TypeScript is unavailable")
        cls._temporary = tempfile.TemporaryDirectory(prefix="claude-worker-fake-", dir=WORK_ROOT)
        cls.root = Path(cls._temporary.name)
        cls.package = cls.root / "package"
        shutil.copytree(SOURCE_ROOT, cls.package)
        sdk = cls.package / "node_modules/@anthropic-ai/claude-agent-sdk"
        zod = cls.package / "node_modules/zod"
        sdk.mkdir(parents=True)
        zod.mkdir(parents=True)
        write_json(sdk / "package.json", {"name": SDK_PACKAGE, "version": SDK_VERSION, "type": "module"})
        write_json(zod / "package.json", {"name": "zod", "version": ZOD_VERSION, "type": "module"})
        (sdk / "index.d.ts").write_text(
            "type FakeCallToolResult={content:Array<{type:'text';text:string}>;isError?:boolean};\n"
            "type FakeTextBlock={type:'text';text:string}; type FakeImageBlock={type:'image';"
            "source:{type:'base64';media_type:'image/png'|'image/jpeg'|'image/webp'|'image/gif';data:string}};\n"
            "export type SDKMessage=any; export type SDKUserMessage={type:'user';"
            "message:{role:'user'|'assistant'|'system';content:string|Array<FakeTextBlock|FakeImageBlock>};"
            "parent_tool_use_id:string|null;origin?:{kind:string}};\n"
            "export interface Query extends AsyncIterable<any>{initializationResult():Promise<any>;"
            "supportedModels():Promise<any[]>;mcpServerStatus():Promise<any[]>;interrupt():Promise<void>;"
            "stopTask(taskId:string):Promise<void>;close():void;}\n"
            "export function tool(name:string,description:string,schema:any,"
            "handler:(args:Record<string,unknown>)=>Promise<FakeCallToolResult>):any;\n"
            "export function createSdkMcpServer(options:any):any; export function query(args:any):Query;\n",
            encoding="utf-8",
        )
        (sdk / "index.js").write_text(
            "export function tool(name,description,schema,handler){return {name,description,schema,handler};}\n"
            "export function createSdkMcpServer(options){return {type:'sdk',name:options.name,__tools:options.tools};}\n"
            "function authValue(name){const value=process.env[name];return value==='missing'?undefined:(value||'oauth');}\n"
            "function surfaceValue(name){const value=process.env[name];return value==='missing'?undefined:value==='malformed'?{}:value==='nonempty'?['unexpected']:[];}\n"
            "const defaultEfforts=process.env.FAKE_NO_EFFORT==='1'?[]:['low','high'];"
            "const models=process.env.FAKE_MODEL_CATALOG?JSON.parse(process.env.FAKE_MODEL_CATALOG):"
            "[{value:'model-a',displayName:'Model A',description:'fake',supportedEffortLevels:defaultEfforts,"
            "supportsAdaptiveThinking:true,supportsFastMode:false}];\n"
            "let queryCount=0;let initCount=0;let promptCount=0;\n"
            "class FakeQuery{constructor(args){this.args=args;this.closed=false;queryCount+=1;}"
            "async initializationResult(){initCount+=1;const env=this.args.options.env;const expected=process.env.FAKE_EXPECT_RETRIES;"
            "if(expected==='absent'&&Object.hasOwn(env,'CLAUDE_CODE_MAX_RETRIES'))throw new Error('retry override leaked');"
            "if(expected==='0'&&env.CLAUDE_CODE_MAX_RETRIES!=='0')throw new Error('retry override missing');"
            "const expectedEffort=process.env.FAKE_EXPECT_EFFORT;"
            "if(expectedEffort&&this.args.options.effort!==expectedEffort)throw new Error('effort selection drift');"
            "if(process.env.FAKE_ASSERT_ENV_SANITIZED&&Object.keys(env).some(k=>/(?:CREDENTIAL|_API_KEY$|_AUTH_TOKEN$|_SESSION_TOKEN$|_TOKEN$|^NODE_OPTIONS$|^NODE_PATH$)/i.test(k)))throw new Error('unsafe env');"
            "const api=authValue('FAKE_AUTH_SOURCE');const token=process.env.FAKE_TOKEN_SOURCE?authValue('FAKE_TOKEN_SOURCE'):api;"
            "return {commands:[],agents:surfaceValue('FAKE_CONTROL_AGENTS'),skills:surfaceValue('FAKE_CONTROL_SKILLS'),"
            "plugins:surfaceValue('FAKE_CONTROL_PLUGINS'),models,account:{apiKeySource:api,tokenSource:token}};}"
            "async supportedModels(){return models;} async mcpServerStatus(){return [{name:'kaizen',status:'connected'}];}"
            "async interrupt(){} async stopTask(_taskId){} close(){this.closed=true;}"
            "async *[Symbol.asyncIterator](){const o=this.args.options;const auth=process.env.FAKE_INIT_AUTH_SOURCE||authValue('FAKE_AUTH_SOURCE');"
            "yield {type:'system',subtype:'init',apiKeySource:auth,model:o.model||'model-a',permissionMode:o.permissionMode,"
            "tools:process.env.FAKE_EXTRA_TOOL?[...o.allowedTools,'Bash']:o.allowedTools,"
            "agents:surfaceValue('FAKE_INIT_AGENTS'),skills:surfaceValue('FAKE_INIT_SKILLS'),"
            "plugins:surfaceValue('FAKE_INIT_PLUGINS'),"
            "mcp_servers:[{name:'kaizen',status:'connected'}]};"
            "for await(const message of this.args.prompt){const value=message.message.content;"
             "const text=typeof value==='string'?value:(value.find(x=>x.type==='text')?.text||'');"
             "promptCount+=1;const callbackScenario=process.env.FAKE_WORKFLOW_CALLBACK;"
             "const workflowCallbackInput=process.env.FAKE_WORKFLOW_INPUT?JSON.parse(process.env.FAKE_WORKFLOW_INPUT):{script:'return 1'};"
             "if(callbackScenario==='can-nested')await o.canUseTool('Workflow',workflowCallbackInput,{toolUseID:'workflow-callback',agentID:'nested-agent'});"
             "else if(callbackScenario==='can-malformed')await o.canUseTool('Workflow',workflowCallbackInput,{toolUseID:'workflow-callback',agentID:{malformed:true}});"
             "else if(callbackScenario==='pre-nested')await o.hooks.PreToolUse[0].hooks[0]({hook_event_name:'PreToolUse',tool_name:'Workflow',tool_input:workflowCallbackInput,tool_use_id:'workflow-callback',agent_id:'nested-agent'});"
             "else if(callbackScenario==='pre-malformed')await o.hooks.PreToolUse[0].hooks[0]({hook_event_name:'PreToolUse',tool_name:'Workflow',tool_input:workflowCallbackInput,tool_use_id:'workflow-callback',agent_id:{malformed:true}});"
             "else if(callbackScenario==='parent-duplicate'){await o.canUseTool('Workflow',workflowCallbackInput,{toolUseID:'workflow-callback'});await o.hooks.PreToolUse[0].hooks[0]({hook_event_name:'PreToolUse',tool_name:'Workflow',tool_input:workflowCallbackInput,tool_use_id:'workflow-callback'});}"
             "else if(callbackScenario==='nested-kaizen')await o.canUseTool('mcp__kaizen__kaizen_read_file',{path:'README.md',start_line:1,end_line:1,max_bytes:4096},{toolUseID:'nested-read',agentID:'nested-agent'});"
             "if(process.env.FAKE_ASSERT_TURN_BUDGET_RESET==='1'"
            "&&(queryCount!==1||initCount!==1||o.maxTurns!==1))throw new Error('query/init/maxTurns drift');"
            "if(text.includes('PROPOSE')){const item=o.mcpServers.kaizen.__tools.find(x=>x.name==='kaizen_propose_changes');"
            "await item.handler({summary:'fixture',changes:[{kind:'modify',path:'target.txt',content:'replacement'}]});}"
            "else if(text.includes('TOOL')){const item=o.mcpServers.kaizen.__tools.find(x=>x.name==='kaizen_run_process');"
            "await item.handler({executable:'fixture.exe',argv:['--ok'],cwd:'.',timeout_ms:1000});}"
            "yield {type:'stream_event',event:{type:'content_block_delta',delta:{type:'text_delta',text:'fake-delta'}}};"
            "const assistantModel=process.env.FAKE_ASSISTANT_MODEL;"
            "if(assistantModel!=='missing')yield {type:'assistant',message:{model:assistantModel||o.model||'model-a'}};"
            "const usageMode=process.env.FAKE_MODEL_USAGE;const modelUsage=usageMode==='selected'?{[o.model||'model-a']:{}}:usageMode==='conflict'?{'wrong-model':{}}:undefined;"
            "const finalResult=process.env.FAKE_ASSERT_TURN_BUDGET_RESET==='1'?`fake-final:q${queryCount}:i${initCount}:p${promptCount}:m${o.maxTurns}`:'fake-final';"
            "yield {type:'result',subtype:'success',is_error:false,result:finalResult,num_turns:1,stop_reason:'end_turn',"
            "terminal_reason:'completed',...(modelUsage?{modelUsage}:{})};}}} export function query(args){return new FakeQuery(args);}\n",
            encoding="utf-8",
        )
        (zod / "index.d.ts").write_text("export const z:any;\n", encoding="utf-8")
        (zod / "index.js").write_text(
            "const chain=new Proxy(function(){},{get(_t,p){if(p==='safeParse')return value=>({success:!(value&&typeof value==='object'&&('shell' in value||(typeof value.timeout_ms==='number'&&value.timeout_ms<1000)))});if(p==='strict'||p==='superRefine'||p==='optional'||p==='default'||p==='min'||p==='max'||p==='int'||p==='describe')return ()=>chain;return chain;},apply(){return chain;}});"
            "export const z=new Proxy({}, {get(){return (..._args)=>chain;}});\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [str(node), str(compiler), "-p", str(cls.package / "tsconfig.json"),
             "--noImplicitAny", "false", "--types", "node", "--typeRoots",
             str(REPO_ROOT / "extension/node_modules/@types")],
            cwd=cls.package,
            env={**os.environ, "TEMP": str(cls.root / "temp"), "TMP": str(cls.root / "temp")},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if result.returncode != 0:
            raise AssertionError(f"offline fake worker compile failed: {result.stdout}\n{result.stderr}")
        cls.node = node
        cls.worker = cls.package / "dist/worker.js"

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temporary.cleanup()

    def setUp(self) -> None:
        self.workspace = self.root / f"workspace-{id(self)}"
        self.session = self.root / f"session-{id(self)}"
        self.cache = self.root / f"cache-{id(self)}"
        for path in (self.workspace, self.session, self.cache):
            path.mkdir(parents=True)
        self.processes: list[subprocess.Popen[str]] = []
        self._worker_output_context: dict[int, tuple[subprocess.Popen[str], list[str]]] = {}
        self._worker_reader_threads: dict[int, tuple[threading.Thread, threading.Thread]] = {}
        self._deferred_frames: dict[int, list[dict[str, object]]] = {}
        self._journal_assemblers: dict[int, JournalAssembler] = {}
        self._journal_payloads: dict[str, bytes] = {}
        self._journal_boundaries: dict[str, str] = {}
        self._journal_committers: dict[int, object] = {}
        self._ignored_response_ids: set[str] = set()
        self._sent_frames: list[dict[str, object]] = []
        self._host_sequence = 0

    def test_workflow_live_proof_requires_one_correlated_nested_trace(self) -> None:
        script = """
import { WorkflowProofTracker } from './dist/workflow.js';
const parent = new WorkflowProofTracker();
parent.bind('tool-a', 'task-a'); parent.start('task-a', 'tool-a', 'local_workflow');
parent.nested(undefined); parent.stop('task-a'); parent.terminal('task-a');
const mixed = new WorkflowProofTracker();
mixed.bind('tool-a', 'task-a'); mixed.bind('tool-b', 'task-b');
mixed.start('task-a', 'tool-a', 'local_workflow'); mixed.start('task-b', 'tool-b', 'local_workflow');
mixed.nested('agent-a'); mixed.stop('task-a'); mixed.terminal('task-a'); mixed.stop('task-b'); mixed.terminal('task-b');
const crossed = new WorkflowProofTracker();
crossed.bind('tool-a', 'task-a'); crossed.bind('tool-b', 'task-b');
crossed.start('task-a', 'tool-a', 'local_workflow'); crossed.nested('agent-a'); crossed.stop('task-b'); crossed.terminal('task-a');
const exact = new WorkflowProofTracker();
exact.bind('tool-a', 'task-a'); exact.start('task-a', 'tool-a', 'local_workflow');
exact.nested('agent-a'); exact.stop('task-a'); exact.terminal('task-a');
process.stdout.write(JSON.stringify({parent: parent.isProven(), mixed: mixed.isProven(), crossed: crossed.isProven(), exact: exact.isProven()}));
"""
        result = subprocess.run(
            [str(self.node), "--input-type=module", "-e", script],
            cwd=self.package, capture_output=True, text=True, timeout=20, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"parent": False, "mixed": False, "crossed": False, "exact": True})

    def test_private_workflow_probe_hash_and_trace_are_cross_runtime_exact(self) -> None:
        """Compile-run the private probe validator/tracker and compare its canonical hash with Python sort-key JSON."""
        script = """
import { SourceTextModule } from 'node:vm';
import { workflowInput } from './dist/workflow.js';
import {
  WORKFLOW_PROBE_AGENT_PROMPT,
  WORKFLOW_PROBE_READ_INPUT,
  WORKFLOW_PROBE_READ_TOOL,
  WORKFLOW_PROBE_SCRIPT,
  WorkflowProbeTracker,
  canonicalWorkflowProbeInput,
  validateCanonicalWorkflowProbeInput,
  workflowProbeInputSha256,
} from './dist/workflow_probe.js';
const probeId = 'probe-fixed-1';
const input = canonicalWorkflowProbeInput(probeId);
const validated = validateCanonicalWorkflowProbeInput(input);
const validResumeInput = workflowInput({script: WORKFLOW_PROBE_SCRIPT,resumeFromRunId:'wf_resume-1'});
let invalidResumeField; try { workflowInput({script:WORKFLOW_PROBE_SCRIPT,resumeFromRunId:'provider-run-1'}); } catch (error) { invalidResumeField=error.field; }
const bodyOffset = WORKFLOW_PROBE_SCRIPT.indexOf("phase('Read')");
const parsedMeta = new SourceTextModule(WORKFLOW_PROBE_SCRIPT.slice(0, bodyOffset));
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const observedCalls = {phases: [], agents: []};
const executableResult = await new AsyncFunction(
  'phase',
  'agent',
  WORKFLOW_PROBE_SCRIPT.replace('export const meta =', 'const meta ='),
)(
  (title) => observedCalls.phases.push(title),
  async (prompt, options) => { observedCalls.agents.push({prompt, options}); return 'probe-agent-active'; },
);
const scriptShape = {
  status: parsedMeta.status,
  beginsWithMeta: WORKFLOW_PROBE_SCRIPT.startsWith('export const meta = {\\n'),
  agentCalls: observedCalls.agents.length,
  phaseCalls: observedCalls.phases,
  executableResult,
  carriesExactPrompt: WORKFLOW_PROBE_SCRIPT.includes(`return await agent('${WORKFLOW_PROBE_AGENT_PROMPT}'`),
};
const tracker = new WorkflowProbeTracker();
tracker.launch('tool-a', input);
tracker.bind('tool-a', 'task-a');
tracker.start('task-a', 'tool-a', 'local_workflow');
tracker.nested('agent-a', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
const control = {op:'workflow.probe_stop',probe_id:probeId,workflow_id:'workflow-a',tool_use_id:'tool-a',task_id:'task-a',input_sha256:workflowProbeInputSha256(probeId)};
const correlation = tracker.validateStop(control);
tracker.stop(correlation);
tracker.terminal('task-a');
const proof = tracker.proof(probeId);
const unsafe = new WorkflowProbeTracker();
unsafe.launch('tool-b', input); unsafe.bind('tool-b', 'task-b'); unsafe.start('task-b', 'tool-b', 'local_workflow');
unsafe.nested('agent-b', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT, extra:true}, false);
let unsafeCode; try { unsafe.validateStop({...control,workflow_id:'workflow-b',tool_use_id:'tool-b',task_id:'task-b'}); } catch (error) { unsafeCode=error.code; }
const wrongTool = new WorkflowProbeTracker();
wrongTool.launch('tool-wrong', input); wrongTool.bind('tool-wrong', 'task-wrong'); wrongTool.start('task-wrong', 'tool-wrong', 'local_workflow');
wrongTool.nested('agent-wrong', 'mcp__kaizen__kaizen_write_file', {...WORKFLOW_PROBE_READ_INPUT}, false);
let wrongToolCode; try { wrongTool.validateStop({...control,workflow_id:'workflow-wrong',tool_use_id:'tool-wrong',task_id:'task-wrong'}); } catch (error) { wrongToolCode=error.code; }
const malformedAgentCodes = {};
for (const [label, agentId] of [['missing', undefined], ['empty', ''], ['oversized', 'x'.repeat(257)]]) {
  const malformedAgent = new WorkflowProbeTracker();
  const toolId=`tool-${label}`; const taskId=`task-${label}`;
  malformedAgent.launch(toolId, input); malformedAgent.bind(toolId, taskId); malformedAgent.start(taskId, toolId, 'local_workflow');
  malformedAgent.nested(`agent-valid-${label}`, WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
  malformedAgent.nested(agentId, WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
  try { malformedAgent.validateStop({...control,workflow_id:`workflow-${label}`,tool_use_id:toolId,task_id:taskId}); } catch (error) { malformedAgentCodes[label]=error.code; }
}
const secondLaunchCodes = {};
for (const [label, toolId, secondInput] of [['noncanonical', 'tool-second-noncanonical', {script:'return 1'}], ['different', 'tool-second-different', input]]) {
  const secondLaunch = new WorkflowProbeTracker();
  secondLaunch.launch('tool-first', input); secondLaunch.launch(toolId, secondInput);
  secondLaunch.bind('tool-first', 'task-first'); secondLaunch.start('task-first', 'tool-first', 'local_workflow');
  secondLaunch.nested('agent-first', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
  try { secondLaunch.validateStop({...control,workflow_id:`workflow-${label}`,tool_use_id:'tool-first',task_id:'task-first'}); } catch (error) { secondLaunchCodes[label]=error.code; }
}
const preStart = new WorkflowProbeTracker();
preStart.launch('tool-prestart', input); preStart.bind('tool-prestart', 'task-prestart');
preStart.nested('agent-prestart', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
preStart.start('task-prestart', 'tool-prestart', 'local_workflow');
preStart.nested('agent-after-start', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
let preStartCode; try { preStart.validateStop({...control,workflow_id:'workflow-prestart',tool_use_id:'tool-prestart',task_id:'task-prestart'}); } catch (error) { preStartCode=error.code; }
const duplicate = new WorkflowProbeTracker();
duplicate.launch('tool-duplicate', input); duplicate.launch('tool-duplicate', {...input});
duplicate.bind('tool-duplicate', 'task-duplicate'); duplicate.start('task-duplicate', 'tool-duplicate', 'local_workflow');
duplicate.nested('agent-duplicate', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
const duplicateControl={...control,workflow_id:'workflow-duplicate',tool_use_id:'tool-duplicate',task_id:'task-duplicate'};
const duplicateCorrelation=duplicate.validateStop(duplicateControl); duplicate.stop(duplicateCorrelation); duplicate.terminal('task-duplicate');
const duplicateProof=duplicate.proof(probeId);
const replay = new WorkflowProbeTracker();
replay.launch('tool-c', input); replay.bind('tool-c', 'task-c'); replay.start('task-c', 'tool-c', 'local_workflow');
replay.nested('agent-c', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
const replayControl={...control,workflow_id:'workflow-c',tool_use_id:'tool-c',task_id:'task-c'};
replay.validateStop(replayControl);
let replayCode; try { replay.validateStop({...replayControl,task_id:'task-other'}); } catch (error) { replayCode=error.code; }
let malformedCode; try { replay.validateStop({...replayControl,extra:true}); } catch (error) { malformedCode=error.code; }
const race = new WorkflowProbeTracker();
race.launch('tool-race', input); race.bind('tool-race', 'task-race'); race.start('task-race', 'tool-race', 'local_workflow');
race.nested('agent-race', WORKFLOW_PROBE_READ_TOOL, {...WORKFLOW_PROBE_READ_INPUT}, true);
const raceControl={...control,workflow_id:'workflow-race',tool_use_id:'tool-race',task_id:'task-race'};
const raceCorrelation=race.validateStop(raceControl); race.terminal('task-race');
let preStopProofCode; try { race.proof(probeId); } catch (error) { preStopProofCode=error.code; }
race.stop(raceCorrelation);
const completionRaceProof=race.proof(probeId);
process.stdout.write(JSON.stringify({input,validated,validResumeInput,invalidResumeField,scriptShape,hash:workflowProbeInputSha256(probeId),proof,unsafeCode,wrongToolCode,malformedAgentCodes,secondLaunchCodes,preStartCode,duplicateProof,replayCode,malformedCode,preStopProofCode,completionRaceProof}));
"""
        result = subprocess.run(
            [str(self.node), "--experimental-vm-modules", "--input-type=module", "-e", script],
            cwd=self.package, capture_output=True, text=True, timeout=20, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        observed = json.loads(result.stdout)
        expected_input = canonical_workflow_probe_input("probe-fixed-1")
        expected_hash = workflow_probe_input_sha256("probe-fixed-1")
        self.assertEqual(observed["input"], expected_input)
        self.assertEqual(observed["validated"], {
            "probeId": "probe-fixed-1", "input": expected_input, "inputSha256": expected_hash,
        })
        self.assertEqual(observed["validResumeInput"], {
            "script": expected_input["script"], "resumeFromRunId": "wf_resume-1",
        })
        self.assertEqual(observed["invalidResumeField"], "workflow.input.resumeFromRunId")
        self.assertEqual(observed["hash"], expected_hash)
        self.assertEqual(observed["scriptShape"], {
            "status": "unlinked",
            "beginsWithMeta": True,
            "agentCalls": 1,
            "phaseCalls": ["Read"],
            "executableResult": "probe-agent-active",
            "carriesExactPrompt": True,
        })
        self.assertEqual(observed["proof"], {
            "probe_id": "probe-fixed-1", "workflow_id": "workflow-a", "tool_use_id": "tool-a",
            "task_id": "task-a", "input_sha256": expected_hash,
        })
        self.assertEqual(observed["unsafeCode"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertEqual(observed["wrongToolCode"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertEqual(observed["malformedAgentCodes"], {
            "missing": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
            "empty": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
            "oversized": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
        })
        self.assertEqual(observed["secondLaunchCodes"], {
            "noncanonical": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
            "different": "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED",
        })
        self.assertEqual(observed["preStartCode"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertEqual(observed["duplicateProof"], {
            "probe_id": "probe-fixed-1", "workflow_id": "workflow-duplicate", "tool_use_id": "tool-duplicate",
            "task_id": "task-duplicate", "input_sha256": expected_hash,
        })
        self.assertEqual(observed["replayCode"], "DENIED_MODEL_IO_REPLAY_MISMATCH")
        self.assertEqual(observed["malformedCode"], "DENIED_WORKER_PROTOCOL")
        self.assertEqual(observed["preStopProofCode"], "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED")
        self.assertEqual(observed["completionRaceProof"], {
            "probe_id": "probe-fixed-1", "workflow_id": "workflow-race", "tool_use_id": "tool-race",
            "task_id": "task-race", "input_sha256": expected_hash,
        })

    def tearDown(self) -> None:
        for process in self.processes:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
                self._join_worker_readers(process)
            finally:
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()

    def register_directory_link_cleanup(self, link: Path) -> None:
        def remove_link() -> None:
            if not os.path.lexists(link):
                return
            if os.name == "nt":
                try:
                    os.rmdir(link)
                    return
                except OSError:
                    pass
            link.unlink(missing_ok=True)

        self.addCleanup(remove_link)

    def make_directory_link(self, link: Path, target: Path) -> None:
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            if os.name != "nt" or os.path.lexists(link):
                self.skipTest(f"directory reparse fixture unavailable: {error}")
            comspec = os.environ.get("COMSPEC")
            if not comspec:
                self.skipTest("COMSPEC unavailable for directory-junction fixture")
            result = subprocess.run(
                [comspec, "/d", "/c", "mklink", "/J", str(link), str(target)],
                capture_output=True, text=True, timeout=10, check=False,
            )
            if result.returncode != 0:
                self.skipTest(f"directory-junction fixture unavailable: {result.stderr or result.stdout}")
        self.register_directory_link_cleanup(link)

    def make_directory_junction(self, link: Path, target: Path) -> None:
        if os.name != "nt":
            self.skipTest("Windows directory junction fixture")
        comspec = os.environ.get("COMSPEC")
        if not comspec:
            self.skipTest("COMSPEC unavailable for directory-junction fixture")
        result = subprocess.run(
            [comspec, "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if result.returncode != 0:
            self.skipTest(f"directory-junction fixture unavailable: {result.stderr or result.stdout}")
        self.register_directory_link_cleanup(link)
        is_junction = getattr(link, "is_junction", None)
        if callable(is_junction) and not is_junction():
            self.fail("mklink /J did not produce a directory junction")
