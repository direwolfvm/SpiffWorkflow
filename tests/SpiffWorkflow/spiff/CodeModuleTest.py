import json
import unittest

from SpiffWorkflow import TaskState
from SpiffWorkflow.bpmn import BpmnWorkflow
from SpiffWorkflow.bpmn.script_engine import PythonScriptEngine
from SpiffWorkflow.spiff.specs.code_module import CodeModule
from SpiffWorkflow.spiff.script_engine import CodeModuleEnvironment

from .BaseTestCase import BaseTestCase


class CodeModuleEnvironmentTest(unittest.TestCase):
    """Unit tests for the CodeModuleEnvironment class."""

    CORRELATE = CodeModuleEnvironment

    def test_compile_modules_with_string_code(self):
        """Code modules provided as raw strings should compile correctly."""
        env = CodeModuleEnvironment(code_modules={
            'utils': 'def add(a, b):\n    return a + b',
        })
        self.assertIn('add', env._module_exports)

    def test_compile_modules_with_code_module_objects(self):
        """Code modules provided as CodeModule objects should compile correctly."""
        module = CodeModule('utils', code='def multiply(a, b):\n    return a * b')
        env = CodeModuleEnvironment(code_modules={'utils': module})
        self.assertIn('multiply', env._module_exports)

    def test_module_exports_available_in_evaluate(self):
        """Functions defined in code modules should be callable in evaluate()."""
        env = CodeModuleEnvironment(code_modules={
            'math_utils': 'def double(n):\n    return n * 2',
        })
        result = env.evaluate('double(5)', {})
        self.assertEqual(result, 10)

    def test_module_exports_available_in_execute(self):
        """Functions defined in code modules should be callable in execute()."""
        env = CodeModuleEnvironment(code_modules={
            'math_utils': 'def double(n):\n    return n * 2',
        })
        context = {}
        env.execute('result = double(5)', context)
        self.assertEqual(context['result'], 10)

    def test_module_exports_cleaned_from_context(self):
        """Module-exported functions should not persist in task data."""
        env = CodeModuleEnvironment(code_modules={
            'utils': 'def helper():\n    return 42',
        })
        context = {}
        env.execute('x = helper()', context)
        self.assertEqual(context['x'], 42)
        self.assertNotIn('helper', context)

    def test_imports_survive_by_default(self):
        """When restrict_imports=False, imported modules should survive in context."""
        env = CodeModuleEnvironment(restrict_imports=False)
        context = {}
        env.execute('import json\nresult = json.dumps({"a": 1})', context)
        self.assertEqual(context['result'], '{"a": 1}')
        self.assertIn('json', context)

    def test_imports_stripped_when_restricted(self):
        """When restrict_imports=True, imported modules should be stripped."""
        env = CodeModuleEnvironment(restrict_imports=True)
        context = {}
        env.execute('import json\nresult = json.dumps({"a": 1})', context)
        self.assertEqual(context['result'], '{"a": 1}')
        self.assertNotIn('json', context)

    def test_imports_in_code_modules(self):
        """Code modules should be able to import and use libraries."""
        env = CodeModuleEnvironment(code_modules={
            'json_utils': 'import json\ndef to_json(obj):\n    return json.dumps(obj)',
        })
        context = {}
        env.execute('result = to_json({"key": "value"})', context)
        self.assertEqual(json.loads(context['result']), {"key": "value"})

    def test_set_code_modules(self):
        """set_code_modules should recompile and update available exports."""
        env = CodeModuleEnvironment()
        self.assertEqual(env._module_exports, {})

        env.set_code_modules({'utils': 'def greet():\n    return "hello"'})
        result = env.evaluate('greet()', {})
        self.assertEqual(result, 'hello')

    def test_multiple_modules(self):
        """Multiple code modules should all be available."""
        env = CodeModuleEnvironment(code_modules={
            'mod_a': 'def func_a():\n    return "a"',
            'mod_b': 'def func_b():\n    return "b"',
        })
        context = {}
        env.execute('x = func_a()\ny = func_b()', context)
        self.assertEqual(context['x'], 'a')
        self.assertEqual(context['y'], 'b')

    def test_later_module_can_call_earlier_module_functions(self):
        """Functions in later modules should be able to call functions from earlier modules."""
        env = CodeModuleEnvironment(code_modules={
            'group_utils': 'def add(a, b):\n    return a + b',
            'model_scripts': 'def pre_script(task_data):\n    task_data["result"] = add(3, 5)',
        })
        context = {}
        env.execute('pre_script(locals())', context)
        self.assertEqual(context['result'], 8)

    def test_module_with_constants(self):
        """Code modules can export constants, not just functions."""
        env = CodeModuleEnvironment(code_modules={
            'config': 'TAX_RATE = 0.08\nMAX_ITEMS = 100',
        })
        context = {}
        env.execute('tax = 50 * TAX_RATE', context)
        self.assertEqual(context['tax'], 4.0)

    def test_module_none_code_skipped(self):
        """Code modules with None code should be silently skipped."""
        module = CodeModule('placeholder', code=None)
        env = CodeModuleEnvironment(code_modules={'placeholder': module})
        self.assertEqual(env._module_exports, {})

    def test_environment_globals_and_modules_combined(self):
        """Environment globals and module exports should both be available."""
        env = CodeModuleEnvironment(
            environment_globals={'builtin_func': lambda x: x * 3},
            code_modules={'utils': 'def module_func(x):\n    return x + 1'},
        )
        context = {}
        env.execute('a = builtin_func(2)\nb = module_func(a)', context)
        self.assertEqual(context['a'], 6)
        self.assertEqual(context['b'], 7)


