# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SpiffWorkflow is a pure Python workflow engine supporting BPMN 2.0 and DMN. It parses BPMN XML diagrams and executes them with a Python script engine. Only runtime dependency is `lxml`. Licensed under LGPLv3.

## Common Commands

### Run all tests
```bash
python -m unittest discover -vs tests/SpiffWorkflow -p '*Test.py' -t .
```

### Run a single test file
```bash
python -m unittest tests.SpiffWorkflow.bpmn.ExclusiveGatewayTest
```

### Run a single test method
```bash
python -m unittest tests.SpiffWorkflow.bpmn.ExclusiveGatewayTest.ExclusiveGatewayTest.testSimple
```

### Run tests with coverage
```bash
coverage run --source=SpiffWorkflow -m unittest discover -v tests/SpiffWorkflow '*Test.py'
```

### Run tests in parallel (requires unittest-parallel)
```bash
unittest-parallel -qbs tests/SpiffWorkflow -p '*Test.py' -t .
```

### Lint
```bash
ruff check .
```

### Install for development
```bash
pip install -e '.[dev]'
```

## Code Style

- PEP8 with 140 character line length (configured in pyproject.toml for ruff)
- Non-public classes/methods MUST be prefixed with `_`
- Test files use pattern `*Test.py` (not `test_*.py`)
- Test directory mirrors source: `SpiffWorkflow/specs/Join.py` → `tests/SpiffWorkflow/specs/JoinTest.py`
- Test classes MUST have a `CORRELATE` class attribute pointing to the tested class

## Architecture

### Core Pattern: Spec vs Runtime

The engine separates **specifications** (templates/blueprints) from **runtime instances**:
- `WorkflowSpec` / `TaskSpec` — immutable definitions of what can happen
- `Workflow` / `Task` — mutable runtime state of what is happening

### Task State Machine

Tasks progress through states defined in `SpiffWorkflow/util/task.py` (`TaskState`):
- Predictive: `MAYBE` → `LIKELY` → `FUTURE`
- Execution: `WAITING` → `READY` → `STARTED` → `COMPLETED`
- Terminal: `CANCELLED`, `ERROR`

States never go backwards. The prediction phase (`_predict()`) builds out possible future paths; execution commits to specific paths.

### Package Structure

- **`SpiffWorkflow/`** — Core engine: `workflow.py`, `task.py`, `operators.py`
  - **`specs/`** — Base task spec hierarchy (20+ types: `Simple`, `Join`, `ExclusiveChoice`, `MultiChoice`, `SubWorkflow`, etc.)
  - **`bpmn/`** — BPMN 2.0 layer (the main extension most users care about)
    - **`parser/`** — XML→spec: `BpmnParser` orchestrates, `ProcessParser` handles per-process, `TaskParser` for individual elements
    - **`specs/`** — BPMN task specs built via **mixin composition** (e.g., `ExclusiveGateway`, `ParallelGateway`, `UserTask`, `ScriptTask`, `CallActivity`)
    - **`specs/event_definitions/`** — Timer, message, signal, conditional events
    - **`serializer/`** — BPMN workflow persistence
    - **`script_engine/`** — `PythonScriptEngine` evaluates expressions/scripts with task data context
  - **`dmn/`** — Decision table support (engine, parser, serializer, specs)
  - **`camunda/`** — Camunda Modeler extensions (thin layer on BPMN)
  - **`spiff/`** — Spiff-specific BPMN extensions
  - **`serializer/`** — Multiple format serializers (dict, XML, JSON, DOT)

### Key Relationships

- `BpmnWorkflow` extends base `Workflow`, adds subprocess management (`subprocesses` dict mapping task_id→subprocess), script engine, and data objects
- `BpmnTaskSpec` extends `TaskSpec`, adds BPMN metadata (bpmn_id, lane, IO associations)
- BPMN task types use **mixin classes** in `bpmn/specs/mixins/` for composition rather than deep inheritance
- Subprocesses/CallActivities: parent workflow holds `subprocess_specs` (definitions) and `subprocesses` (running instances)

### TaskSpec Lifecycle Hooks

When implementing or modifying task specs, these are the key methods:
- `_predict_hook()` — Forecast future task execution paths
- `_update_hook()` — Check if task can proceed (preconditions)
- `_run_hook()` — Execute task logic (return True=complete, False=wait)
- `_on_complete_hook()` — Post-execution cleanup
- `_on_cancel()` — Handle cancellation

### Data Flow

Tasks copy data from their parent task. Data objects (`bpmn/specs/data_spec.py`) manage shared state between workflow scope and task scope via input/output associations. Scripts access data through `task.data`.

### Code Module System

The `spiff/` extension includes a code module system for separating Python code from BPMN XML:
- **`spiff/specs/code_module.py`** — `CodeModule` data class (module_id, name, code, language)
- **`spiff/script_engine/code_module_environment.py`** — `CodeModuleEnvironment` extends `TaskDataEnvironment`, compiles code modules once and makes exports available to all task scripts
- **`BpmnProcessSpec.code_modules`** — dict of module_id→CodeModule, parsed from `<spiffworkflow:codeModules>` extension elements
- **`SpiffBpmnTask.prescript_ref` / `postscript_ref`** and **`ScriptTask.script_ref`** — task-level references to code module scripts (inline scripts take precedence over refs)
- Full architecture spec: `doc/code_layer_design.md`

### Thread IDs

"Thread IDs" track branches between split/merge tasks for Join synchronization — they are **not** OS threads.
