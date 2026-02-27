# Code Layer Design: Separating Python from BPMN Diagrams

## Overview

This document specifies the architecture for adding a **code module system** to SpiffWorkflow and SpiffArena. The goal is to separate Python scripting from BPMN XML, enable shared functions across tasks, support full Python imports, and allow native API calls from workflow scripts.

### Problem

Currently in SpiffWorkflow:
- Python code is embedded in BPMN XML (`<bpmn:script>`, `<spiffworkflow:preScript>`, `<spiffworkflow:postScript>`)
- Each task's script is isolated -- no shared functions between tasks
- The `TaskDataEnvironment` strips all imported modules and functions after each execution
- API calls require special `ServiceTask` elements with `serviceTaskOperator` extensions
- Script editing in SpiffArena happens in a small dialog attached to task properties

### Solution

A **code module system** that:
1. Defines reusable Python code blocks (functions, classes, constants) at the process level
2. Makes module exports available to all task scripts automatically
3. Supports full Python imports (modules persist in context)
4. Stores code as `.py` files in the process model directory (not in BPMN XML)
5. Provides a separate "Code" editing panel in the SpiffArena frontend

---

## Part 1: SpiffWorkflow Library Changes (COMPLETED)

The following changes have already been implemented in the SpiffWorkflow library.

### New Classes

**`SpiffWorkflow/spiff/specs/code_module.py`** -- `CodeModule`
```python
class CodeModule:
    def __init__(self, module_id, name=None, code=None, language='python'):
        self.module_id = module_id
        self.name = name or module_id
        self.code = code        # None when stored externally
        self.language = language
```

**`SpiffWorkflow/spiff/script_engine/code_module_environment.py`** -- `CodeModuleEnvironment`
- Extends `TaskDataEnvironment`
- `_compile_modules()`: Compiles code modules once, caches exports
- `set_code_modules(modules)`: Primary integration point -- call this after loading code from DB/filesystem
- `evaluate()`/`execute()`: Injects module exports into globals before each call
- `_clean_context()`: Removes `__builtins__`, external context, base globals, and module exports from task data. Does NOT strip user imports unless `restrict_imports=True`
- Module exports use `<code_module:name>` as filename in stack traces

### Modified Classes

**`BpmnProcessSpec`** -- Added `self.code_modules = {}` (dict of module_id -> CodeModule)

**`SpiffBpmnTask`** -- Added `prescript_ref`, `postscript_ref` params. Added `_resolve_script(inline, ref)` that returns inline if present, else ref. Backward compatible (refs default to None).

**`ScriptTask` mixin** -- Added `script_ref` param. `_execute()` uses `self.script or self.script_ref`.

**`SpiffProcessParser`** -- Added `_parse_code_modules()` that parses `<spiffworkflow:codeModules>` from process-level extension elements.

**All Spiff task parsers** -- Updated to extract and pass `preScriptRef`, `postScriptRef`, `scriptRef` from extensions.

**Serializers** -- `BpmnProcessSpecConverter` serializes/deserializes `code_modules`. `SpiffBpmnTaskConverter` includes `*_ref` fields. New `CodeModuleConverter` registered in `SPIFF_CONFIG`.

**XSD schema** -- Added `codeModules`, `codeModule`, `preScriptRef`, `postScriptRef`, `scriptRef` elements.

### BPMN XML Format

```xml
<bpmn:process id="Process_1" isExecutable="true">
  <bpmn:extensionElements>
    <spiffworkflow:codeModules>
      <spiffworkflow:codeModule id="utils" name="Utility Functions">
import requests

def calculate_total(items):
    return sum(i['price'] * i['qty'] for i in items)

def fetch_user(uid):
    return requests.get(f"https://api.example.com/users/{uid}").json()
      </spiffworkflow:codeModule>
    </spiffworkflow:codeModules>
  </bpmn:extensionElements>
</bpmn:process>
```

### Usage from Application Code

```python
from SpiffWorkflow.bpmn import BpmnWorkflow
from SpiffWorkflow.bpmn.script_engine import PythonScriptEngine
from SpiffWorkflow.spiff.script_engine import CodeModuleEnvironment

# Load code modules from any source (filesystem, database, BPMN XML)
code_modules = {
    'utils': 'def helper():\n    return 42',
    'api': 'import requests\ndef get(url):\n    return requests.get(url).json()',
}

# Or use CodeModule objects from the parsed spec
code_modules = spec.code_modules  # From BPMN XML parsing

# Create environment with modules
env = CodeModuleEnvironment(
    environment_globals=your_custom_globals,
    code_modules=code_modules,
    restrict_imports=False,  # Allow full imports (default)
)
engine = PythonScriptEngine(environment=env)
workflow = BpmnWorkflow(spec, subprocess_specs, script_engine=engine)
```

