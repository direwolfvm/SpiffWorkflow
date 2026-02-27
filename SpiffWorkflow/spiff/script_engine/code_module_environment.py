# Copyright (C) 2026 Sartography
#
# This file is part of SpiffWorkflow.
#
# SpiffWorkflow is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3.0 of the License, or (at your option) any later version.
#
# SpiffWorkflow is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public
# License along with this library; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA
# 02110-1301  USA

import copy
import types

from SpiffWorkflow.bpmn.script_engine.python_environment import TaskDataEnvironment


class CodeModuleEnvironment(TaskDataEnvironment):
    """An enhanced script environment that pre-compiles code modules and
    makes their exports available to all task scripts.

    Unlike TaskDataEnvironment, this environment:
    - Pre-compiles code modules and caches their exports (functions, classes, constants)
    - Supports full Python imports by not stripping imported modules from task context
    - Provides a configurable restrict_imports flag to restore legacy stripping behavior

    Args:
        environment_globals: base globals dict (same as parent)
        code_modules: dict of module_id -> CodeModule (or module_id -> str source code)
        restrict_imports: if True, strip imported modules/functions from task data
            after execution (legacy behavior). If False (default), imports survive.
    """

    def __init__(self, environment_globals=None, code_modules=None, restrict_imports=False):
        super().__init__(environment_globals)
        self._code_modules = code_modules or {}
        self._compiled_modules = {}
        self._module_exports = {}
        self.restrict_imports = restrict_imports
        self._compile_modules()

    def _compile_modules(self):
        """Compile all code modules and extract their exported names.

        Modules are compiled in insertion order. Each module sees the exports
        of all previously compiled modules, so model-level code can call
        group-level functions seamlessly.
        """
        self._compiled_modules = {}
        self._module_exports = {}
        for module_id, module in self._code_modules.items():
            code = module.code if hasattr(module, 'code') else module
            if code is None:
                continue
            module_globals = copy.copy(self.globals)
            # Include exports from previously compiled modules so that
            # functions in later modules can call functions from earlier ones.
            module_globals.update(self._module_exports)
            module_globals['__name__'] = module_id
            compiled = compile(code, f'<code_module:{module_id}>', 'exec')
            exec(compiled, module_globals)
            exports = {}
            for key, value in module_globals.items():
                if not key.startswith('__') and key not in self.globals and key not in self._module_exports:
                    exports[key] = value
            self._compiled_modules[module_id] = exports
            self._module_exports.update(exports)

    def set_code_modules(self, code_modules):
        """Replace or update code modules and recompile.

        This is the primary integration point for applications like SpiffArena
        that store code externally (e.g., in a database or filesystem) and need
        to supply it at runtime.
        """
        self._code_modules = code_modules
        self._compile_modules()

    def evaluate(self, expression, context, external_context=None):
        my_globals = copy.copy(self.globals)
        my_globals.update(self._module_exports)
        self._prepare_context(context)
        my_globals.update(external_context or {})
        my_globals.update(context)
        return eval(expression, my_globals)

    def execute(self, script, context, external_context=None):
        self.check_for_overwrite(context, external_context or {})
        my_globals = copy.copy(self.globals)
        my_globals.update(self._module_exports)
        self._prepare_context(context)
        my_globals.update(external_context or {})
        context.update(my_globals)
        try:
            exec(script, context)
        finally:
            self._clean_context(context, external_context)
        return True

    def _clean_context(self, context, external_context=None):
        """Selective cleanup of execution context.

        Always removes: __builtins__, external_context keys, base globals,
        and code module exports (these are ambient, not task data).

        When restrict_imports is False (default): user-imported modules and
        user-defined functions in scripts are preserved in task data.
        When restrict_imports is True: all callables are stripped (legacy behavior).
        """
        for k in list(context):
            if k == '__builtins__':
                context.pop(k)
            elif external_context and k in external_context:
                context.pop(k)
            elif k in self.globals:
                context.pop(k)
            elif k in self._module_exports:
                context.pop(k)
            elif self.restrict_imports and (hasattr(context[k], '__call__') or isinstance(context[k], types.ModuleType)):
                context.pop(k)