class CodeModuleParserTest(BaseTestCase):
    """Tests for parsing code modules from BPMN XML."""

    CORRELATE = CodeModule

    def testParseCodeModules(self):
        """Code modules should be parsed from BPMN extension elements."""
        spec, subprocesses = self.load_workflow_spec(
            'code_module_test.bpmn', 'Process_1', validate=False)
        self.assertIn('utils', spec.code_modules)
        module = spec.code_modules['utils']
        self.assertEqual(module.module_id, 'utils')
        self.assertEqual(module.name, 'Utility Functions')
        self.assertIn('def multiply', module.code)
        self.assertIn('def add', module.code)

    def testParseScriptRefs(self):
        """preScriptRef and postScriptRef should be parsed from BPMN extension elements."""
        spec, subprocesses = self.load_workflow_spec(
            'code_module_ref_test.bpmn', 'Process_1', validate=False)
        task_spec = spec.task_specs['Activity_1']
        self.assertIsNone(task_spec.prescript)
        self.assertEqual(task_spec.prescript_ref, 'y = double(x)')
        self.assertEqual(task_spec.postscript, 'z = y + 1')
        self.assertIsNone(task_spec.postscript_ref)


class CodeModuleWorkflowTest(BaseTestCase):
    """End-to-end tests for workflows using code modules."""

    CORRELATE = CodeModuleEnvironment

    def _create_workflow_with_modules(self, spec, subprocesses):
        """Create a BpmnWorkflow with CodeModuleEnvironment."""
        env = CodeModuleEnvironment(code_modules=spec.code_modules)
        engine = PythonScriptEngine(environment=env)
        return BpmnWorkflow(spec, subprocesses, script_engine=engine)

    def testScriptTaskWithModuleFunctions(self):
        """Script tasks should be able to call functions from code modules."""
        spec, subprocesses = self.load_workflow_spec(
            'code_module_test.bpmn', 'Process_1', validate=False)
        self.workflow = self._create_workflow_with_modules(spec, subprocesses)

        ready_tasks = self.workflow.get_tasks(state=TaskState.READY)
        ready_tasks[0].set_data(x=5, y=3)
        self.workflow.do_engine_steps()

        # result = add(multiply(5, 2), 3) = add(10, 3) = 13
        task = self.workflow.get_next_task(spec_name='Activity_1')
        self.assertEqual(task.data['result'], 13)

    def testPreScriptRefWithModuleFunctions(self):
        """preScriptRef should execute and have access to code module functions."""
        spec, subprocesses = self.load_workflow_spec(
            'code_module_ref_test.bpmn', 'Process_1', validate=False)
        self.workflow = self._create_workflow_with_modules(spec, subprocesses)

        ready_tasks = self.workflow.get_tasks(state=TaskState.READY)
        ready_tasks[0].set_data(x=5)
        self.workflow.do_engine_steps()

        # The NoneTask (bpmn:task) is manual -- it's now READY with prescript_ref already executed
        task = self.workflow.get_next_task(spec_name='Activity_1')
        self.assertEqual(task.state, TaskState.READY)
        self.assertEqual(task.data['y'], 10)

        # Complete the task to trigger postscript
        task.run()
        self.assertEqual(task.data['z'], 11)

    def testModuleFunctionsNotInTaskData(self):
        """Code module functions should not leak into task data."""
        spec, subprocesses = self.load_workflow_spec(
            'code_module_test.bpmn', 'Process_1', validate=False)
        self.workflow = self._create_workflow_with_modules(spec, subprocesses)

        ready_tasks = self.workflow.get_tasks(state=TaskState.READY)
        ready_tasks[0].set_data(x=1, y=1)
        self.workflow.do_engine_steps()

        task = self.workflow.get_next_task(spec_name='Activity_1')
        self.assertNotIn('add', task.data)
        self.assertNotIn('multiply', task.data)

    def testSaveRestore(self):
        """Workflow with code modules should survive serialization round-trip."""
        spec, subprocesses = self.load_workflow_spec(
            'code_module_test.bpmn', 'Process_1', validate=False)
        self.workflow = self._create_workflow_with_modules(spec, subprocesses)

        # Serialize
        state = self.serializer.to_dict(self.workflow)
        json_str = json.dumps(state)

        # Deserialize
        restored = self.serializer.from_dict(json.loads(json_str))

        # Verify code modules survived
        self.assertIn('utils', restored.spec.code_modules)
        module = restored.spec.code_modules['utils']
        self.assertEqual(module.module_id, 'utils')
        self.assertIn('def multiply', module.code)

    def testBackwardCompatibility(self):
        """Existing BPMN files without code modules should still work."""
        spec, subprocesses = self.load_workflow_spec(
            'prescript_postscript.bpmn', 'Process_1')
        self.workflow = BpmnWorkflow(spec, subprocesses)
        self.assertEqual(spec.code_modules, {})

        self.set_process_data({'a': 1, 'b': 2})
        ready_tasks = self.workflow.get_tasks(state=TaskState.READY)
        ready_tasks[0].run()
        self.assertDictEqual({'a': 1, 'b': 2, 'c': 12, 'z': 6}, ready_tasks[0].data)

    def set_process_data(self, data):
        ready_tasks = self.workflow.get_tasks(state=TaskState.READY)
        ready_tasks[0].set_data(**data)
        self.workflow.do_engine_steps()