---

## Part 2: SpiffArena Backend Changes

### 2.1 Code Module File Storage

Code modules are stored as `.py` files in the process model directory, alongside `.bpmn` files. This leverages the existing `FileSystemService` infrastructure -- no new database tables needed.

**Directory layout:**
```
{BPMN_SPEC_DIR}/{group}/{model}/
    process_model.json
    my_process.bpmn
    utils.py              <-- code module
    api_helpers.py         <-- code module
    form-schema.json
```

The `File` model and `FileType` enum already support arbitrary file types. `.py` files will be recognized as code modules by convention.

### 2.2 Loading Code Modules into Script Engine

**File to modify:** `spiffworkflow-backend/src/spiffworkflow_backend/services/process_instance_processor.py`

In `CustomBpmnScriptEngine.__init__()` or the workflow creation flow, add:

```python
# Load .py files from the process model directory
def _load_code_modules(process_model_identifier):
    """Load all .py files from a process model directory as code modules."""
    from spiffworkflow_backend.services.file_system_service import FileSystemService

    model_path = FileSystemService.process_model_full_path(process_model_identifier)
    code_modules = {}
    for f in FileSystemService.get_files(model_path):
        if f.name.endswith('.py'):
            module_id = f.name[:-3]  # Strip .py extension
            data = FileSystemService.get_data(model_path, f.name)
            code_modules[module_id] = data.decode('utf-8')
    return code_modules
```

**Integration point** -- when creating a `CustomBpmnScriptEngine`, pass code modules:

```python
# In ProcessInstanceProcessor or wherever the engine is constructed
code_modules = _load_code_modules(process_model_identifier)

# Merge with any BPMN-inline modules from the parsed spec
if hasattr(spec, 'code_modules') and spec.code_modules:
    for mid, mod in spec.code_modules.items():
        if mid not in code_modules and mod.code is not None:
            code_modules[mid] = mod.code

# Replace TaskDataBasedScriptEngineEnvironment with CodeModuleEnvironment
from SpiffWorkflow.spiff.script_engine import CodeModuleEnvironment

env = CodeModuleEnvironment(
    environment_globals=default_globals,
    code_modules=code_modules,
    restrict_imports=use_restricted_script_engine,
)
engine = PythonScriptEngine(environment=env)
```

**Key consideration:** The existing `CustomScriptEngineEnvironment.create()` factory method returns either `TaskDataBasedScriptEngineEnvironment` or `NonTaskDataBasedScriptEngineEnvironment`. The new `CodeModuleEnvironment` extends `TaskDataEnvironment`. You may want to:
- Create a `CodeModuleEnvironment` variant that extends the non-task-data-based environment too, OR
- Simply use `CodeModuleEnvironment` as a drop-in replacement for `TaskDataBasedScriptEngineEnvironment` (recommended for initial implementation)

### 2.3 API Endpoints for Code Modules

The existing file management endpoints already handle `.py` files:

| Endpoint | Method | Path |
|----------|--------|------|
| List files | GET | `/v1.0/process-models/{id}` (returns `files` array) |
| Create file | POST | `/v1.0/process-models/{id}/files` |
| Read file | GET | `/v1.0/process-models/{id}/files/{filename}` |
| Update file | PUT | `/v1.0/process-models/{id}/files/{filename}` |
| Delete file | DELETE | `/v1.0/process-models/{id}/files/{filename}` |

**No new endpoints needed.** The existing `process_model_file_*` functions in `process_models_controller.py` already handle any file type. Creating/updating a `utils.py` file works exactly like creating a `form-schema.json`.

**Optional new endpoint** -- syntax validation:
```
POST /v1.0/process-models/{id}/files/{filename}/validate
```
This would compile the Python code with `ast.parse()` and return syntax errors without executing it.

### 2.4 Serialization

When serializing/deserializing workflow instances, code modules survive as part of `BpmnProcessSpec.code_modules`. However, the `CodeModuleEnvironment` (like any script engine) is NOT serialized. When restoring a workflow from the database, the code modules must be reloaded from the filesystem and the environment re-created.

This follows the existing pattern where `ProcessInstanceProcessor.set_script_engine()` re-attaches the script engine after deserialization.

---

## Part 3: SpiffArena Frontend Changes

### 3.1 New "Code" Panel

**Location:** Add alongside the existing BPMN diagram editor in `ProcessModelEditDiagram.tsx`.

**Architecture:** A top-level panel (not inside the task properties dialog). This could be:
- A new tab alongside the BPMN diagram view
- A split-pane view (diagram on top/left, code on bottom/right)
- A toggle-able panel (like a drawer)

**Recommended approach:** A tab-based view with two tabs:
1. **Diagram** -- the existing BPMN editor
2. **Code Modules** -- the new code editor

**Code Modules panel contents:**
- Left sidebar: list of `.py` files for this process model, with add/rename/delete controls
- Main area: Monaco editor with Python syntax highlighting for the selected module
- Save button that calls `PUT /v1.0/process-models/{id}/files/{filename}`

### 3.2 Module List Component

```typescript
interface CodeModuleFile {
  name: string;           // e.g., "utils.py"
  module_id: string;      // e.g., "utils" (name without extension)
  file_contents?: string;
  file_contents_hash?: string;
}
```

The list is derived from the `ProcessModel.files` array by filtering for `.py` extension:
```typescript
const codeModules = processModel.files.filter(f => f.name.endsWith('.py'));
```

### 3.3 Code Editor Component

Use Monaco Editor (already in the project for script editing) with:
- Python language mode
- Autocomplete for functions defined in other code modules
- Syntax error highlighting via the optional validation endpoint
- Save on Ctrl+S / Cmd+S

### 3.4 Task Properties Updates

The existing `ScriptEditorDialog` should be updated to:
1. Show autocomplete suggestions for functions defined in code modules
2. Optionally add an "Extract to Module" button that:
   - Takes selected code from the inline script
   - Creates a new function in a code module
   - Replaces the selected code with a call to that function

These are enhancements that can come in a follow-up iteration.

### 3.5 Code Module Awareness in Script Testing

The existing script unit test infrastructure (`useBpmnEditorScriptState`, `useScriptUnitTestRunner`) should be extended to:
- Load code module exports when running script unit tests
- Make module functions available in the test execution context

---

## Part 4: Migration & Backward Compatibility

### No Breaking Changes

All changes are purely additive:
- `BpmnProcessSpec.code_modules` defaults to `{}`
- `SpiffBpmnTask.*_ref` attributes default to `None`
- `TaskDataEnvironment` is unchanged; `CodeModuleEnvironment` is opt-in
- Serialized data without `code_modules` key deserializes correctly via `dct.pop('code_modules', {})`
- Existing BPMN files without the new extension elements parse and validate correctly

### Migration Path

1. **Existing inline scripts continue working** -- no changes needed
2. **Gradual adoption** -- users can start creating `.py` files alongside their BPMN files
3. **Refactoring** -- over time, users can move inline scripts to code modules using the "Extract to Module" feature
4. **Mixed mode** -- inline scripts and code module functions can coexist in the same workflow

---

## Implementation Checklist for SpiffArena

### Backend (Priority Order)

- [ ] Add `_load_code_modules()` helper to load `.py` files from process model directory
- [ ] Modify `CustomBpmnScriptEngine` initialization to use `CodeModuleEnvironment` when code modules are present
- [ ] Ensure code modules are reloaded when restoring serialized workflow instances
- [ ] Add optional syntax validation endpoint for `.py` files
- [ ] Add tests for code module loading and script execution with module functions

### Frontend (Priority Order)

- [ ] Add "Code Modules" tab/panel to `ProcessModelEditDiagram.tsx`
- [ ] Create code module list component (filter `.py` files from process model)
- [ ] Create code module editor component (Monaco with Python mode)
- [ ] Wire up CRUD operations via existing file management API
- [ ] Add autocomplete for code module functions in script editors (follow-up)
- [ ] Add "Extract to Module" feature in script editor (follow-up)

### Key Files to Modify in SpiffArena

| File | Change |
|------|--------|
| `spiffworkflow-backend/.../services/process_instance_processor.py` | Load code modules, create `CodeModuleEnvironment` |
| `spiffworkflow-backend/.../routes/process_models_controller.py` | Optional: add validation endpoint |
| `spiffworkflow-frontend/src/views/ProcessModelEditDiagram.tsx` | Add Code Modules tab |
| `spiffworkflow-frontend/packages/bpmn-js-spiffworkflow-react/src/ScriptEditorDialog.tsx` | Autocomplete from modules (follow-up) |
